"""E-mail: .eml (RFC 822) and Outlook .msg. Headers, route, authentication, attachments."""

from __future__ import annotations

import email
import hashlib
import html
import re
from email import policy
from email.message import Message
from email.parser import HeaderParser
from email.utils import getaddresses, parseaddr
from pathlib import Path, PurePosixPath

import olefile

from ..detect import Kind
from ..report import AnalyzerResult
from .office import RISKY_EXT

MAX_TEXT = 2_000_000

HEADERS = [
    ("From", "from", "Fra"),
    ("Sender", "sender", "Afsender (Sender)"),
    ("Reply-To", "reply_to", "Svar til"),
    ("Return-Path", "return_path", "Return-Path"),
    ("To", "to", "Til"),
    ("Cc", "cc", "Cc"),
    ("Bcc", "bcc", "Bcc"),
    ("Subject", "subject", "Emne"),
    ("Date", "date", "Dato"),
    ("Message-ID", "message_id", "Message-ID"),
    ("In-Reply-To", "in_reply_to", "Svar på"),
    ("X-Mailer", "x_mailer", "Mailprogram (X-Mailer)"),
    ("User-Agent", "user_agent", "Mailprogram (User-Agent)"),
    ("X-Originating-IP", "x_originating_ip", "Afsenderens IP (X-Originating-IP)"),
    ("X-Sender-IP", "x_sender_ip", "Afsenderens IP (X-Sender-IP)"),
]
RECEIVED = re.compile(r"from\s+(?P<from>.+?)\s+by\s+(?P<by>[^\s;]+)(?P<rest>.*?)(?:;\s*(?P<date>.+))?$", re.S | re.I)
AUTH = re.compile(r"\b(spf|dkim|dmarc|arc)=(\w+)", re.I)


def analyze_eml(path: Path, kind: Kind) -> AnalyzerResult:
    with path.open("rb") as f:
        msg = email.message_from_binary_file(f, policy=policy.default)
    r = AnalyzerResult()
    header_text = _headers(msg, r)

    attachments = []
    for part in msg.walk():
        if part.is_multipart():
            continue
        name = part.get_filename()
        if not name and part.get_content_disposition() != "attachment":
            continue
        payload = part.get_payload(decode=True) or b""
        attachments.append([name or "(uden navn)", part.get_content_type(), len(payload), hashlib.sha256(payload).hexdigest()])
    _attachments(r, attachments)

    body = ""
    try:
        part = msg.get_body(preferencelist=("plain", "html"))
        if part is not None:
            body = part.get_content()
            if part.get_content_type() == "text/html":
                body = _strip_html(body)
    except Exception:
        pass
    _body_section(r, body)
    r.text = "\n".join([header_text, body])[:MAX_TEXT]
    return r


def analyze_msg(path: Path, kind: Kind) -> AnalyzerResult:
    r = AnalyzerResult()
    with olefile.OleFileIO(str(path)) as ole:

        def prop(pid: str, storage: str = "") -> str | None:
            for t, enc in (("001F", "utf-16-le"), ("001E", "cp1252")):
                name = f"{storage}__substg1.0_{pid}{t}"
                if ole.exists(name):
                    return ole.openstream(name).read().decode(enc, "replace").rstrip("\x00")
            return None

        transport = prop("007D")
        if transport:
            msg = HeaderParser(policy=policy.default).parsestr(transport)
            header_text = _headers(msg, r)
        else:
            s = r.section("headers", "Headers")
            s.add("from", "Fra", " ".join(v for v in (prop("0C1A"), f"<{prop('5D01') or prop('0C1F')}>") if v and v != "<None>"))
            s.add("to", "Til", prop("0E04"))
            s.add("cc", "Cc", prop("0E03"))
            s.add("subject", "Emne", prop("0037"))
            r.find("info", "Outlook-filen har ingen transport-headers (fx en kladde eller en gemt kopi), så ruten kan ikke vises.")
            header_text = "\n".join(str(f.value) for f in s.fields)

        attachments = []
        for entry in ole.listdir(streams=False, storages=True):
            top = entry[0]
            if len(entry) != 1 or not top.startswith("__attach_version1.0_"):
                continue
            base = top + "/"
            name = prop("3707", base) or prop("3704", base) or "(uden navn)"
            data_name = base + "__substg1.0_37010102"
            data = ole.openstream(data_name).read() if ole.exists(data_name) else b""
            attachments.append([name, prop("370E", base) or "", len(data), hashlib.sha256(data).hexdigest()])
        _attachments(r, attachments)

        body = prop("1000") or ""
        if not body and ole.exists("__substg1.0_10130102"):
            body = _strip_html(ole.openstream("__substg1.0_10130102").read().decode("utf-8", "replace"))
    _body_section(r, body)
    r.text = "\n".join([header_text, body])[:MAX_TEXT]
    return r


def _headers(msg: Message, r: AnalyzerResult) -> str:
    """Header fields, route and authentication. Returns header text for entity search."""
    s = r.section("headers", "Headers")
    for name, key, label in HEADERS:
        values = msg.get_all(name) or []
        s.add(key, label, "; ".join(str(v) for v in values))

    hops = []
    received = [str(v) for v in (msg.get_all("Received") or [])]
    # Received headers are prepended by each server, so the oldest hop is last.
    for i, raw in enumerate(reversed(received), 1):
        raw = re.sub(r"\s+", " ", raw).strip()
        m = RECEIVED.match(raw)
        if m:
            hops.append([i, m.group("from").strip(), m.group("by").strip(), (m.group("date") or "").strip()])
        else:
            hops.append([i, raw[:200], "", ""])
    route = r.section("route", "Rute (ældste først)")
    route.add("hops", "Antal servere", len(hops) or None)
    route.table("Received", ["#", "Fra", "Modtaget af", "Tid"], hops)

    auth_raw = " ".join(str(v) for v in (msg.get_all("Authentication-Results") or []) + (msg.get_all("ARC-Authentication-Results") or []))
    results: dict[str, str] = {}
    for mech, res in AUTH.findall(auth_raw):
        results.setdefault(mech.lower(), res.lower())
    spf = msg.get("Received-SPF")
    if spf and "spf" not in results:
        results["spf"] = str(spf).split()[0].lower()
    auth = r.section("auth", "Godkendelse")
    for mech in ("spf", "dkim", "dmarc", "arc"):
        auth.add(mech, mech.upper(), results.get(mech))
    failed = [m.upper() for m, v in results.items() if v in ("fail", "softfail", "permerror", "temperror")]
    if failed:
        r.find("warning", f"Afsenderen bestod ikke {', '.join(failed)}. Mailen kan være forfalsket.")
    if not results and received:
        r.find("info", "Ingen SPF/DKIM/DMARC-resultater i headers.")

    from_name, from_addr = parseaddr(str(msg.get("From", "")))
    from_dom = _domain(from_addr)
    reply_dom = _domain(parseaddr(str(msg.get("Reply-To", "")))[1])
    return_dom = _domain(parseaddr(str(msg.get("Return-Path", "")))[1])
    if from_dom and reply_dom and reply_dom != from_dom:
        r.find("warning", f"Svar går til et andet domæne ({reply_dom}) end afsenderen ({from_dom}).")
    if from_dom and return_dom and return_dom != from_dom and not return_dom.endswith("." + from_dom):
        r.find("notice", f"Return-Path ({return_dom}) er et andet domæne end Fra ({from_dom}). Normalt ved nyhedsbreve, mistænkeligt ellers.")
    shown = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", from_name or "")
    if shown and shown.group(0).lower() != from_addr.lower():
        r.find("warning", f"Afsendernavnet viser en anden adresse ({shown.group(0)}) end den rigtige ({from_addr}).")

    addresses = getaddresses([str(v) for k in ("From", "To", "Cc", "Reply-To", "Return-Path", "Sender") for v in (msg.get_all(k) or [])])
    return "\n".join([*(str(v) for v in msg.values()), *(a for _, a in addresses)])


def _attachments(r: AnalyzerResult, rows: list[list]) -> None:
    s = r.section("attachments", "Vedhæftninger")
    s.table("Vedhæftede filer", ["Navn", "Type", "Bytes", "SHA-256"], rows)
    risky = [row[0] for row in rows if PurePosixPath(str(row[0])).suffix.lower() in RISKY_EXT | {".html", ".htm", ".zip", ".rar", ".7z"}]
    if risky:
        r.find("warning", f"Vedhæftninger, der ofte bruges til angreb: {', '.join(risky)}.")


def _body_section(r: AnalyzerResult, body: str) -> None:
    s = r.section("body", "Brødtekst")
    s.add("body_chars", "Tegn", len(body) or None)
    s.add("body_preview", "Uddrag", body.strip()[:1500])


def _domain(addr: str) -> str | None:
    return addr.rsplit("@", 1)[1].lower().strip(">") if addr and "@" in addr else None


def _strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t]+", " ", html.unescape(s)).strip()

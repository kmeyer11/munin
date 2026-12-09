"""Find e-mails, URLs, domains, IPs, phone numbers, IBANs and CPR numbers in text."""

from __future__ import annotations

import datetime as dt
import re
from urllib.parse import urlsplit

MAX_TEXT = 5_000_000
MAX_PER_TYPE = 200

EMAIL = re.compile(r"(?<![\w.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}\b")
URL = re.compile(r"\b(?:https?|ftp)://[^\s<>\"'(){}\[\]\\^`|]+", re.IGNORECASE)
IPV4 = re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![\d.])")
# International numbers need a "+" prefix; Danish numbers need the usual 2-2-2-2 grouping.
# Bare 8-digit runs and 4-4 groups are skipped on purpose: dates, IDs and account numbers look like that.
PHONE = re.compile(r"(?<![\w+])(?:\+\d{1,3}[ .-]?\(?\d{1,4}\)?(?:[ .-]?\d){5,12}|\d{2} \d{2} \d{2} \d{2})(?![\w])")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,32}")
CPR = re.compile(r"(?<![\d-])(\d{2})(\d{2})(\d{2})[- ]?(\d{4})(?![\d-])")

LABELS = {
    "email": "E-mailadresser",
    "url": "URL'er",
    "domain": "Domæner",
    "ipv4": "IP-adresser",
    "phone": "Telefonnumre",
    "iban": "IBAN-numre",
    "cpr": "Mulige CPR-numre",
}


def extract(text: str) -> dict[str, list[str]]:
    text = text[:MAX_TEXT]
    out: dict[str, list[str]] = {}

    emails = _uniq(m.group(0).lower() for m in EMAIL.finditer(text))
    urls = _uniq(m.group(0).rstrip(".,;:!?") for m in URL.finditer(text))
    hosts = [e.split("@", 1)[1] for e in emails]
    for u in urls:
        try:
            host = urlsplit(u).hostname
        except ValueError:
            host = None
        if host and not IPV4.fullmatch(host):
            hosts.append(host)

    out["email"] = emails
    out["url"] = urls
    out["domain"] = _uniq(h.lower().removeprefix("www.") for h in hosts)
    out["ipv4"] = _uniq(m.group(0) for m in IPV4.finditer(text) if not m.group(0).startswith("0."))
    out["phone"] = _uniq(_compact(m.group(0)) for m in PHONE.finditer(IBAN.sub(" ", text)))
    out["iban"] = _uniq(i for m in IBAN.finditer(text) if (i := _valid_iban(m.group(0))))
    out["cpr"] = _uniq(f"{d}{mo}{y}-{s}" for d, mo, y, s in CPR.findall(text) if _valid_cpr_date(d, mo, y))
    return {k: v[:MAX_PER_TYPE] for k, v in out.items() if v}


def _uniq(items) -> list[str]:
    seen: dict[str, None] = {}
    for i in items:
        if i:
            seen.setdefault(i, None)
    return list(seen)


def _compact(phone: str) -> str:
    return re.sub(r"[ .()-]", "", phone)


def _valid_iban(raw: str) -> str | None:
    """Return the compact IBAN if a prefix of the match passes the mod-97 check.

    The regex can swallow a following word, so shorter prefixes are tried too.
    """
    compact = raw.replace(" ", "")
    for end in range(min(len(compact), 34), 14, -1):
        cand = compact[:end]
        rearranged = cand[4:] + cand[:4]
        digits = "".join(str(int(c, 36)) for c in rearranged)
        if int(digits) % 97 == 1:
            return cand
    return None


def _valid_cpr_date(d: str, m: str, y: str) -> bool:
    # Since 2007 CPR numbers do not always pass modulus 11, so only the date is checked.
    for century in (1900, 2000):
        try:
            dt.date(century + int(y), int(m), int(d))
            return True
        except ValueError:
            continue
    return False

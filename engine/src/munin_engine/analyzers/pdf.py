"""PDF: metadata, XMP, structure keywords (pdfid-style), attachments, links and text."""

from __future__ import annotations

import hashlib
import mmap
import re
from pathlib import Path

from pypdf import PdfReader

from ..detect import Kind
from ..report import AnalyzerResult

MAX_TEXT_PAGES = 200
MAX_TEXT = 2_000_000

# Counted in the raw bytes, like Didier Stevens' pdfid. Names can be hex-escaped (/J#61vaScript),
# so these are lower bounds, not proof of absence.
KEYWORDS = {
    "js": (rb"/JavaScript\b|/JS\b", "JavaScript"),
    "open_action": (rb"/OpenAction\b", "Handling ved åbning (/OpenAction)"),
    "aa": (rb"/AA\b", "Automatiske handlinger (/AA)"),
    "launch": (rb"/Launch\b", "Start af program (/Launch)"),
    "embedded": (rb"/EmbeddedFile\b", "Indlejrede filer"),
    "acroform": (rb"/AcroForm\b", "Formular (/AcroForm)"),
    "xfa": (rb"/XFA\b", "XFA-formular"),
    "uri": (rb"/URI\b", "Links (/URI)"),
    "encrypt": (rb"/Encrypt\b", "Kryptering"),
    "objstm": (rb"/ObjStm\b", "Objekt-streams"),
}
URI_RE = re.compile(rb"/URI\s*\(((?:\\.|[^\\)])*)\)")

META = [
    ("/Title", "title", "Titel"),
    ("/Author", "author", "Forfatter"),
    ("/Subject", "subject", "Emne"),
    ("/Keywords", "keywords", "Nøgleord"),
    ("/Creator", "creator", "Oprettet i program"),
    ("/Producer", "producer", "PDF lavet med"),
]


def analyze(path: Path, kind: Kind) -> AnalyzerResult:
    r = AnalyzerResult()

    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        counts = {key: len(re.findall(pat, data)) for key, (pat, _) in KEYWORDS.items()}
        eofs = len(re.findall(rb"%%EOF", data))
        linearized = re.search(rb"/Linearized", data[:2048]) is not None
        version = re.search(rb"%PDF-(\d\.\d)", data[:1024])
        uris = [_pdf_string(m.group(1)) for m in URI_RE.finditer(data)]

    reader = PdfReader(path, strict=False)
    encrypted = reader.is_encrypted
    locked = False
    if encrypted:
        try:
            locked = not reader.decrypt("")
        except Exception:
            locked = True

    doc = r.section("pdf", "PDF")
    doc.add("version", "PDF-version", version.group(1).decode() if version else None)
    if not locked:
        doc.add("pages", "Sider", len(reader.pages))
    doc.add("encrypted", "Krypteret", "ja, kræver adgangskode" if locked else ("ja, uden adgangskode til at åbne" if encrypted else None))
    doc.add("linearized", "Web-optimeret (lineariseret)", "ja" if linearized else None)
    revisions = max(eofs - (1 if linearized else 0), 1)
    doc.add("revisions", "Gemte versioner i filen", revisions)

    if locked:
        r.find("notice", "PDF'en er beskyttet med adgangskode. Kun det ukrypterede er læst.")
        _keyword_findings(r, counts)
        return r

    meta = r.section("metadata", "Metadata")
    info = reader.metadata or {}
    for key, fkey, label in META:
        meta.add(fkey, label, _s(info.get(key)))
    created = _date(lambda: reader.metadata.creation_date)
    modified = _date(lambda: reader.metadata.modification_date)
    meta.add("created", "Oprettet", created)
    meta.add("modified", "Ændret", modified)
    standard = {k for k, _, _ in META} | {"/CreationDate", "/ModDate", "/Trapped"}
    for k, v in info.items():
        if k not in standard:
            meta.add(f"custom_{k.strip('/')}", f"Ekstra felt {k}", _s(v))

    xmp = _xmp(reader)
    if xmp:
        x = r.section("xmp", "XMP")
        for k, label, v in xmp:
            x.add(k, label, v)

    struct = r.section("structure", "Indhold og struktur")
    for key, (_, label) in KEYWORDS.items():
        if counts[key]:
            struct.add(f"kw_{key}", label, counts[key])

    attachments = []
    try:
        for name, blobs in reader.attachments.items():
            for blob in blobs:
                attachments.append([name, len(blob), hashlib.sha256(blob).hexdigest()])
    except Exception:
        pass
    struct.table("Vedhæftede filer", ["Navn", "Bytes", "SHA-256"], attachments)
    struct.table("Links", ["URL"], [[u] for u in dict.fromkeys(uris)][:500])

    text_parts = []
    for page in reader.pages[:MAX_TEXT_PAGES]:
        try:
            text_parts.append(page.extract_text() or "")
        except Exception:
            continue
        if sum(map(len, text_parts)) > MAX_TEXT:
            break
    text = "\n".join(text_parts)[:MAX_TEXT]
    doc.add("text_chars", "Tegn med tekst", len(text))
    r.text = "\n".join([text, *uris, *(str(v) for v in info.values())])

    if not text.strip() and len(reader.pages):
        r.find("info", "Ingen tekst fundet. PDF'en er sandsynligvis scannet; OCR kommer i fase 2.")
    if revisions > 1:
        r.find("notice", f"Filen indeholder {revisions} gemte versioner. Den er ændret efter første udgave, og ældre indhold kan stadig ligge i filen.")
    if created and modified and created != modified:
        r.find("info", f"Oprettet {created}, ændret {modified}.")
    if attachments:
        r.find("notice", f"{len(attachments)} vedhæftede fil(er) ligger inde i PDF'en.")
    _keyword_findings(r, counts)
    producer = " / ".join(v for v in (_s(info.get("/Creator")), _s(info.get("/Producer"))) if v)
    if producer:
        r.find("info", f"Lavet med {producer}.")
    return r


def _keyword_findings(r: AnalyzerResult, counts: dict[str, int]) -> None:
    if counts["js"]:
        r.find("warning", "PDF'en indeholder JavaScript.")
    if counts["launch"]:
        r.find("warning", "PDF'en kan forsøge at starte et program (/Launch).")
    if counts["open_action"] and (counts["js"] or counts["launch"]):
        r.find("warning", "Der køres en handling automatisk, når PDF'en åbnes.")
    if counts["xfa"]:
        r.find("notice", "XFA-formular: kan indeholde scripts og vises forskelligt i forskellige læsere.")


def _s(v) -> str | None:
    if v is None:
        return None
    try:
        v = v.get_object()
    except AttributeError:
        pass
    s = str(v).strip()
    return s or None


def _date(get) -> str | None:
    try:
        d = get()
    except Exception:
        return None
    return d.isoformat() if d else None


def _xmp(reader: PdfReader) -> list[tuple[str, str, str]]:
    try:
        x = reader.xmp_metadata
    except Exception:
        return []
    if x is None:
        return []
    out = []

    def add(key, label, getter):
        try:
            v = getter()
        except Exception:
            return
        if isinstance(v, dict):
            v = ", ".join(str(i) for i in v.values())
        elif isinstance(v, list):
            v = ", ".join(str(i) for i in v)
        elif hasattr(v, "isoformat"):
            v = v.isoformat()
        if v:
            out.append((key, label, str(v)))

    add("xmp_creator", "XMP: forfatter", lambda: x.dc_creator)
    add("xmp_creator_tool", "XMP: program", lambda: x.xmp_creator_tool)
    add("xmp_producer", "XMP: PDF lavet med", lambda: x.pdf_producer)
    add("xmp_created", "XMP: oprettet", lambda: x.xmp_create_date)
    add("xmp_modified", "XMP: ændret", lambda: x.xmp_modify_date)
    add("xmp_document_id", "XMP: dokument-ID", lambda: x.xmpmm_document_id)
    add("xmp_instance_id", "XMP: instans-ID", lambda: x.xmpmm_instance_id)
    return out


def _pdf_string(raw: bytes) -> str:
    raw = re.sub(rb"\\(.)", rb"\1", raw)
    return raw.decode("latin-1", "replace")

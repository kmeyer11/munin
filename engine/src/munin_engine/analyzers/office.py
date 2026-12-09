"""Office files (OOXML and legacy OLE) and plain ZIP archives."""

from __future__ import annotations

import datetime as dt
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PurePosixPath

import olefile

from ..detect import Kind
from ..report import AnalyzerResult

MAX_MEMBER = 64 * 1024 * 1024  # uncompressed size cap per XML part, guards against zip bombs
MAX_TEXT = 2_000_000

CORE = [
    ("creator", "author", "Forfatter"),
    ("lastModifiedBy", "last_modified_by", "Sidst gemt af"),
    ("created", "created", "Oprettet"),
    ("modified", "modified", "Ændret"),
    ("lastPrinted", "last_printed", "Sidst udskrevet"),
    ("revision", "revision", "Revision"),
    ("title", "title", "Titel"),
    ("subject", "subject", "Emne"),
    ("keywords", "keywords", "Nøgleord"),
    ("description", "description", "Beskrivelse"),
    ("category", "category", "Kategori"),
]
APP = [
    ("Application", "application", "Program"),
    ("AppVersion", "app_version", "Programversion"),
    ("Company", "company", "Firma"),
    ("Manager", "manager", "Leder"),
    ("Template", "template", "Skabelon"),
    ("TotalTime", "total_time", "Redigeringstid (minutter)"),
    ("Pages", "pages", "Sider"),
    ("Words", "words", "Ord"),
    ("Slides", "slides", "Dias"),
    ("Notes", "notes", "Dias med noter"),
    ("HiddenSlides", "hidden_slides", "Skjulte dias"),
]
RISKY_EXT = {".exe", ".dll", ".scr", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta", ".lnk", ".msi", ".jar", ".iso", ".img", ".docm", ".xlsm", ".pptm", ".one"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _iter(root: ET.Element, name: str):
    return (el for el in root.iter() if _local(el.tag) == name)


def _attr(el: ET.Element, name: str) -> str | None:
    for k, v in el.attrib.items():
        if _local(k) == name:
            return v
    return None


def _read_xml(z: zipfile.ZipFile, name: str) -> ET.Element | None:
    try:
        info = z.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_MEMBER:
        return None
    try:
        return ET.fromstring(z.read(info))
    except ET.ParseError:
        return None


def _text_of(root: ET.Element | None, tag: str) -> list[str]:
    if root is None:
        return []
    return [el.text for el in _iter(root, tag) if el.text]


def analyze_ooxml(path: Path, kind: Kind) -> AnalyzerResult:
    r = AnalyzerResult()
    with zipfile.ZipFile(path) as z:
        names = z.namelist()

        meta = r.section("metadata", "Metadata")
        core = _read_xml(z, "docProps/core.xml")
        if core is not None:
            children = {_local(el.tag): (el.text or "").strip() for el in core}
            for tag, key, label in CORE:
                meta.add(key, label, children.get(tag) or None)
        app = _read_xml(z, "docProps/app.xml")
        if app is not None:
            children = {_local(el.tag): (el.text or "").strip() for el in app}
            for tag, key, label in APP:
                meta.add(key, label, children.get(tag) or None)
        custom = _read_xml(z, "docProps/custom.xml")
        if custom is not None:
            for prop in _iter(custom, "property"):
                value = "".join(prop.itertext()).strip()
                meta.add(f"custom_{_attr(prop, 'name')}", f"Egen egenskab: {_attr(prop, 'name')}", value)

        content = r.section("content", "Indhold")
        text = ""
        if any(n.startswith("word/") for n in names):
            text = _word(z, r, content)
        elif any(n.startswith("xl/") for n in names):
            text = _excel(z, r, content, names)
        elif any(n.startswith("ppt/") for n in names):
            text = _powerpoint(z, r, content, names)

        macros = [n for n in names if PurePosixPath(n).name.lower() in ("vbaproject.bin", "vbadata.xml")]
        if macros:
            content.add("macros", "Makroer", ", ".join(macros))
            r.find("warning", "Dokumentet indeholder makroer (VBA).")

        embedded = [[n, z.getinfo(n).file_size] for n in names if "/embeddings/" in n or "/activeX/" in n]
        content.table("Indlejrede objekter", ["Del", "Bytes"], embedded)
        if embedded:
            r.find("notice", f"{len(embedded)} indlejrede objekt(er), fx andre dokumenter eller ActiveX.")

        external = []
        for n in names:
            if not n.endswith(".rels"):
                continue
            rels = _read_xml(z, n)
            if rels is None:
                continue
            for rel in _iter(rels, "Relationship"):
                if (_attr(rel, "TargetMode") or "").lower() != "external":
                    continue
                rtype = (_attr(rel, "Type") or "").rsplit("/", 1)[-1]
                target = _attr(rel, "Target") or ""
                external.append([rtype, target, n])
                if rtype in ("attachedTemplate", "oleObject", "frame", "subDocument") and re.match(r"(?i)(https?|file|\\\\)", target):
                    r.find("warning", f"Dokumentet henter indhold udefra ved åbning ({rtype}): {target}")
        content.table("Eksterne links", ["Type", "Mål", "Fra"], external)

        r.text = "\n".join([text, *(row[1] for row in external), *(str(f.value) for f in meta.fields)])[:MAX_TEXT]

    author = next((f.value for f in meta.fields if f.key == "author"), None)
    last = next((f.value for f in meta.fields if f.key == "last_modified_by"), None)
    if author and last and author != last:
        r.find("info", f"Oprettet af {author}, sidst gemt af {last}.")
    return r


def _word(z: zipfile.ZipFile, r: AnalyzerResult, content) -> str:
    doc = _read_xml(z, "word/document.xml")
    if doc is None:
        return ""
    paragraphs = ["".join(t.text or "" for t in _iter(p, "t")) for p in _iter(doc, "p")]
    text = "\n".join(p for p in paragraphs if p)

    ins = list(_iter(doc, "ins"))
    dels = list(_iter(doc, "del"))
    authors = sorted({a for el in ins + dels if (a := _attr(el, "author"))})
    content.add("insertions", "Sporede indsættelser", len(ins) or None)
    content.add("deletions", "Sporede sletninger", len(dels) or None)
    content.add("revision_authors", "Forfattere af ændringer", ", ".join(authors))
    deleted_text = " ".join(t.text or "" for d in dels for t in _iter(d, "delText")).strip()
    content.add("deleted_text", "Slettet tekst (stadig i filen)", deleted_text[:5000])
    if ins or dels:
        r.find("notice", f"Dokumentet har sporede ændringer ({len(ins)} indsat, {len(dels)} slettet) fra: {', '.join(authors) or 'ukendt'}.")
    if deleted_text:
        r.find("warning", "Slettet tekst ligger stadig i dokumentet som sporet ændring.")

    hidden = [t.text for p in _iter(doc, "r") if any(True for _ in _iter(p, "vanish")) for t in _iter(p, "t") if t.text]
    if hidden:
        content.add("hidden_text", "Skjult tekst", " ".join(hidden)[:5000])
        r.find("warning", "Dokumentet indeholder skjult tekst.")

    comments = _read_xml(z, "word/comments.xml")
    rows = []
    if comments is not None:
        for c in _iter(comments, "comment"):
            rows.append([_attr(c, "author"), _attr(c, "date"), " ".join(t.text or "" for t in _iter(c, "t"))[:1000]])
    content.table("Kommentarer", ["Forfatter", "Dato", "Tekst"], rows)
    if rows:
        r.find("notice", f"{len(rows)} kommentar(er) i dokumentet.")

    extra = []
    for n in z.namelist():
        if re.match(r"word/(header|footer|footnotes|endnotes)\d*\.xml$", n):
            extra += _text_of(_read_xml(z, n), "t")
    return "\n".join([text, deleted_text, *extra, *(row[2] for row in rows)])


def _excel(z: zipfile.ZipFile, r: AnalyzerResult, content, names: list[str]) -> str:
    wb = _read_xml(z, "xl/workbook.xml")
    rows = []
    if wb is not None:
        for sheet in _iter(wb, "sheet"):
            rows.append([_attr(sheet, "name"), _attr(sheet, "state") or "visible"])
    content.add("sheets", "Ark", len(rows) or None)
    content.table("Ark", ["Navn", "Synlighed"], rows)
    hidden = [row[0] for row in rows if row[1] != "visible"]
    very = [row[0] for row in rows if row[1] == "veryHidden"]
    if hidden:
        r.find("warning", f"Skjulte ark: {', '.join(hidden)}." + (" Nogle er 'veryHidden' og kan ikke vises fra Excels menu." if very else ""))
    ext_links = [n for n in names if n.startswith("xl/externalLinks/") and n.endswith(".xml")]
    content.add("external_workbooks", "Links til andre regneark", len(ext_links) or None)

    comment_rows = []
    for n in names:
        if re.match(r"xl/(comments\d*|threadedComments/threadedComment\d*)\.xml$", n):
            root = _read_xml(z, n)
            if root is not None:
                for c in [*_iter(root, "comment"), *_iter(root, "threadedComment")]:
                    comment_rows.append([_attr(c, "ref"), " ".join(t.text or "" for t in _iter(c, "t"))[:1000]])
    content.table("Kommentarer", ["Celle", "Tekst"], comment_rows)

    strings = _text_of(_read_xml(z, "xl/sharedStrings.xml"), "t")
    inline = []
    for n in names:
        if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"):
            inline += _text_of(_read_xml(z, n), "t")
            if sum(map(len, inline)) > MAX_TEXT:
                break
    return "\n".join([*strings, *inline, *(row[1] for row in comment_rows)])


def _powerpoint(z: zipfile.ZipFile, r: AnalyzerResult, content, names: list[str]) -> str:
    slides = sorted((n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)), key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
    texts, hidden = [], []
    for n in slides:
        root = _read_xml(z, n)
        if root is None:
            continue
        if _attr(root, "show") == "0":
            hidden.append(PurePosixPath(n).stem)
        texts += _text_of(root, "t")
    notes = []
    for n in names:
        if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n):
            notes += _text_of(_read_xml(z, n), "t")
    content.add("slides", "Dias", len(slides) or None)
    content.add("hidden_slides_list", "Skjulte dias", ", ".join(hidden))
    content.add("speaker_notes", "Talernoter", "\n".join(notes)[:5000])
    if hidden:
        r.find("notice", f"{len(hidden)} skjulte dias.")
    if notes:
        r.find("info", "Præsentationen har talernoter.")
    return "\n".join(texts + notes)


OLE_META = [
    ("author", "author", "Forfatter"),
    ("last_saved_by", "last_modified_by", "Sidst gemt af"),
    ("create_time", "created", "Oprettet"),
    ("last_saved_time", "modified", "Ændret"),
    ("last_printed", "last_printed", "Sidst udskrevet"),
    ("revision_number", "revision", "Revision"),
    ("title", "title", "Titel"),
    ("subject", "subject", "Emne"),
    ("keywords", "keywords", "Nøgleord"),
    ("comments", "description", "Kommentarer"),
    ("template", "template", "Skabelon"),
    ("creating_application", "application", "Program"),
    ("company", "company", "Firma"),
    ("manager", "manager", "Leder"),
    ("category", "category", "Kategori"),
    ("num_pages", "pages", "Sider"),
    ("num_words", "words", "Ord"),
    ("total_edit_time", "total_time", "Redigeringstid (sekunder)"),
]


def analyze_ole(path: Path, kind: Kind) -> AnalyzerResult:
    r = AnalyzerResult()
    with olefile.OleFileIO(str(path)) as ole:
        streams = ["/".join(s) for s in ole.listdir(streams=True, storages=False)]
        meta = r.section("metadata", "Metadata")
        try:
            m = ole.get_metadata()
        except Exception:
            m = None
        if m is not None:
            codepage = getattr(m, "codepage", None)
            for attr, key, label in OLE_META:
                meta.add(key, label, _ole_value(getattr(m, attr, None), codepage))

        content = r.section("content", "Indhold")
        content.add("streams", "Streams", len(streams))
        macros = [s for s in streams if re.search(r"(?i)(^|/)(macros|_vba_project_cur|vba)(/|$)", s)]
        if macros:
            content.add("macros", "Makro-streams", len(macros))
            r.find("warning", "Dokumentet indeholder makroer (VBA).")
        objects = [s for s in streams if re.search(r"(?i)(^|/)(objectpool|\x01ole10native)", s)]
        if objects:
            content.add("embedded", "Indlejrede objekter", len(objects))
            r.find("notice", "Dokumentet indeholder indlejrede objekter.")
        if "EncryptionInfo" in streams:
            r.find("notice", "Office-dokumentet er krypteret med adgangskode. Metadata og indhold kan ikke læses.")
    r.find("info", "Teksten i gamle Office-filer læses kun groft (strenge i filen), ikke som dokument.")
    return r


def _ole_value(v, codepage):
    if v is None or v == b"" or v == 0:
        return None
    if isinstance(v, bytes):
        enc = {65001: "utf-8", 1252: "cp1252", 1200: "utf-16-le"}.get(codepage or 1252, "cp1252")
        v = v.decode(enc, "replace").strip("\x00 ")
    if isinstance(v, dt.datetime):
        if v.year < 1980:  # edit time is stored as a FILETIME offset from 1601
            return None
        v = v.isoformat()
    return v or None


def analyze_zip(path: Path, kind: Kind) -> AnalyzerResult:
    r = AnalyzerResult()
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        rows = []
        total = 0
        packed = 0
        encrypted = 0
        for i in infos[:2000]:
            total += i.file_size
            packed += i.compress_size
            if i.flag_bits & 0x1:
                encrypted += 1
            rows.append([i.filename, i.file_size, "%04d-%02d-%02d %02d:%02d" % i.date_time[:5]])
        s = r.section("archive", "Arkiv")
        s.add("entries", "Filer", len(infos))
        s.add("total_size", "Udpakket størrelse (bytes)", total)
        s.add("encrypted_entries", "Krypterede filer", encrypted or None)
        s.add("comment", "Kommentar", z.comment.decode("utf-8", "replace") if z.comment else None)
        s.table("Indhold", ["Navn", "Bytes", "Ændret"], rows)
    risky = [row[0] for row in rows if PurePosixPath(row[0]).suffix.lower() in RISKY_EXT]
    if risky:
        r.find("warning", f"Arkivet indeholder filer, der kan køre kode: {', '.join(risky[:10])}.")
    if encrypted:
        r.find("notice", f"{encrypted} fil(er) i arkivet er krypteret.")
    if packed and total / packed > 100:
        r.find("warning", f"Pakkes ud til {total / packed:.0f} gange størrelsen. Mulig zip-bombe.")
    r.text = "\n".join(row[0] for row in rows)
    return r

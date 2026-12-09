"""File type detection from content (magic bytes), not from the extension."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import olefile


@dataclass(frozen=True)
class Kind:
    kind: str  # analyzer key: image, pdf, ooxml, ole, eml, msg, zip, other
    label: str
    mime: str
    extensions: tuple[str, ...]


IMAGE_MAGIC: list[tuple[bytes, Kind]] = [
    (b"\xff\xd8\xff", Kind("image", "JPEG-billede", "image/jpeg", (".jpg", ".jpeg", ".jfif"))),
    (b"\x89PNG\r\n\x1a\n", Kind("image", "PNG-billede", "image/png", (".png",))),
    (b"GIF87a", Kind("image", "GIF-billede", "image/gif", (".gif",))),
    (b"GIF89a", Kind("image", "GIF-billede", "image/gif", (".gif",))),
    (b"II*\x00", Kind("image", "TIFF-billede", "image/tiff", (".tif", ".tiff", ".dng", ".nef", ".cr2", ".arw"))),
    (b"MM\x00*", Kind("image", "TIFF-billede", "image/tiff", (".tif", ".tiff", ".dng", ".nef", ".cr2", ".arw"))),
    (b"BM", Kind("image", "BMP-billede", "image/bmp", (".bmp",))),
]

HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heim", b"heis", b"avif"}

PDF = Kind("pdf", "PDF-dokument", "application/pdf", (".pdf",))
EML = Kind("eml", "E-mail (.eml)", "message/rfc822", (".eml",))
MSG = Kind("msg", "Outlook-e-mail (.msg)", "application/vnd.ms-outlook", (".msg",))
ZIP = Kind("zip", "ZIP-arkiv", "application/zip", (".zip",))
TEXT = Kind("text", "Tekstfil", "text/plain", ())
OTHER = Kind("other", "Ukendt filtype", "application/octet-stream", ())

OOXML = {
    "word": Kind("ooxml", "Word-dokument", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", (".docx", ".docm", ".dotx", ".dotm")),
    "xl": Kind("ooxml", "Excel-regneark", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", (".xlsx", ".xlsm", ".xltx", ".xltm")),
    "ppt": Kind("ooxml", "PowerPoint-præsentation", "application/vnd.openxmlformats-officedocument.presentationml.presentation", (".pptx", ".pptm", ".potx", ".potm", ".ppsx")),
}

OLE = {
    "WordDocument": Kind("ole", "Word-dokument (97-2003)", "application/msword", (".doc", ".dot")),
    "Workbook": Kind("ole", "Excel-regneark (97-2003)", "application/vnd.ms-excel", (".xls", ".xlt")),
    "Book": Kind("ole", "Excel-regneark (95)", "application/vnd.ms-excel", (".xls",)),
    "PowerPoint Document": Kind("ole", "PowerPoint (97-2003)", "application/vnd.ms-powerpoint", (".ppt", ".pps", ".pot")),
    "EncryptionInfo": Kind("ole", "Krypteret Office-dokument", "application/x-ole-encrypted", (".docx", ".xlsx", ".pptx", ".docm", ".xlsm", ".pptm")),
}
OLE_GENERIC = Kind("ole", "OLE-container", "application/x-ole-storage", ())

EML_HEADER = re.compile(
    rb"^(Received|From|To|Subject|Date|Message-ID|Return-Path|MIME-Version|Delivered-To|X-[\w-]+):",
    re.IGNORECASE | re.MULTILINE,
)


def detect(path: Path) -> Kind:
    with path.open("rb") as f:
        head = f.read(8192)

    for magic, kind in IMAGE_MAGIC:
        if head.startswith(magic):
            return kind
    if head[4:8] == b"ftyp" and head[8:12] in HEIF_BRANDS:
        return Kind("image", "HEIC/HEIF-billede", "image/heic", (".heic", ".heif", ".avif"))
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return Kind("image", "WebP-billede", "image/webp", (".webp",))
    if b"%PDF-" in head[:1024]:
        return PDF
    if head.startswith(b"PK\x03\x04"):
        return _detect_zip(path)
    if head.startswith(olefile.MAGIC):
        return _detect_ole(path)
    if len(EML_HEADER.findall(head)) >= 3:
        return EML
    if head and _is_text(head):
        return TEXT
    return OTHER


def _is_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError as e:
        # A multi-byte character can be cut off at the end of the sample.
        return e.start >= len(head) - 3


def _detect_zip(path: Path) -> Kind:
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
    except zipfile.BadZipFile:
        return ZIP
    if "[Content_Types].xml" in names:
        for prefix, kind in OOXML.items():
            if any(n.startswith(prefix + "/") for n in names):
                return kind
    return ZIP


def _detect_ole(path: Path) -> Kind:
    try:
        with olefile.OleFileIO(str(path)) as ole:
            streams = {"/".join(s) for s in ole.listdir(streams=True, storages=True)}
    except OSError:
        return OLE_GENERIC
    if any(s.startswith("__substg1.0_") for s in streams):
        return MSG
    for stream, kind in OLE.items():
        if stream in streams:
            return kind
    return OLE_GENERIC

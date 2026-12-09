"""Images: format, EXIF, GPS, XMP and PNG text chunks. Pixels are never decoded."""

from __future__ import annotations

import re
from pathlib import Path

from PIL import ExifTags, Image
from pillow_heif import register_heif_opener

from ..detect import Kind
from ..report import AnalyzerResult

register_heif_opener()
# Pixels are never decoded, so the decompression-bomb guard only blocks large panoramas.
Image.MAX_IMAGE_PIXELS = None

EDITORS = ("photoshop", "lightroom", "gimp", "affinity", "pixelmator", "snapseed", "canva", "picsart", "facetune", "paint.net", "capture one")

BASE_TAGS = {
    ExifTags.Base.Make: ("make", "Kameramærke"),
    ExifTags.Base.Model: ("model", "Kameramodel"),
    ExifTags.Base.Software: ("software", "Software"),
    ExifTags.Base.DateTime: ("datetime", "Dato (sidst gemt)"),
    ExifTags.Base.Artist: ("artist", "Fotograf/kunstner"),
    ExifTags.Base.Copyright: ("copyright", "Copyright"),
    ExifTags.Base.ImageDescription: ("description", "Beskrivelse"),
    ExifTags.Base.HostComputer: ("host_computer", "Computer"),
}
EXIF_TAGS = {
    ExifTags.Base.DateTimeOriginal: ("datetime_original", "Dato (optaget)"),
    ExifTags.Base.DateTimeDigitized: ("datetime_digitized", "Dato (digitaliseret)"),
    ExifTags.Base.OffsetTimeOriginal: ("offset_original", "Tidszone (optaget)"),
    ExifTags.Base.LensMake: ("lens_make", "Objektivmærke"),
    ExifTags.Base.LensModel: ("lens_model", "Objektiv"),
    ExifTags.Base.BodySerialNumber: ("body_serial", "Kamerets serienummer"),
    ExifTags.Base.LensSerialNumber: ("lens_serial", "Objektivets serienummer"),
    ExifTags.Base.CameraOwnerName: ("owner", "Kameraets ejer"),
    ExifTags.Base.ImageUniqueID: ("unique_id", "Billed-ID"),
}
XMP_FIELDS = {
    "CreatorTool": ("xmp_creator_tool", "XMP: program"),
    "creator": ("xmp_creator", "XMP: ophav"),
    "History": ("xmp_history", "XMP: redigeringshistorik"),
    "DocumentID": ("xmp_document_id", "XMP: dokument-ID"),
    "OriginalDocumentID": ("xmp_original_id", "XMP: oprindeligt dokument-ID"),
}


def analyze(path: Path, kind: Kind) -> AnalyzerResult:
    r = AnalyzerResult()
    with Image.open(path) as im:
        info = r.section("image", "Billede")
        info.add("format", "Format", im.format)
        info.add("dimensions", "Dimensioner", f"{im.width} × {im.height} px")
        info.add("mode", "Farvetilstand", im.mode)
        info.add("frames", "Billeder i filen", getattr(im, "n_frames", 1) if getattr(im, "n_frames", 1) > 1 else None)
        dpi = im.info.get("dpi")
        info.add("dpi", "DPI", f"{float(dpi[0]):.0f}" if dpi else None)

        exif = im.getexif()
        ex = r.section("exif", "EXIF")
        for tag, (key, label) in BASE_TAGS.items():
            ex.add(key, label, _clean(exif.get(tag)))
        sub = exif.get_ifd(ExifTags.IFD.Exif)
        for tag, (key, label) in EXIF_TAGS.items():
            ex.add(key, label, _clean(sub.get(tag)))

        gps = _gps(exif.get_ifd(ExifTags.IFD.GPSInfo))
        if gps:
            g = r.section("gps", "GPS-position")
            g.add("latitude", "Breddegrad", gps["lat"])
            g.add("longitude", "Længdegrad", gps["lon"])
            g.add("coordinates", "Koordinater", f"{gps['lat']}, {gps['lon']}")
            g.add("altitude", "Højde (m)", gps.get("alt"))
            g.add("gps_time", "GPS-tid (UTC)", gps.get("time"))
            r.find("warning", f"Billedet indeholder GPS-position: {gps['lat']}, {gps['lon']}.")

        text_chunks = {k: v for k, v in im.info.items() if isinstance(v, str) and k not in ("icc_profile", "exif", "xmp", "XML:com.adobe.xmp")}
        if text_chunks:
            t = r.section("text_chunks", "Indlejret tekst")
            for k, v in text_chunks.items():
                t.add(f"chunk_{k}", k, v[:2000])
            r.text += "\n".join(text_chunks.values())

        xmp = _xmp(im)
        if xmp:
            x = r.section("xmp", "XMP")
            for name, (key, label) in XMP_FIELDS.items():
                x.add(key, label, xmp.get(name))

        software = " / ".join(dict.fromkeys(str(v).strip() for v in (exif.get(ExifTags.Base.Software), xmp.get("CreatorTool")) if v))
        if any(e in software.lower() for e in EDITORS):
            r.find("notice", f"Billedet har været gennem redigeringsprogram: {software}.")
        if xmp.get("History"):
            r.find("notice", "XMP-historik viser, at billedet er redigeret.")
        original, saved = sub.get(ExifTags.Base.DateTimeOriginal), exif.get(ExifTags.Base.DateTime)
        if original and saved and original != saved:
            r.find("info", f"Optaget {original}, men sidst gemt {saved}.")
        if im.format in ("JPEG", "HEIF", "TIFF") and not exif:
            r.find("info", "Ingen EXIF-data. Typisk for billeder hentet fra sociale medier eller renset med vilje.")
        if exif.get(ExifTags.Base.Make) or exif.get(ExifTags.Base.Model):
            r.find("info", f"Taget med {_clean(exif.get(ExifTags.Base.Make)) or ''} {_clean(exif.get(ExifTags.Base.Model)) or ''}".rstrip() + ".")

    for s in r.sections:
        for f in s.fields:
            if isinstance(f.value, str):
                r.text += "\n" + f.value
    return r


def _clean(v):
    if v is None:
        return None
    if isinstance(v, bytes):
        v = v.decode("utf-8", "replace")
    return str(v).strip("\x00 ").strip() or None


def _gps(ifd) -> dict | None:
    def deg(vals, ref):
        d, m, s = (float(x) for x in vals)
        value = d + m / 60 + s / 3600
        return round(-value if ref in ("S", "W") else value, 6)

    try:
        lat = deg(ifd[2], ifd.get(1))
        lon = deg(ifd[4], ifd.get(3))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    out = {"lat": lat, "lon": lon}
    if 6 in ifd:
        try:
            alt = float(ifd[6])
            out["alt"] = round(-alt if ifd.get(5) in (1, b"\x01") else alt, 1)
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    if 7 in ifd and 29 in ifd:
        try:
            h, m, s = (float(x) for x in ifd[7])
            out["time"] = f"{ifd[29]} {int(h):02d}:{int(m):02d}:{int(s):02d}"
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    return out


def _xmp(im: Image.Image) -> dict[str, str]:
    raw = im.info.get("xmp") or im.info.get("XML:com.adobe.xmp")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    if not raw:
        return {}
    out: dict[str, str] = {}
    for name in XMP_FIELDS:
        # Attribute form: xmp:CreatorTool="..."; element form: <xmp:CreatorTool>...</xmp:CreatorTool>
        m = re.search(rf'\w+:{name}="([^"]*)"', raw) or re.search(rf"<\w+:{name}>(.*?)</\w+:{name}>", raw, re.S)
        if m:
            value = re.sub(r"<[^>]+>", " ", m.group(1))
            value = re.sub(r"\s+", " ", value).strip()
            if value:
                out[name] = value[:2000]
    return out

"""Builds small sample files of each supported type in a temp dir."""

from __future__ import annotations

import zipfile
from email.message import EmailMessage
from pathlib import Path

import pytest
from PIL import ExifTags, Image
from pypdf import PdfWriter
from pypdf.actions import JavaScript

CT = '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>'
CORE = """<?xml version="1.0"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
 xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/">
 <dc:creator>Anna Hansen</dc:creator><cp:lastModifiedBy>Bo Jensen</cp:lastModifiedBy>
 <dcterms:created>2024-03-01T09:00:00Z</dcterms:created><cp:revision>7</cp:revision>
</cp:coreProperties>"""
APP = """<?xml version="1.0"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">
 <Application>Microsoft Office Word</Application><Company>Firma ApS</Company><Template>Normal.dotm</Template>
</Properties>"""
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DOCUMENT = f"""<?xml version="1.0"?>
<w:document {W}><w:body>
 <w:p><w:r><w:t>Kontakt anna@firma.dk eller +45 12 34 56 78. CPR 010190-1234.</w:t></w:r></w:p>
 <w:p><w:ins w:author="Bo Jensen"><w:r><w:t>ny tekst</w:t></w:r></w:ins>
      <w:del w:author="Anna Hansen"><w:r><w:delText>hemmelig pris 100.000</w:delText></w:r></w:del></w:p>
 <w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>skjult note</w:t></w:r></w:p>
</w:body></w:document>"""
SETTINGS_RELS = """<?xml version="1.0"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate"
  Target="http://evil.example/t.dotm" TargetMode="External"/>
</Relationships>"""
WORKBOOK = """<?xml version="1.0"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets>
 <sheet name="Data" sheetId="1"/><sheet name="Løn" sheetId="2" state="veryHidden"/>
</sheets></workbook>"""


@pytest.fixture
def jpeg(tmp_path: Path) -> Path:
    p = tmp_path / "foto.jpg"
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = "Canon"
    exif[ExifTags.Base.Model] = "EOS R6"
    exif[ExifTags.Base.Software] = "Adobe Photoshop 25.0"
    exif[ExifTags.Base.DateTime] = "2024:05:02 10:00:00"
    exif[ExifTags.IFD.Exif] = {ExifTags.Base.DateTimeOriginal: "2024:05:01 14:30:00"}
    exif[ExifTags.IFD.GPSInfo] = {1: "N", 2: (55.0, 40.0, 30.0), 3: "E", 4: (12.0, 34.0, 12.0)}
    Image.new("RGB", (40, 30), "red").save(p, exif=exif)
    return p


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    p = tmp_path / "rapport.pdf"
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    w.add_metadata({"/Author": "Anna Hansen", "/Producer": "iLovePDF", "/Creator": "Microsoft Word"})
    w.add_open_action(JavaScript("app.alert('hej');"))
    w.add_attachment("bilag.txt", b"kontonummer DK5000400440116243")
    with p.open("wb") as f:
        w.write(f)
    return p


@pytest.fixture
def docx(tmp_path: Path) -> Path:
    p = tmp_path / "notat.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("docProps/core.xml", CORE)
        z.writestr("docProps/app.xml", APP)
        z.writestr("word/document.xml", DOCUMENT)
        z.writestr("word/_rels/settings.xml.rels", SETTINGS_RELS)
        z.writestr("word/vbaProject.bin", b"\x00" * 10)
    return p


@pytest.fixture
def xlsx(tmp_path: Path) -> Path:
    p = tmp_path / "budget.xlsx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("xl/workbook.xml", WORKBOOK)
    return p


@pytest.fixture
def eml(tmp_path: Path) -> Path:
    m = EmailMessage()
    m["Received"] = "from mx.bank.dk (mx.bank.dk [10.0.0.2]) by mail.modtager.dk; Mon, 1 Jan 2024 10:00:02 +0000"
    m["Received"] = "from [203.0.113.7] (unknown [203.0.113.7]) by mx.bank.dk; Mon, 1 Jan 2024 10:00:00 +0000"
    m["Authentication-Results"] = "mail.modtager.dk; spf=fail smtp.mailfrom=bank.dk; dkim=none"
    m["From"] = '"support@bank.dk" <noreply@bank-dk.example>'
    m["Reply-To"] = "svar@andet.example"
    m["To"] = "kunde@modtager.dk"
    m["Subject"] = "Bekræft din konto"
    m["Date"] = "Mon, 1 Jan 2024 10:00:00 +0000"
    m.set_content("Log ind på https://bank-login.example/verify inden fredag.")
    m.add_attachment(b"MZ fake", maintype="application", subtype="octet-stream", filename="faktura.exe")
    p = tmp_path / "phish.eml"
    p.write_bytes(bytes(m))
    return p

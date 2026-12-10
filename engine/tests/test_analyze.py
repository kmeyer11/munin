from __future__ import annotations

import json
from pathlib import Path

from munin_engine import cli, core, entities


def fields(report: dict) -> dict:
    return {f["key"]: f["value"] for s in report["sections"] for f in s["fields"]}


def findings(report: dict) -> str:
    return "\n".join(f"{f['level']}: {f['text']}" for f in report["findings"])


def run(path: Path) -> dict:
    report = core.analyze(path).to_dict()
    assert not report["errors"], report["errors"]
    return report


def test_jpeg_exif_and_gps(jpeg):
    r = run(jpeg)
    f = fields(r)
    assert r["kind"] == "image"
    assert f["make"] == "Canon" and f["model"] == "EOS R6"
    assert f["datetime_original"] == "2024:05:01 14:30:00"
    assert abs(f["latitude"] - 55.675) < 1e-6
    assert abs(f["longitude"] - 12.57) < 1e-6
    text = findings(r)
    assert "warning: Billedet indeholder GPS-position" in text
    assert "Photoshop" in text


def test_pdf_metadata_js_and_attachment(pdf):
    r = run(pdf)
    f = fields(r)
    assert f["author"] == "Anna Hansen"
    assert f["producer"] == "iLovePDF"
    assert f["pages"] == 1
    text = findings(r)
    assert "warning: PDF'en indeholder JavaScript." in text
    assert "1 vedhæftede fil(er)" in text
    tables = [t for s in r["sections"] for t in s["tables"]]
    assert tables[0]["rows"][0][0] == "bilag.txt"


def test_docx_metadata_changes_hidden_text_and_template(docx):
    r = run(docx)
    f = fields(r)
    assert r["kind_label"] == "Word-dokument"
    assert f["author"] == "Anna Hansen" and f["last_modified_by"] == "Bo Jensen"
    assert f["company"] == "Firma ApS"
    assert f["deleted_text"] == "hemmelig pris 100.000"
    assert f["hidden_text"] == "skjult note"
    text = findings(r)
    assert "makroer" in text
    assert "henter indhold udefra" in text and "evil.example" in text
    assert "Slettet tekst" in text
    assert r["entities"]["email"] == ["anna@firma.dk"]
    assert r["entities"]["phone"] == ["+4512345678"]
    assert r["entities"]["cpr"] == ["010190-1234"]


def test_xlsx_very_hidden_sheet(xlsx):
    r = run(xlsx)
    assert "Skjulte ark: Løn" in findings(r)
    assert "veryHidden" in findings(r)


def test_eml_route_auth_and_spoofing(eml):
    r = run(eml)
    f = fields(r)
    assert r["kind"] == "eml"
    assert f["subject"] == "Bekræft din konto"
    assert f["spf"] == "fail"
    route = next(t for s in r["sections"] for t in s["tables"] if t["title"] == "Received")
    assert route["rows"][0][1].startswith("[203.0.113.7]")  # oldest hop first
    assert route["rows"][0][2] == "mx.bank.dk"
    assert route["rows"][0][3] == "Mon, 1 Jan 2024 10:00:00 +0000"
    text = findings(r)
    assert "SPF" in text
    assert "andet.example" in text
    assert "Afsendernavnet viser en anden adresse" in text
    assert "faktura.exe" in text
    assert "https://bank-login.example/verify" in r["entities"]["url"]
    assert "203.0.113.7" in r["entities"]["ipv4"]


def test_extension_mismatch(pdf, tmp_path):
    fake = tmp_path / "billede.jpg"
    fake.write_bytes(pdf.read_bytes())
    r = run(fake)
    assert r["kind"] == "pdf"
    assert r["findings"][0]["level"] == "warning"
    assert ".jpg passer ikke" in r["findings"][0]["text"]


def test_broken_file_still_gives_basics(tmp_path):
    p = tmp_path / "ødelagt.pdf"
    p.write_bytes(b"%PDF-1.7\n garbage")
    r = core.analyze(p).to_dict()
    assert r["file"]["sha256"]
    assert r["kind"] == "pdf"


def test_unknown_binary_uses_strings(tmp_path):
    p = tmp_path / "data.bin"
    p.write_bytes(b"\x00\x01\x02 kontakt: spion@example.org \x00\xff" + "secret@example.net".encode("utf-16-le"))
    r = run(p)
    assert r["kind"] == "other"
    assert set(r["entities"]["email"]) == {"spion@example.org", "secret@example.net"}


def test_entities_validation():
    e = entities.extract("IBAN DK50 0040 0440 1162 43 og DK00 1111 2222 3333 44. CPR 311399-1234 og 290200-1234. 20240101")
    assert e["iban"] == ["DK5000400440116243"]
    assert e["cpr"] == ["290200-1234"]
    assert "phone" not in e


def test_cli_json_and_markdown(docx, capsys):
    assert cli.main(["analyze", str(docx)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["kind"] == "ooxml"
    assert cli.main(["analyze", str(docx), "--format", "md"]) == 0
    md = capsys.readouterr().out
    assert md.startswith("# notat.docx")
    assert "## Fund" in md


def test_cli_missing_file(capsys):
    assert cli.main(["analyze", "/findes/ikke"]) == 2
    assert "findes ikke" in json.loads(capsys.readouterr().out)["error"]


def test_cli_pdf(eml, tmp_path, capsys):
    out = tmp_path / "rapport.pdf"
    assert cli.main(["analyze", str(eml), "--format", "pdf", "--out", str(out), "--case", "Sag 1", "--analyst", "KM"]) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(out.resolve())
    from pypdf import PdfReader

    text = "\n".join(p.extract_text() for p in PdfReader(out).pages)
    assert "phish.eml" in text and "Sag 1" in text and "ADVARSEL" in text
    assert "Bekræft din konto" in text  # æ survives: bundled Unicode font


def _pdf_text(path) -> str:
    from pypdf import PdfReader

    return "\n".join(p.extract_text() for p in PdfReader(path).pages)


def test_cli_render_uses_given_report(eml, tmp_path, capsys, monkeypatch):
    """The app exports the report it already shows, so the file is not read again."""
    report = run(eml)
    report["file"]["name"] = "vist-i-appen.eml"
    out = tmp_path / "r.pdf"
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps(report)))
    assert cli.main(["render", "-", "--format", "pdf", "--out", str(out), "--case", "Sag 2"]) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(out.resolve())
    text = _pdf_text(out)
    assert "vist-i-appen.eml" in text and "Sag 2" in text


def test_include_leaves_out_parts(eml, tmp_path, capsys):
    report_path = tmp_path / "r.json"
    report_path.write_text(json.dumps(run(eml)), encoding="utf-8")
    assert cli.main(["render", str(report_path), "--format", "md", "--include", "file"]) == 0
    md = capsys.readouterr().out
    assert "## Fund" not in md and "## Headers" not in md and "## Fundet i teksten" not in md
    assert "## Fil" in md

    out = tmp_path / "r.pdf"
    assert cli.main(["render", str(report_path), "--format", "pdf", "--out", str(out), "--include", "findings"]) == 0
    text = _pdf_text(out)
    assert "ADVARSEL" in text and "Fil og hashes" not in text and "Headers" not in text


def test_include_rejects_unknown_part(eml):
    import pytest

    with pytest.raises(SystemExit):
        cli.main(["analyze", str(eml), "--include", "alt"])

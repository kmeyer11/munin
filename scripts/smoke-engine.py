"""Smoke test of the built engine folder: the same calls the app makes, with æøå in names and content.

Run after build-sidecar.py: python3 scripts/smoke-engine.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "app" / "src-tauri" / "engine" / ("munin-engine.exe" if sys.platform == "win32" else "munin-engine")
MAIL = (
    "From: \"Kundeservice\" <no-reply@bank-dk.example>\r\nTo: mette@modtager.dk\r\n"
    "Subject: =?utf-8?q?Sp=C3=A6rret_konto?=\r\nDate: Tue, 03 Dec 2024 08:14:00 +0000\r\n"
    "Content-Type: text/plain; charset=utf-8\r\n\r\nBekræft på https://bank-dk.example/login eller ring +45 70 12 34 56.\r\n"
)


def run(*args: str, stdin: bytes | None = None) -> dict:
    out = subprocess.run([str(EXE), *args], input=stdin, capture_output=True, check=False)
    if out.returncode != 0:
        sys.exit(f"{' '.join(args[:1])} fejlede ({out.returncode}): {out.stdout!r} {out.stderr.decode(errors='replace')}")
    return json.loads(out.stdout)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="munin-æøå-") as tmp:
        mail = Path(tmp) / "spærret konto.eml"
        mail.write_bytes(MAIL.encode("utf-8"))
        report = run("analyze", str(mail))
        assert report["kind"] == "eml", report["kind"]
        assert report["file"]["name"] == "spærret konto.eml"
        assert "Bekræft" in json.dumps(report, ensure_ascii=False)

        pdf = Path(tmp) / "rapport æøå.pdf"
        written = run("render", "-", "--format", "pdf", "--out", str(pdf), "--case", "Sag Ø", "--include", "findings,file",
                      stdin=json.dumps(report).encode("utf-8"))
        assert Path(written["written"]).stat().st_size > 10_000
        md = Path(tmp) / "rapport.md"
        run("render", "-", "--format", "md", "--out", str(md), stdin=json.dumps(report).encode("utf-8"))
        assert "spærret konto.eml" in md.read_text(encoding="utf-8")
    print("engine smoke test ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Render a report as an A4 PDF. Made locally with bundled fonts, so it looks the same on macOS and Windows."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from fpdf import FPDF, FontFace
from fpdf.enums import TableBordersLayout, XPos, YPos

from . import entities
from .report import PARTS, keep_sections

ASSETS = Path(__file__).parent / "assets"
LEVEL = {"warning": "ADVARSEL", "notice": "BEMÆRK", "info": "INFO"}
COLORS = {"warning": (192, 80, 60), "notice": (176, 141, 87), "info": (91, 120, 153)}
TINTS = {"warning": (250, 238, 235), "notice": (248, 243, 234), "info": (236, 241, 246)}
INK = (30, 31, 36)
MUTED = (110, 110, 118)
LINE = (222, 222, 226)
BRASS = (176, 141, 87)
MONO_KEYS = {"sha256", "sha1", "md5", "message_id", "coordinates", "latitude", "longitude", "mime", "size_bytes", "entropy"}
MONO_COLS = {"SHA-256", "#", "URL", "Mål"}


class _Doc(FPDF):
    def __init__(self, report: dict[str, Any], generated: str):
        super().__init__(format="A4", unit="mm")
        self.report = report
        self.generated = generated
        self.set_margins(18, 22, 18)
        self.set_auto_page_break(True, margin=20)
        fonts = ASSETS / "fonts"
        self.add_font("sans", "", fonts / "DejaVuSans.ttf")
        self.add_font("sans", "B", fonts / "DejaVuSans-Bold.ttf")
        self.add_font("mono", "", fonts / "DejaVuSansMono.ttf")
        self.set_title(f"Munin-rapport: {report['file']['name']}")
        self.set_creator(f"Munin-motor {report['engine_version']}")
        self.set_producer("Munin")

    def header(self):
        self.image(ASSETS / "logo-paper.png", x=18, y=9, h=8)
        self.set_xy(31, 10.2)
        self.set_font("mono", "", 9)
        self.set_text_color(*INK)
        self.set_char_spacing(2.2)
        self.cell(40, 5, "MUNIN")
        self.set_char_spacing(0)
        self.set_font("sans", "", 8)
        self.set_text_color(*MUTED)
        self.set_xy(100, 10.2)
        self.cell(92, 5, "Filanalyse", align="R")
        self.set_draw_color(*BRASS)
        self.set_line_width(0.4)
        self.line(18, 19, 192, 19)
        self.set_y(24)

    def footer(self):
        self.set_y(-14)
        self.set_draw_color(*LINE)
        self.set_line_width(0.2)
        self.line(18, self.get_y() - 1, 192, self.get_y() - 1)
        self.set_font("sans", "", 7.5)
        self.set_text_color(*MUTED)
        self.cell(140, 5, f"Lavet lokalt af Munin-motor {self.report['engine_version']} · {self.generated} · Fund er spor, ikke beviser.")
        self.cell(34, 5, f"Side {self.page_no()} af {{nb}}", align="R")

    def h2(self, text: str):
        if self.get_y() > 250:
            self.add_page()
        self.ln(4)
        self.set_font("sans", "B", 11.5)
        self.set_text_color(*INK)
        self.cell(0, 7, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(1)


def render(
    report: dict[str, Any],
    case: str | None = None,
    analyst: str | None = None,
    include: frozenset[str] = frozenset(PARTS),
) -> bytes:
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")
    pdf = _Doc(report, generated)
    pdf.add_page()
    files = next((s for s in report["sections"] if s["id"] == "file"), None)
    size = next((f["value"] for f in files["fields"] if f["key"] == "size"), "") if files else ""

    pdf.set_font("sans", "B", 17)
    pdf.set_text_color(*INK)
    pdf.multi_cell(0, 8, report["file"]["name"], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("sans", "", 9.5)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 6, f"{report['kind_label']} · {size} · analyseret {generated}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)

    summary = [("SHA-256", report["file"]["sha256"], True)]
    if case:
        summary.insert(0, ("Sag", case, False))
    if analyst:
        summary.insert(1 if case else 0, ("Udarbejdet af", analyst, False))
    _kv(pdf, [(k, v, m) for k, v, m in summary], shaded=True)

    if "findings" in include and report["findings"]:
        pdf.h2(f"Fund ({len(report['findings'])})")
        for f in report["findings"]:
            _finding(pdf, f["level"], f["text"])

    sections = keep_sections(report, include)
    for s in sections:
        if s["id"] != "file":
            _section(pdf, s)

    if "entities" in include and report["entities"]:
        pdf.h2("Fundet i teksten")
        _kv(pdf, [(f"{entities.LABELS.get(k, k)} ({len(v)})", "\n".join(v), True) for k, v in report["entities"].items()])

    if files and files in sections:
        _section(pdf, {**files, "title": "Fil og hashes"})

    if report["errors"]:
        pdf.h2("Fejl under analyse")
        pdf.set_font("sans", "", 9)
        for e in report["errors"]:
            pdf.multi_cell(0, 5, f"• {e}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    return bytes(pdf.output())


def _finding(pdf: _Doc, level: str, text: str):
    color, tint = COLORS[level], TINTS[level]
    pdf.set_font("sans", "", 9.5)
    lines = pdf.multi_cell(148, 5, text, align="L", dry_run=True, output="LINES")
    h = max(len(lines) * 5 + 4, 9)
    if pdf.get_y() + h > pdf.page_break_trigger:
        pdf.add_page()
    x, y = pdf.l_margin, pdf.get_y()
    pdf.set_fill_color(*tint)
    pdf.rect(x, y, 174, h, style="F")
    pdf.set_fill_color(*color)
    pdf.rect(x, y, 1.2, h, style="F")
    pdf.set_xy(x + 4, y + 2)
    pdf.set_font("sans", "B", 7.5)
    pdf.set_text_color(*color)
    pdf.cell(20, 5, LEVEL[level])
    pdf.set_xy(x + 24, y + 2)
    pdf.set_font("sans", "", 9.5)
    pdf.set_text_color(*INK)
    pdf.multi_cell(148, 5, text, align="L")
    pdf.set_y(y + h + 1.5)


def _kv(pdf: _Doc, rows: list[tuple[str, Any, bool]], shaded: bool = False):
    _reset(pdf)
    pdf.set_line_width(0.2)
    label = FontFace(family="sans", size_pt=8.5, color=MUTED)
    with pdf.table(
        col_widths=(52, 122),
        first_row_as_headings=False,
        borders_layout=TableBordersLayout.HORIZONTAL_LINES,
        text_align="LEFT",
        line_height=4.8,
        padding=(1.6, 2, 1.6, 0),
        cell_fill_color=(247, 246, 243) if shaded else None,
        cell_fill_mode="ALL" if shaded else "NONE",
    ) as t:
        for k, v, mono in rows:
            row = t.row()
            row.cell(str(k), style=label)
            row.cell(str(v), style=FontFace(family="mono" if mono else "sans", size_pt=8 if mono else 9, color=INK))


def _reset(pdf: _Doc):
    """Tables inherit font style and fill colour from whatever was drawn last (e.g. a finding's bar)."""
    pdf.set_font("sans", "", 9)
    pdf.set_fill_color(255, 255, 255)
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.2)


def _section(pdf: _Doc, s: dict[str, Any]):
    pdf.h2(s["title"])
    if s["fields"]:
        _kv(pdf, [(f["label"], f["value"], f["key"] in MONO_KEYS) for f in s["fields"]])
    for t in s["tables"]:
        pdf.ln(2)
        pdf.set_font("sans", "B", 8.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(0, 5, t["title"].upper(), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        _table(pdf, t)


def _table(pdf: _Doc, t: dict[str, Any]):
    cols = t["columns"]
    weights = [0.4 if c == "#" else 1.6 if c in ("SHA-256", "Fra", "Navn", "Tekst", "Mål", "URL") else 1.0 for c in cols]
    total = sum(weights)
    widths = tuple(174 * w / total for w in weights)
    _reset(pdf)
    head = FontFace(family="sans", emphasis="BOLD", size_pt=8, color=INK, fill_color=(240, 239, 235))
    pdf.set_draw_color(*LINE)
    with pdf.table(
        col_widths=widths,
        headings_style=head,
        borders_layout=TableBordersLayout.HORIZONTAL_LINES,
        text_align="LEFT",
        line_height=4.4,
        padding=(1.4, 1.5, 1.4, 1.5),
        repeat_headings=1,
    ) as table:
        row = table.row()
        for c in cols:
            row.cell(c)
        for r in t["rows"]:
            row = table.row()
            for c, v in zip(cols, r):
                row.cell(str(v), style=FontFace(family="mono" if c in MONO_COLS else "sans", size_pt=7.5 if c in MONO_COLS else 8.5, color=INK))

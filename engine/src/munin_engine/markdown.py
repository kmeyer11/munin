"""Render a report as Markdown, for saving next to a case."""

from __future__ import annotations

import datetime as dt
from typing import Any

from . import entities
from .report import PARTS, keep_sections

LEVEL = {"warning": "Advarsel", "notice": "Bemærk", "info": "Info"}


def render(
    report: dict[str, Any],
    case: str | None = None,
    analyst: str | None = None,
    include: frozenset[str] = frozenset(PARTS),
) -> str:
    out = [f"# {report['file']['name']}", ""]
    out.append(f"{report['kind_label']} · analyseret {dt.datetime.now().astimezone().isoformat(timespec='seconds')} · Munin-motor {report['engine_version']}")
    out.append("")
    if case:
        out.append(f"- **Sag:** {case}")
    if analyst:
        out.append(f"- **Udarbejdet af:** {analyst}")
    out += [f"- **SHA-256:** `{report['file']['sha256']}`", ""]

    if "findings" in include and report["findings"]:
        out += ["## Fund", ""]
        out += [f"- **{LEVEL[f['level']]}:** {f['text']}" for f in report["findings"]]
        out.append("")

    for s in keep_sections(report, include):
        out += [f"## {s['title']}", ""]
        if s["fields"]:
            out += ["| Felt | Værdi |", "| --- | --- |"]
            out += [f"| {_cell(f['label'])} | {_cell(f['value'])} |" for f in s["fields"]]
            out.append("")
        for t in s["tables"]:
            out += [f"**{t['title']}**", ""]
            out.append("| " + " | ".join(t["columns"]) + " |")
            out.append("|" + " --- |" * len(t["columns"]))
            out += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in t["rows"]]
            out.append("")

    if "entities" in include and report["entities"]:
        out += ["## Fundet i teksten", ""]
        for key, values in report["entities"].items():
            out += [f"**{entities.LABELS.get(key, key)}** ({len(values)})", ""]
            out += [f"- `{v}`" for v in values]
            out.append("")

    if report["errors"]:
        out += ["## Fejl under analyse", ""] + [f"- {e}" for e in report["errors"]] + [""]
    return "\n".join(out)


def _cell(v: Any) -> str:
    return str(v).replace("|", "\\|").replace("\r", "").replace("\n", "<br>")

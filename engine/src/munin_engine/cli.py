"""Command line entry point. The desktop app calls this as a sidecar and reads JSON from stdout."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from pathlib import Path
from typing import Any

from . import __version__, core, markdown, pdfreport
from .report import PARTS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="munin-engine", description="Lokal filanalyse. Intet sendes ud af maskinen.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="analysér en fil")
    a.add_argument("path")
    r = sub.add_parser("render", help="lav PDF eller Markdown af en rapport, appen allerede har (JSON-fil, eller - for stdin)")
    r.add_argument("report")
    for p in (a, r):
        p.add_argument("--format", choices=["json", "md", "pdf"], default="json" if p is a else "pdf")
        p.add_argument("--out", help="skriv til denne fil i stedet for stdout (krævet for pdf)")
        p.add_argument("--case", help="sagsnavn eller reference i rapporten")
        p.add_argument("--analyst", help="hvem rapporten er udarbejdet af")
        p.add_argument("--include", type=_parts, default=frozenset(PARTS), help=f"dele med i rapporten, kommasepareret: {','.join(PARTS)}")
    args = parser.parse_args(argv)
    if args.format == "pdf" and not args.out:
        parser.error("--format pdf kræver --out")

    # pypdf logs font and xref quirks that say nothing about the file's content.
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    # Sidecar output must be UTF-8 regardless of the Windows console code page.
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.cmd == "render":
            report = _load(args.report)
        else:
            report = core.analyze(args.path).to_dict()
    except FileNotFoundError:
        missing = args.report if args.cmd == "render" else args.path
        print(json.dumps({"error": f"Filen findes ikke: {missing}"}, ensure_ascii=False))
        return 2
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1

    opts = {"case": args.case, "analyst": args.analyst, "include": args.include}
    if args.format == "pdf":
        Path(args.out).write_bytes(pdfreport.render(report, **opts))
        print(json.dumps({"written": str(Path(args.out).resolve())}, ensure_ascii=False))
        return 0
    if args.format == "md":
        text = markdown.render(report, **opts)
    else:
        text = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(json.dumps({"written": str(Path(args.out).resolve())}, ensure_ascii=False))
    else:
        print(text)
    return 0


def _parts(value: str) -> frozenset[str]:
    parts = frozenset(p.strip() for p in value.split(",") if p.strip())
    unknown = parts - set(PARTS)
    if unknown:
        raise argparse.ArgumentTypeError(f"ukendt del: {', '.join(sorted(unknown))} (vælg blandt {','.join(PARTS)})")
    return parts


def _load(source: str) -> dict[str, Any]:
    if source == "-":
        # Raw bytes, so the Windows console code page cannot garble æøå on the way in.
        stream = getattr(sys.stdin, "buffer", sys.stdin)
        return json.loads(stream.read())
    return json.loads(Path(source).read_text(encoding="utf-8"))


if __name__ == "__main__":
    raise SystemExit(main())

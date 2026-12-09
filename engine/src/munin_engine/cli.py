"""Command line entry point. The desktop app calls this as a sidecar and reads JSON from stdout."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from pathlib import Path

from . import __version__, core, markdown, pdfreport


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="munin-engine", description="Lokal filanalyse. Intet sendes ud af maskinen.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="analysér en fil")
    a.add_argument("path")
    a.add_argument("--format", choices=["json", "md", "pdf"], default="json")
    a.add_argument("--out", help="skriv til denne fil i stedet for stdout (krævet for pdf)")
    a.add_argument("--case", help="sagsnavn eller reference i rapporten")
    a.add_argument("--analyst", help="hvem rapporten er udarbejdet af")
    args = parser.parse_args(argv)
    if args.format == "pdf" and not args.out:
        parser.error("--format pdf kræver --out")

    # pypdf logs font and xref quirks that say nothing about the file's content.
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    # Sidecar output must be UTF-8 regardless of the Windows console code page.
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        report = core.analyze(args.path).to_dict()
    except FileNotFoundError:
        print(json.dumps({"error": f"Filen findes ikke: {args.path}"}, ensure_ascii=False))
        return 2
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1

    if args.format == "pdf":
        Path(args.out).write_bytes(pdfreport.render(report, case=args.case, analyst=args.analyst))
        print(json.dumps({"written": str(Path(args.out).resolve())}, ensure_ascii=False))
        return 0
    if args.format == "md":
        text = markdown.render(report, case=args.case, analyst=args.analyst)
    else:
        text = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(json.dumps({"written": str(Path(args.out).resolve())}, ensure_ascii=False))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

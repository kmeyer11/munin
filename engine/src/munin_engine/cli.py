"""Command line entry point. The desktop app calls this as a sidecar and reads JSON from stdout."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from . import __version__, core, markdown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="munin-engine", description="Lokal filanalyse. Intet sendes ud af maskinen.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="analysér en fil")
    a.add_argument("path")
    a.add_argument("--format", choices=["json", "md"], default="json")
    args = parser.parse_args(argv)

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

    if args.format == "md":
        print(markdown.render(report))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

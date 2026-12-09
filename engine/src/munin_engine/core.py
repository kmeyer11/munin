"""Analyze one file: basics for every file, then the analyzer for its type."""

from __future__ import annotations

import datetime as dt
import hashlib
import math
import re
from collections.abc import Callable
from pathlib import Path

from . import __version__, entities
from .analyzers import image, mail, office, pdf
from .detect import Kind, detect
from .report import AnalyzerResult, Finding, Report, Section

ENTROPY_LIMIT = 32 * 1024 * 1024
STRINGS_LIMIT = 8 * 1024 * 1024
CHUNK = 1024 * 1024

ANALYZERS: dict[str, Callable[[Path, Kind], AnalyzerResult]] = {
    "image": image.analyze,
    "pdf": pdf.analyze,
    "ooxml": office.analyze_ooxml,
    "ole": office.analyze_ole,
    "eml": mail.analyze_eml,
    "msg": mail.analyze_msg,
    "zip": office.analyze_zip,
    "text": lambda path, kind: AnalyzerResult(text=_read_text(path)),
}

ASCII_STRINGS = re.compile(rb"[\x20-\x7e]{6,}")
UTF16_STRINGS = re.compile(rb"(?:[\x20-\x7e]\x00){6,}")


def analyze(path: str | Path) -> Report:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)

    st = path.stat()
    kind = detect(path)
    hashes, entropy = _hash_and_entropy(path)

    basics = Section("file", "Fil")
    basics.add("name", "Navn", path.name)
    basics.add("size", "Størrelse", _human_size(st.st_size))
    basics.add("size_bytes", "Størrelse i bytes", st.st_size)
    basics.add("type", "Filtype (ud fra indhold)", kind.label)
    basics.add("mime", "MIME-type", kind.mime)
    basics.add("modified", "Ændret (filsystem)", _iso(st.st_mtime))
    birth = getattr(st, "st_birthtime", None)
    basics.add("created", "Oprettet (filsystem)", _iso(birth) if birth else None)
    for name, value in hashes.items():
        basics.add(name, name.upper(), value)
    basics.add("entropy", "Entropi (bits pr. byte)", round(entropy, 3))

    errors: list[str] = []
    result = AnalyzerResult()
    analyzer = ANALYZERS.get(kind.kind)
    if analyzer:
        try:
            result = analyzer(path, kind)
        except Exception as exc:  # A broken file must still give a report with the basics.
            errors.append(f"{kind.label}: kunne ikke læses helt ({type(exc).__name__}: {exc})")

    findings = list(result.findings)
    ext = path.suffix.lower()
    if kind.extensions and ext not in kind.extensions:
        findings.insert(0, Finding("warning", f"Endelsen {ext or '(ingen)'} passer ikke til indholdet, som er {kind.label}."))
    if entropy > 7.95 and kind.kind == "other":
        findings.append(Finding("notice", "Meget høj entropi: indholdet er sandsynligvis krypteret eller komprimeret."))

    text = result.text
    if not text and kind.kind in ("other", "ole"):
        text = _strings(path)

    return Report(
        engine_version=__version__,
        file={"name": path.name, "path": str(path.resolve()), "size": st.st_size, **hashes},
        kind=kind.kind,
        kind_label=kind.label,
        sections=[basics, *result.sections],
        findings=findings,
        entities=entities.extract(text),
        text_chars=len(text),
        errors=errors,
    )


def _hash_and_entropy(path: Path) -> tuple[dict[str, str], float]:
    md5, sha1, sha256 = hashlib.md5(), hashlib.sha1(), hashlib.sha256()
    counts = [0] * 256
    counted = 0
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            md5.update(chunk)
            sha1.update(chunk)
            sha256.update(chunk)
            if counted < ENTROPY_LIMIT:
                for b in range(256):
                    counts[b] += chunk.count(b)
                counted += len(chunk)
    entropy = 0.0
    if counted:
        for c in counts:
            if c:
                p = c / counted
                entropy -= p * math.log2(p)
    return {"sha256": sha256.hexdigest(), "sha1": sha1.hexdigest(), "md5": md5.hexdigest()}, entropy


def _read_text(path: Path) -> str:
    with path.open("rb") as f:
        return f.read(STRINGS_LIMIT).decode("utf-8", "replace")


def _strings(path: Path) -> str:
    with path.open("rb") as f:
        data = f.read(STRINGS_LIMIT)
    parts = [m.group(0).decode("ascii") for m in ASCII_STRINGS.finditer(data)]
    parts += [m.group(0).decode("utf-16-le") for m in UTF16_STRINGS.finditer(data)]
    return "\n".join(parts)


def _human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")

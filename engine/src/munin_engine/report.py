"""Report model shared by all analyzers. Serialised as JSON for the app."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Level = Literal["info", "notice", "warning"]


@dataclass
class Field:
    key: str
    label: str
    value: Any


@dataclass
class Table:
    title: str
    columns: list[str]
    rows: list[list[Any]]


@dataclass
class Section:
    id: str
    title: str
    fields: list[Field] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)

    def add(self, key: str, label: str, value: Any) -> None:
        """Add a field; empty values are skipped so reports stay short."""
        if value is None or value == "" or value == [] or value == {}:
            return
        self.fields.append(Field(key, label, value))

    def table(self, title: str, columns: list[str], rows: list[list[Any]]) -> None:
        if rows:
            self.tables.append(Table(title, columns, rows))

    def is_empty(self) -> bool:
        return not self.fields and not self.tables


@dataclass
class Finding:
    level: Level
    text: str


@dataclass
class AnalyzerResult:
    """What a format analyzer hands back to the core."""

    sections: list[Section] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    text: str = ""

    def section(self, id: str, title: str) -> Section:
        s = Section(id, title)
        self.sections.append(s)
        return s

    def find(self, level: Level, text: str) -> None:
        self.findings.append(Finding(level, text))


@dataclass
class Report:
    engine_version: str
    file: dict[str, Any]
    kind: str
    kind_label: str
    sections: list[Section]
    findings: list[Finding]
    entities: dict[str, list[str]]
    text_chars: int
    errors: list[str]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["sections"] = [s for s in d["sections"] if s["fields"] or s["tables"]]
        return d


# Parts of a report the user can leave out of an export. "details" is every section except the file basics.
PARTS = ("findings", "details", "entities", "file")


def keep_sections(report: dict[str, Any], include: frozenset[str]) -> list[dict[str, Any]]:
    """Sections to render, in report order, given the chosen parts."""
    return [s for s in report["sections"] if ("file" if s["id"] == "file" else "details") in include]

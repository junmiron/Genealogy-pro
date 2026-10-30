"""Pure intermediate model between the GEDCOM tokenizer and domain mapping.

The lossless core of Task 1.5 (mapping doc, section 10): every parsed record retains its complete
ordered line list verbatim -- known and unknown tags alike. Structured fields are extracted on top
of those lines, never instead of them, so the serializer in Task 1.6 can re-emit a file byte-stably
from this model alone.
"""

from __future__ import annotations

from dataclasses import dataclass

from genealogy_pro.gedcom.repair import Finding
from genealogy_pro.gedcom.tokenizer import GedcomLine


@dataclass(frozen=True, slots=True)
class ParsedRecord:
    """One level-0 record with its complete verbatim line list.

    ``lines[0]`` is the record-start line (the one carrying the tag and any pointer); every other
    line belongs to this record's substructure in original order.
    """

    tag: str
    lines: tuple[GedcomLine, ...] = ()
    pointer: str | None = None

    @property
    def id(self) -> str | None:
        """The record identifier without its ``@`` delimiters, or ``None`` (e.g. HEAD)."""
        if self.pointer is None:
            return None
        return self.pointer[1:-1]

    def first_value(self, tag: str) -> str | None:
        """Value of the first level-1 line with this tag, or ``None`` when absent."""
        for line in self.lines[1:]:
            if line.level == 1 and line.tag == tag:
                return line.value
        return None

    def blocks(self, tag: str) -> tuple[tuple[GedcomLine, ...], ...]:
        """Maximal level-1 sub-blocks starting with this tag, in original order.

        A block is the tag's own line plus every following deeper line until the next level-1 line;
        repeated tags yield one block each (multiple BIRT blocks stay competing data, not a merge).
        """
        rest = self.lines[1:]
        result: list[tuple[GedcomLine, ...]] = []
        i = 0
        while i < len(rest):
            line = rest[i]
            if line.level == 1 and line.tag == tag:
                j = i + 1
                while j < len(rest) and rest[j].level > 1:
                    j += 1
                result.append(tuple(rest[i:j]))
                i = j
            else:
                i += 1
        return tuple(result)

    @property
    def uid(self) -> str | None:
        """Value of the level-1 ``_UID`` line -- MyHeritage's stable external identity."""
        return self.first_value("_UID")

    @property
    def rin(self) -> str | None:
        """Value of the level-1 ``RIN`` line -- the producer's internal record number."""
        return self.first_value("RIN")

    @property
    def upd(self) -> str | None:
        """Value of the level-1 ``_UPD`` line -- last-modified timestamp, for conflict detection."""
        return self.first_value("_UPD")


@dataclass(frozen=True, slots=True)
class ParsedGedcom:
    """The complete parse of one file: records in original order plus parser-level findings.

    ``orphan_lines`` holds well-formed lines that appear before the first level-0 record; they have
    no enclosing record but are preserved so nothing is ever lost (round-trip contract). The
    envelope fields carry through from the tokenizer for the serializer's byte-stable re-emission.
    """

    records: tuple[ParsedRecord, ...] = ()
    orphan_lines: tuple[GedcomLine, ...] = ()
    findings: tuple[Finding, ...] = ()
    bom_present: bool = False
    line_endings: str = ""
    blank_line_count: int = 0
    blank_lines: tuple[int, ...] = ()
    final_newline: bool = False

    @property
    def head(self) -> ParsedRecord | None:
        """The first level-0 ``HEAD`` record, or ``None`` when the file has none."""
        for record in self.records:
            if record.tag == "HEAD":
                return record
        return None

    @property
    def all_lines(self) -> tuple[GedcomLine, ...]:
        """Every line of the file in original order -- orphans first, then each record's lines."""
        parts = [self.orphan_lines] + [record.lines for record in self.records]
        return tuple(line for part in parts for line in part)

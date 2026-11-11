"""Writing the domain model as GEDCOM 5.5.1 (Task 1.16; SPEC §14 acceptance 6).

`serialize.document` re-emits a *parse*: it is the byte-stable path that returns an imported file
exactly as it arrived. This module is the opposite direction — a document that never was a file,
built from rows. That is why the loss report lives beside it: a model row has no source text to
carry, so every field GEDCOM has no tag for has to be named rather than dropped in silence.

Two decisions are deliberate and worth stating before the code:

* **5.5.1, not 7.0.** The round-trip target is the file MyHeritage accepts and the file this tool
  already reads (docs/myheritage-export-profile.md). A 7.0 header over a 5.5.1 line list is neither,
  and mapping doc §11 keeps the real 7.0 writer as a named deferral.
* **No clock.** `SPEC §12`'s "deterministic export" means two exports of the same database are the
  same bytes. Nothing here reads a timestamp, and record pointers are assigned by sorted id, so the
  file a researcher emails today is the file they could regenerate next month.

The writer is pure: it takes frozen records and returns bytes. Reading the database is
`app/export_view.py`'s job, and the separation is what lets the round-trip test run without a file.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from genealogy_pro.gedcom.escape import ESCAPE_SEQUENCES, escape_value
from genealogy_pro.gedcom.parse.model import ParsedGedcom, ParsedRecord
from genealogy_pro.gedcom.serialize.document import serialize
from genealogy_pro.gedcom.tokenizer import GedcomLine

#: The producer name a re-import reads as its provider (mapping doc §1): HEAD > SOUR is the maker of
#: the file, never a citation.
PRODUCER: Final[str] = "Genealogy Pro"
VERSION: Final[str] = "5.5.1"
STYLE: Final[str] = "LINEAGE-LINKED"
CHARSET: Final[str] = "UTF-8"
#: A constant, because a file's language is not a per-record fact in this model and a clock or a
#: per-source guess would both make the same database export two different files.
LANGUAGE: Final[str] = "English"

#: GEDCOM 5.5.1 §1.6: no line may exceed 255 characters. Values longer than that are continued.
MAX_LINE: Final[int] = 255


@dataclass(frozen=True, slots=True)
class Citation:
    """One `SOUR` block: the source record it points at, the QUAY, and the text being quoted.

    `quality` is `None` when the researcher asserted nothing. Writing `QUAY 1` would assert "data
    unstated", which scoring reads as a judgement of 1 — and SPEC §12 requires NULL to stay
    distinguishable from 1, so an unasserted quality writes no QUAY line at all.
    """

    source_record: str
    quality: int | None = None
    text: str = ""


@dataclass(frozen=True, slots=True)
class EventBlock:
    """An event as written: date and place verbatim, plus the extracts that vouch for it."""

    tag: str
    date: str | None = None
    place: str | None = None
    value: str | None = None
    citations: tuple[Citation, ...] = ()


@dataclass(frozen=True, slots=True)
class PersonRecord:
    """One `INDI` record.

    `note` is the only free-text line this writer adds on its own, and it exists for one reason:
    a redacted person (AD-13) has to say so in the file, not in the terminal. A record that lost its
    dates and places without a note is a record that lost them by accident, and whoever receives the
    file cannot tell which it was.
    """

    record: str
    uid: str
    name: str
    given_name: str | None = None
    surname: str | None = None
    sex: str | None = None
    events: tuple[EventBlock, ...] = ()
    married_names: tuple[str, ...] = ()
    note: str | None = None


@dataclass(frozen=True, slots=True)
class FamilyRecord:
    """One `FAM` record: the couple, the children this family states, and its marriage events.

    No `_UID`: a family is not a row in this model, so there is no id to anchor it to. The importer
    keys a family by the people in it (mapping doc §3), and inventing a key here would register an
    external_ref pointing at something that does not exist.
    """

    record: str
    husband: str | None
    wife: str | None
    children: tuple[str, ...] = ()
    marriages: tuple[EventBlock, ...] = ()
    citations: tuple[Citation, ...] = ()
    #: A family whose members are living loses its marriage dates too (AD-13), and the family says
    #: so in the file, for the same reason a redacted person does.
    note: str | None = None


@dataclass(frozen=True, slots=True)
class SourceRecord:
    """One `SOUR` record, shaped the way the importer reads one (mapping doc §3)."""

    record: str
    uid: str
    title: str
    published: str | None = None


@dataclass(frozen=True, slots=True)
class MediaRecord:
    """One top-level `OBJE` record. GEDCOM cannot say whose photograph it is (mapping doc §11)."""

    record: str
    uid: str
    location: str
    mime_type: str


@dataclass(frozen=True, slots=True)
class ExportDocument:
    """Everything one export writes, in the order it is written."""

    persons: tuple[PersonRecord, ...] = ()
    families: tuple[FamilyRecord, ...] = ()
    sources: tuple[SourceRecord, ...] = ()
    media: tuple[MediaRecord, ...] = ()
    language: str = LANGUAGE
    producer: str = PRODUCER
    #: The file SPEC §12 asks for: the export names the database it came from, and the rule that
    #: was applied to it. Both are facts about the file, not a clock, so the bytes stay identical
    #: for the same database and the same options.
    database: str = ""
    rule_note: str = ""

    def record_count(self) -> int:
        """Level-0 records in the file, trailer included: what a re-import will census."""
        return 1 + len(self.persons) + len(self.families) + len(self.sources) + len(self.media) + 1


class _LineWriter:
    """Emit lines with their line numbers, wrapping long values with `CONC` continuations."""

    def __init__(self) -> None:
        self._number = 0

    def line(
        self, level: int, tag: str, value: str | None = None, pointer: str | None = None
    ) -> GedcomLine:
        """One line. `value` is escaped; `pointer` is a record id and is written raw."""
        self._number += 1
        tail = f" {escape_value(value)}" if value is not None else ""
        return GedcomLine(
            level=level, tag=tag, pointer=pointer, value_tail=tail, line_no=self._number
        )

    def link(self, level: int, tag: str, record: str) -> GedcomLine:
        """A reference to another record in this file: `2 SOUR @S1@`.

        The `@` here is syntax, not content. Escaping it (5.5.1's `&#`) would make the reader see a
        free-text citation instead of a pointer, and every cited document in the export would be
        re-created as a new source on import.
        """
        self._number += 1
        return GedcomLine(level=level, tag=tag, value_tail=f" @{record}@", line_no=self._number)

    def wrapped(self, level: int, tag: str, value: str) -> tuple[GedcomLine, ...]:
        """A value too long for one line, continued at `level + 1` with `CONC`.

        `CONC` joins without a space (5.5.1 §1.6), so splitting here loses nothing as long as the
        reader folds the continuations back — which `mapping._folded_value` does. The split is made
        on the *escaped* text, and never in the middle of an escape sequence: cutting `_R_` in
        half would leave `_R` at the end of one line and `_` at the start of the next, and the
        folded value would carry the literal underscore pair instead of the newline the database
        stored.
        """
        if not value:
            # A record with nothing to say on this tag: `1 NAME` with no trailing space, which is
            # what 5.5.1 expects for a value-less line.
            return (self.line(level, tag),)
        chunks = _split_escaped(
            escape_value(value),
            MAX_LINE - len(f"{level} {tag} "),
            MAX_LINE - len(f"{level + 1} CONC "),
        )
        lines = [
            GedcomLine(
                level=level, tag=tag, value_tail=f" {chunks[0]}", line_no=self._next_number()
            )
        ]
        for chunk in chunks[1:]:
            lines.append(
                GedcomLine(
                    level=level + 1,
                    tag="CONC",
                    value_tail=f" {chunk}",
                    line_no=self._next_number(),
                )
            )
        return tuple(lines)

    def _next_number(self) -> int:
        self._number += 1
        return self._number


def _atoms(escaped: str) -> tuple[str, ...]:
    """The escaped text as pieces that a line break may fall between but not through.

    Each escape sequence is one atom; every other character is its own. Without this, a cut at
    255 characters could land between `_` and `R_`, and the reader would fold a newline back as the
    literal `_R` plus `_`.
    """
    sequences = sorted(ESCAPE_SEQUENCES, key=len, reverse=True)
    atoms: list[str] = []
    index = 0
    while index < len(escaped):
        for sequence in sequences:
            if escaped.startswith(sequence, index):
                atoms.append(sequence)
                index += len(sequence)
                break
        else:
            atoms.append(escaped[index])
            index += 1
    return tuple(atoms)


def _split_escaped(escaped: str, first: int, following: int) -> tuple[str, ...]:
    """Cut an escaped value at line boundaries: the head fits `first`, the tail `following`."""
    # `wrapped` never calls this with an empty value, so `current` always holds at least one atom
    # when the loop ends.
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    budget = first
    for atom in _atoms(escaped):
        if current and size + len(atom) > budget:
            chunks.append("".join(current))
            current, size, budget = [], 0, following
        current.append(atom)
        size += len(atom)
    chunks.append("".join(current))
    return tuple(chunks)


def _record(tag: str, lines: tuple[GedcomLine, ...], pointer: str | None = None) -> ParsedRecord:
    return ParsedRecord(tag=tag, lines=lines, pointer=pointer)


def _citation_lines(writer: _LineWriter, level: int, citation: Citation) -> tuple[GedcomLine, ...]:
    lines = [writer.link(level, "SOUR", citation.source_record)]
    if citation.quality is not None:
        lines.append(writer.line(level + 1, "QUAY", str(citation.quality)))
    if citation.text:
        lines.extend(writer.wrapped(level + 1, "TEXT", citation.text))
    return tuple(lines)


def _event_lines(writer: _LineWriter, event: EventBlock, level: int = 1) -> tuple[GedcomLine, ...]:
    if event.value is not None:
        lines = list(writer.wrapped(level, event.tag, event.value))
    else:
        lines = [writer.line(level, event.tag)]
    if event.date is not None:
        lines.append(writer.line(level + 1, "DATE", event.date))
    if event.place is not None:
        lines.extend(writer.wrapped(level + 1, "PLAC", event.place))
    for citation in event.citations:
        lines.extend(_citation_lines(writer, level + 1, citation))
    return tuple(lines)


def _person_lines(writer: _LineWriter, person: PersonRecord) -> tuple[GedcomLine, ...]:
    lines = [
        writer.line(0, "INDI", pointer=f"@{person.record}@"),
        writer.line(1, "_UID", person.uid),
        *writer.wrapped(1, "NAME", person.name),
    ]
    if person.given_name:
        lines.extend(writer.wrapped(2, "GIVN", person.given_name))
    if person.surname:
        lines.extend(writer.wrapped(2, "SURN", person.surname))
    if person.sex:
        lines.append(writer.line(1, "SEX", person.sex))
    if person.note:
        lines.extend(writer.wrapped(1, "NOTE", person.note))
    for event in person.events:
        lines.extend(_event_lines(writer, event))
    for married in person.married_names:
        lines.extend(writer.wrapped(1, "_MARNM", married))
    return tuple(lines)


def _family_lines(writer: _LineWriter, family: FamilyRecord) -> tuple[GedcomLine, ...]:
    lines = [writer.line(0, "FAM", pointer=f"@{family.record}@")]
    if family.husband is not None:
        lines.append(writer.link(1, "HUSB", family.husband))
    if family.wife is not None:
        lines.append(writer.link(1, "WIFE", family.wife))
    for child in family.children:
        lines.append(writer.link(1, "CHIL", child))
    for marriage in family.marriages:
        lines.extend(_event_lines(writer, marriage))
    if family.note:
        lines.extend(writer.wrapped(1, "NOTE", family.note))
    for citation in family.citations:
        lines.extend(_citation_lines(writer, 1, citation))
    return tuple(lines)


def _source_lines(writer: _LineWriter, source: SourceRecord) -> tuple[GedcomLine, ...]:
    """`DATA > TEXT` is the title this importer reads (mapping doc §3); `PUBL` is the record's date.

    There is no `AUTH` line: a source in this model has a citation string, and an author name
    cannot be recovered from it without parsing prose, which is the kind of inference SPEC §12
    forbids in an export. The citation is reported as a loss instead.
    """
    lines = [
        writer.line(0, "SOUR", pointer=f"@{source.record}@"),
        writer.line(1, "_UID", source.uid),
        writer.line(1, "DATA"),
    ]
    lines.extend(writer.wrapped(2, "TEXT", source.title))
    if source.published:
        lines.extend(writer.wrapped(1, "PUBL", source.published))
    return tuple(lines)


def _media_lines(writer: _LineWriter, media: MediaRecord) -> tuple[GedcomLine, ...]:
    lines = [
        writer.line(0, "OBJE", pointer=f"@{media.record}@"),
        writer.line(1, "_UID", media.uid),
        *writer.wrapped(1, "FILE", media.location),
    ]
    lines.append(writer.line(2, "FORM", media.mime_type))
    return tuple(lines)


def render_document(document: ExportDocument) -> bytes:
    """Write the corpus as GEDCOM 5.5.1 bytes: UTF-8, CRLF, no BOM, terminated line.

    The envelope is stated rather than inherited, because there is no source file to inherit one
    from. `serialize` is reused so both directions of the pipeline share one rule about how a line
    is rendered.
    """
    writer = _LineWriter()
    head: list[GedcomLine] = [
        writer.line(0, "HEAD"),
        writer.line(1, "GEDC"),
        writer.line(2, "VERS", VERSION),
        writer.line(2, "FORM", STYLE),
        writer.line(1, "CHAR", CHARSET),
        writer.line(1, "LANG", document.language),
        writer.line(1, "SOUR", document.producer),
        writer.line(2, "NAME", document.database or f"{document.producer} GEDCOM export"),
    ]
    if document.rule_note:
        head.append(writer.line(1, "NOTE", document.rule_note))
    head_tuple = tuple(head)
    entries: list[tuple[str, tuple[GedcomLine, ...], str | None]] = [("HEAD", head_tuple, None)]
    for person in document.persons:
        entries.append(("INDI", _person_lines(writer, person), f"@{person.record}@"))
    for family in document.families:
        entries.append(("FAM", _family_lines(writer, family), f"@{family.record}@"))
    for source in document.sources:
        entries.append(("SOUR", _source_lines(writer, source), f"@{source.record}@"))
    for media in document.media:
        entries.append(("OBJE", _media_lines(writer, media), f"@{media.record}@"))
    entries.append(("TRLR", (writer.line(0, "TRLR"),), None))

    parsed = ParsedGedcom(
        records=tuple(_record(tag, lines, pointer) for tag, lines, pointer in entries),
        bom_present=False,
        line_endings="crlf",
        blank_lines=(),
        final_newline=True,
    )
    return serialize(parsed, bom=False, newline="\r\n")

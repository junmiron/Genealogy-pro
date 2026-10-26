"""Coverage-gap report over a parsed file (mapping doc, section 9).

Computed from the parse alone -- no database involved -- so `gpro gedcom inspect` can preview
exactly what an import would produce. Deterministic by design (SPEC §12): gap kinds are fixed,
the ranking is fixed, and the advice strings are canned next steps keyed on what exists, never
generated text. This is the coverage-first framing of M1 acceptance 1a: unsourced people must land
as a ranked research-gap report, not an empty-looking app.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from genealogy_pro.gedcom.parse.model import ParsedGedcom, ParsedRecord

_POINTER_REF_RE: Final[re.Pattern[str]] = re.compile(r"@[^@\s]+@")

#: Gap kinds in fixed order (mapping doc §9); the order is part of the report's contract.
GAP_KINDS: Final[tuple[str, ...]] = ("no_source", "no_birth_date", "no_death_record", "no_place")


@dataclass(frozen=True, slots=True)
class PersonGap:
    """One person's research gaps plus one canned next step per gap."""

    record_id: str | None
    line_no: int
    name: str | None
    gaps: tuple[str, ...]
    advice: tuple[str, ...]


def coverage_gaps(parsed: ParsedGedcom) -> tuple[PersonGap, ...]:
    """Rank every INDI record that has at least one gap.

    Ranking (mapping doc §9): unsourced first, then most gaps, then person id -- deterministic so
    two runs over the same file produce the same report.
    """
    people: list[tuple[ParsedRecord, tuple[str, ...]]] = []
    for record in parsed.records:
        if record.tag != "INDI":
            continue
        gaps = _gaps_for(record)
        if gaps:
            people.append((record, gaps))

    ranked = sorted(people, key=_sort_key)
    return tuple(_person_gap(record, gaps) for record, gaps in ranked)


def render_gap_preview(gaps: tuple[PersonGap, ...]) -> str:
    """The ranked gap list as printed by `gpro gedcom inspect`."""
    if not gaps:
        return "coverage gaps: none -- every individual has a source, dates and places"
    lines = [f"coverage gaps ({len(gaps)} individual(s) with at least one):"]
    for person in gaps:
        label = person.name or "(unnamed)"
        where = (
            f" {person.record_id}" if person.record_id is not None else f" line {person.line_no}"
        )
        lines.append(f"  {label}{where}: {', '.join(person.gaps)}")
        for step in person.advice:
            lines.append(f"      next: {step}")
    return "\n".join(lines)


def _sort_key(item: tuple[ParsedRecord, tuple[str, ...]]) -> tuple[int, int, str]:
    record, gaps = item
    unsourced = 0 if "no_source" in gaps else 1
    return (unsourced, -len(gaps), record.id or "")


def _gaps_for(record: ParsedRecord) -> tuple[str, ...]:
    """The gap kinds this individual has, in GAP_KINDS order."""
    gaps: list[str] = []
    if not _has_source_reference(record):
        gaps.append("no_source")
    birth_blocks = record.blocks("BIRT")
    has_birth_date = any(
        line.level == 2 and line.tag == "DATE" for block in birth_blocks for line in block[1:]
    )
    if not has_birth_date:
        gaps.append("no_birth_date")
    if not record.blocks("DEAT"):
        gaps.append("no_death_record")
    if not _all_places(record):
        gaps.append("no_place")
    return tuple(gaps)


def _has_source_reference(record: ParsedRecord) -> bool:
    """A level-1 SOUR pointer reference anywhere under the individual."""
    for line in record.lines[1:]:
        if line.level != 1 or line.tag != "SOUR":
            continue
        value = line.value
        if value is not None and _POINTER_REF_RE.fullmatch(value) is not None:
            return True
    return False


def _event_places(record: ParsedRecord, event_tag: str) -> tuple[str, ...]:
    """PLAC values stated inside blocks of this event tag (BIRT/DEAT/RESI)."""
    places = [
        line.value
        for block in record.blocks(event_tag)
        for line in block[1:]
        if line.level == 2 and line.tag == "PLAC" and line.value is not None
    ]
    return tuple(places)


def _all_places(record: ParsedRecord) -> tuple[str, ...]:
    """Every place text anywhere on the individual's event blocks."""
    places = list(_event_places(record, "BIRT"))
    places.extend(_event_places(record, "DEAT"))
    places.extend(_event_places(record, "RESI"))
    return tuple(places)


def _person_gap(record: ParsedRecord, gaps: tuple[str, ...]) -> PersonGap:
    places = list(_all_places(record))
    advice = tuple(_advice_for(gap, places[0] if places else None) for gap in gaps)
    return PersonGap(
        record_id=record.id,
        line_no=record.lines[0].line_no,
        name=record.first_value("NAME"),
        gaps=gaps,
        advice=advice,
    )


def _advice_for(gap: str, place: str | None) -> str:
    """One canned next step per gap (mapping doc §9): a starting point, not research."""
    if gap == "no_source":
        return "find one primary source (civil or parish record) naming this person"
    if gap == "no_birth_date":
        if place is not None:
            return f"look for the baptism/civil birth record at {place}"
        return "establish the parish or municipality of origin, then look for the birth entry"
    if gap == "no_death_record":
        if place is not None:
            return f"look for the death/burial record at {place}"
        return "search civil and parish registers for the death entry once the locality is known"
    # no_place
    return "establish where this person lived (a residence or any event with a place)"

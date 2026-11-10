"""The research-gap vocabulary, shared by every surface that reports it (SPEC §14 acceptance 1a).

Pure: no database, no clock. The gap *kinds*, the *ranking* and the *canned next step* for each gap
live here and nowhere else, so the parse-time preview (`gpro gedcom inspect`) and the live report
(`gpro coverage`, the dashboard headline, `GET /api/coverage`) cannot drift apart. SPEC §11 asks for
one vocabulary; a second implementation is how a project ends up with two different answers to
"who is unsourced".

Ranking (mapping doc §9): unsourced first, then most gaps, then person id. Nothing here guesses at
research: the next step for a gap is a fixed sentence keyed on what the record already says.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

#: Gap kinds in fixed order; the order is part of the report's contract.
GAP_KINDS: Final[tuple[str, ...]] = ("no_source", "no_birth_date", "no_death_record", "no_place")

#: Kinds a person can carry, and the human words for them. A gap name on a screen must read as a
#: missing document, not as a database state.
GAP_WORDS: Final[dict[str, str]] = {
    "no_source": "no source",
    "no_birth_date": "no birth date",
    "no_death_record": "no death record",
    "no_place": "no place",
}


@dataclass(frozen=True, slots=True)
class PersonFacts:
    """What is known about one person, reduced to the four things the gap report asks.

    Two source questions, not one, because SPEC §5 draws the line between them: a person may cite
    a source (`has_any_source`) and still have nothing the gate can treat as proof, because the
    source is a user-generated tree (`has_authority_source` is the one that counts for the gap).
    Reporting only the first would tell a researcher a tree is evidence; reporting only the second
    would hide the pointers they can chase.
    """

    person_id: str
    label: str
    has_any_source: bool
    has_authority_source: bool
    has_birth_date: bool
    has_death_record: bool
    has_place: bool
    place: str | None = None


@dataclass(frozen=True, slots=True)
class PersonGap:
    """One person's gaps plus one canned next step per gap."""

    person_id: str
    label: str
    gaps: tuple[str, ...]
    advice: tuple[str, ...]

    @property
    def words(self) -> tuple[str, ...]:
        return tuple(GAP_WORDS[gap] for gap in self.gaps)


@dataclass(frozen=True, slots=True)
class CoverageReport:
    """The headline number and the ranked list behind it."""

    total_people: int
    people_with_any_source: int
    people_with_authority_source: int
    gaps: tuple[PersonGap, ...]

    @property
    def unsourced_people(self) -> int:
        return self.total_people - self.people_with_authority_source

    @property
    def headline(self) -> str:
        """Source coverage, never person count (SPEC §14 acceptance 1a).

        No percentage: SPEC §4 bars confidence as a percentage, and a coverage ratio rendered as one
        reads exactly like one. "4 of 35" is a count a researcher can verify; "11%" is a number this
        tool has no business calling a probability.
        """
        if self.total_people == 0:
            return "source coverage: nothing imported yet — there is no one to cover"
        return (
            f"source coverage: {self.people_with_authority_source} of {self.total_people} people "
            "have a conclusion backed by a source this tool can treat as proof; "
            f"{self.unsourced_people} do not"
        )

    @property
    def pointer_line(self) -> str | None:
        """How many of the unsourced at least have a pointer to follow.

        A user-generated tree is not proof (SPEC §5), but it is a lead: the 31 people with no
        authority source are not all equally far from an answer, and saying so is the difference
        between a report a researcher can act on and a wall of the same word.
        """
        pointers = self.people_with_any_source - self.people_with_authority_source
        if pointers <= 0:
            return None
        subject = "person cites" if pointers == 1 else "people cite"
        return (
            f"{pointers} {subject} a source that cannot stand alone as proof — a tree or an "
            "oral tradition; the pointer is still worth following"
        )


def gap_kinds(facts: PersonFacts) -> tuple[str, ...]:
    """Which gap kinds this person has, always in GAP_KINDS order."""
    gaps: list[str] = []
    if not facts.has_authority_source:
        gaps.append("no_source")
    if not facts.has_birth_date:
        gaps.append("no_birth_date")
    if not facts.has_death_record:
        gaps.append("no_death_record")
    if not facts.has_place:
        gaps.append("no_place")
    return tuple(gaps)


def next_step(gap: str, place: str | None) -> str:
    """One canned next step per gap (mapping doc §9): a starting point, not research.

    The advice is keyed on what the record already says. A gap with no locality anywhere cannot be
    pointed at a parish, so the step says so rather than inventing one.
    """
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
    if gap == "no_place":
        return "establish where this person lived (a residence or any event with a place)"
    raise ValueError(f"unknown gap kind {gap!r}: the vocabulary is GAP_KINDS and nothing else")


def rank_people(facts: Sequence[PersonFacts]) -> tuple[PersonGap, ...]:
    """Rank every person with at least one gap; people with none are simply not listed."""
    scored = [(fact, gap_kinds(fact)) for fact in facts]
    ranked = sorted(
        (pair for pair in scored if pair[1]),
        key=lambda pair: (0 if "no_source" in pair[1] else 1, -len(pair[1]), pair[0].person_id),
    )
    return tuple(
        PersonGap(
            person_id=fact.person_id,
            label=fact.label,
            gaps=gaps,
            advice=tuple(next_step(gap, fact.place) for gap in gaps),
        )
        for fact, gaps in ranked
    )


def coverage_report(facts: Sequence[PersonFacts]) -> CoverageReport:
    """The report the dashboard shows: coverage first, then the ranked gaps."""
    return CoverageReport(
        total_people=len(facts),
        people_with_any_source=sum(1 for fact in facts if fact.has_any_source),
        people_with_authority_source=sum(1 for fact in facts if fact.has_authority_source),
        gaps=rank_people(facts),
    )


def render_report(report: CoverageReport, *, limit: int | None = None) -> str:
    """The report as printed: headline, then the ranked list under it."""
    lines = [report.headline]
    pointer_line = report.pointer_line
    if pointer_line is not None:
        lines.append(pointer_line)
    if not report.gaps:
        lines.append("coverage gaps: none — every person has a source, dates and a place")
        return "\n".join(lines)
    shown = report.gaps if limit is None else report.gaps[:limit]
    lines.append(f"research gaps ({len(report.gaps)} person(s) with at least one)")
    for person in shown:
        lines.append(f"  {person.label} {person.person_id}: {', '.join(person.words)}")
        for step in person.advice:
            lines.append(f"      next: {step}")
    if limit is not None and len(report.gaps) > len(shown):
        lines.append(
            f"  … {len(report.gaps) - len(shown)} more — run without --limit for all of them"
        )
    return "\n".join(lines)

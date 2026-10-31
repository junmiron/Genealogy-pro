"""The chronology on a person page (Task 1.13; SPEC §4, §13).

Pure like the tree: it arranges rows somebody already read. No database, no clock.

**Why the timeline is built from conclusions and not from `event` rows.** The schema has an
`event`/`event_participant` pair (SPEC §4), and nothing writes it yet: no repository in
`storage/repositories.py` inserts an event, and place authority (which an event needs to be more
than a label) is M3's job. A timeline that read that table would always be empty and would look
like the person did nothing. Every dated statement a researcher has is a conclusion carrying an
`event_date`, so that is what the chronology reads -- and each entry travels with its band and its
witness count, so a line of dates never looks more certain than the evidence behind it.

Three rules the page has to keep straight:

**A rejected conclusion is not on the timeline.** SPEC §4: a conclusion somebody rejected asserts
nothing, so it cannot be an event. It is still reported -- in `rejected` -- because a page that
hides a decision is worse than one that shows a decision nobody agrees with.

**A conclusion with no date is not dropped.** It cannot sit on a chronology it has no place on, so
it comes back in `undated`. Only the date is missing, not the claim.

**Uncertainty survives the sort.** Dates are parsed by the date grammar (never reduced to a year),
and `timeline_sort_key` puts undatable expressions last rather than pretending they belong at the
beginning. Two entries that agree on a date keep the order of their claim ids, so the same database
always renders the same page.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from genealogy_pro.domain.dates import GenealogicalDate, anchor_of, timeline_sort_key
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, ConfidenceBand
from genealogy_pro.normalization.dates import DEFAULT_MONTH_VOCABULARY, MonthVocabulary, parse_date


@dataclass(frozen=True, slots=True)
class TimelineSource:
    """One conclusion as read from the database, before any ordering.

    `raw_date` is the string exactly as the record wrote it. It is kept because the page must show
    what the source said -- "ABT 1884" -- and not the year the parser happened to anchor it to.
    """

    claim_id: str
    claim_type: ClaimType
    status: ClaimStatus
    raw_date: str | None
    value: str | None
    score: int | None
    band: ConfidenceBand | None
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TimelineEntry:
    """One line of the chronology, with the strength behind it attached."""

    claim_id: str
    event: str
    as_written: str
    parsed: GenealogicalDate  # what the date grammar read, never a bare year
    anchor_year: int | None
    value: str | None
    status: ClaimStatus
    band: ConfidenceBand | None
    score: int | None
    evidence_count: int

    @property
    def undatable(self) -> bool:
        """True when the parse produced no anchor: an unreadable or open-ended date."""
        return anchor_of(self.parsed) is None


@dataclass(frozen=True, slots=True)
class PersonTimeline:
    """Everything a person page says about when things happened."""

    person_id: str
    entries: tuple[TimelineEntry, ...]
    undated: tuple[TimelineEntry, ...]
    rejected: tuple[TimelineEntry, ...]
    witness_count: int

    @property
    def proven_entries(self) -> tuple[TimelineEntry, ...]:
        """The lines that met SPEC §5's gate, which is what a report leads with."""
        return tuple(entry for entry in self.entries if entry.status is ClaimStatus.PROVEN)


def build_timeline(
    person_id: str,
    sources: Iterable[TimelineSource],
    *,
    vocabulary: MonthVocabulary = DEFAULT_MONTH_VOCABULARY,
) -> PersonTimeline:
    """Order one person's conclusions chronologically, reporting what cannot be ordered.

    Args:
        person_id: the person the page is about; only echoed back, never looked up.
        sources: every live and rejected conclusion about that person, in any order.
        vocabulary: the month words the parse should accept. A region pack supplies its own so
            "xaneiro" and "enero" mean the same month; the default is the shipped vocabulary.

    Returns:
        A :class:`PersonTimeline`. Nothing is discarded: dated conclusions go on the line, dated
        but unreadable ones land last on it, undated ones in `undated`, and rejected ones in
        `rejected`.
    """
    entries: list[TimelineEntry] = []
    undated: list[TimelineEntry] = []
    rejected: list[TimelineEntry] = []
    witnesses: set[str] = set()

    for source in sources:
        entry = _entry(source, vocabulary=vocabulary)
        if source.status is ClaimStatus.REJECTED:
            rejected.append(entry)
            continue
        if source.raw_date is None:
            undated.append(entry)
        else:
            entries.append(entry)
        witnesses.update(source.evidence_ids)

    return PersonTimeline(
        person_id=person_id,
        entries=tuple(
            sorted(entries, key=lambda item: (*timeline_sort_key(item.parsed), item.claim_id))
        ),
        undated=tuple(sorted(undated, key=lambda item: item.claim_id)),
        rejected=tuple(sorted(rejected, key=lambda item: item.claim_id)),
        witness_count=len(witnesses),
    )


def _entry(source: TimelineSource, *, vocabulary: MonthVocabulary) -> TimelineEntry:
    """Turn one row into one entry. The date is parsed, never rewritten."""
    raw = source.raw_date or ""
    parsed = parse_date(raw, vocabulary=vocabulary)
    anchor = anchor_of(parsed)
    return TimelineEntry(
        claim_id=source.claim_id,
        event=source.claim_type.value,
        as_written=raw,
        parsed=parsed,
        anchor_year=None if anchor is None else anchor.year,
        value=source.value,
        status=source.status,
        band=source.band,
        score=source.score,
        evidence_count=len(source.evidence_ids),
    )


__all__ = [
    "PersonTimeline",
    "TimelineEntry",
    "TimelineSource",
    "build_timeline",
]

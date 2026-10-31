"""The chronology on a person page (Task 1.13; SPEC §4, §5).

Three rules decide whether a timeline is a research tool or a decoration:

**Order comes from the parsed date, not the string.** "ABT 1884" and "3 Jan 1884" both sit in 1884,
and the sort uses the date grammar's own anchor so a qualified date is not reduced to a year the
record never claimed.

**A rejected conclusion is off the line.** SPEC §4: a conclusion somebody rejected asserts nothing.
It is still reported beside the timeline, because hiding a decision is worse than showing one the
researcher disagrees with.

**Nothing is dropped for being hard to read.** A conclusion with no usable date cannot be placed on
a chronology, so it comes back in `undated` -- visible, with the unparseable text intact.

The witness count counts distinct extracts, not claim rows: two conclusions citing one document are
one witness (SPEC §5), and a page that said "2 witnesses" for a single register page would be
inflating the evidence the proof gate is judging.
"""

from __future__ import annotations

from dataclasses import dataclass

from genealogy_pro.domain.enums import ClaimStatus, ClaimType, ConfidenceBand
from genealogy_pro.evidence.policy import DEFAULT_POLICY
from genealogy_pro.evidence.timeline import TimelineSource, build_timeline


@dataclass(frozen=True, slots=True)
class Conclusion:
    """A conclusion the chronology is being asked to place."""

    claim_id: str
    event: ClaimType
    date: str | None
    status: ClaimStatus = ClaimStatus.HYPOTHESIS
    score: int | None = None
    evidence: tuple[str, ...] = ()
    value: str | None = None


def source(note: Conclusion) -> TimelineSource:
    """Turn a fixture conclusion into a row.

    The band is derived from the score here, never written down, so a fixture cannot disagree with
    the policy it is being tested against.
    """
    band = None if note.score is None else ConfidenceBand.from_score(note.score)
    return TimelineSource(
        claim_id=note.claim_id,
        claim_type=note.event,
        status=note.status,
        raw_date=note.date,
        value=note.value,
        score=note.score,
        band=band,
        evidence_ids=note.evidence,
    )


def events(timeline) -> list[str]:
    return [entry.event for entry in timeline.entries]


# ------------------------------------------------------------------ ordering


def test_dates_order_the_timeline_and_the_written_text_survives() -> None:
    timeline = build_timeline(
        "PER-1",
        [
            source(Conclusion("CLM-3", ClaimType.DEATH, "12 March 1960", score=96)),
            source(Conclusion("CLM-1", ClaimType.BIRTH, "3 January 1884", score=95)),
            source(Conclusion("CLM-2", ClaimType.MARRIAGE, "ABT 1907", score=88)),
        ],
    )

    assert events(timeline) == ["birth", "marriage", "death"]
    assert [entry.anchor_year for entry in timeline.entries] == [1884, 1907, 1960]
    assert timeline.entries[1].as_written == "ABT 1907"  # the qualifier is not thrown away
    assert timeline.entries[1].band is ConfidenceBand.HIGHLY_LIKELY


def test_a_date_that_cannot_be_anchored_sorts_last_instead_of_first() -> None:
    timeline = build_timeline(
        "PER-1",
        [
            source(Conclusion("CLM-1", ClaimType.RESIDENCE, "circa", score=70)),
            source(Conclusion("CLM-2", ClaimType.BIRTH, "1884", score=95)),
        ],
    )

    assert events(timeline) == ["birth", "residence"]
    assert timeline.entries[-1].undatable is True
    assert timeline.entries[-1].anchor_year is None
    assert timeline.entries[-1].as_written == "circa"


def test_equal_dates_stay_in_a_stable_order() -> None:
    entries = [
        source(Conclusion("CLM-9", ClaimType.BIRTH, "1884")),
        source(Conclusion("CLM-2", ClaimType.BIRTH, "1884")),
        source(Conclusion("CLM-7", ClaimType.BIRTH, "1884")),
    ]  # deliberately unsorted input
    first = build_timeline("PER-1", entries)
    second = build_timeline("PER-1", list(reversed(entries)))

    assert [entry.claim_id for entry in first.entries] == ["CLM-2", "CLM-7", "CLM-9"]
    assert first.entries == second.entries


def test_a_conclusion_with_no_date_is_undated_not_missing() -> None:
    timeline = build_timeline(
        "PER-1",
        [source(Conclusion("CLM-1", ClaimType.OCCUPATION, None, score=75, value="carpintero"))],
    )

    assert timeline.entries == ()
    assert len(timeline.undated) == 1
    assert timeline.undated[0].as_written == ""
    assert timeline.undated[0].value == "carpintero"
    assert timeline.undated[0].band is ConfidenceBand.PROBABLE


# ------------------------------------------------------------------ rejected conclusions


def test_a_rejected_conclusion_is_not_on_the_timeline_but_is_still_reported() -> None:
    timeline = build_timeline(
        "PER-1",
        [
            source(Conclusion("CLM-1", ClaimType.BIRTH, "1884", score=95)),
            source(
                Conclusion("CLM-2", ClaimType.BIRTH, "1890", score=60, status=ClaimStatus.REJECTED)
            ),
        ],
    )

    assert events(timeline) == ["birth"]
    assert [entry.claim_id for entry in timeline.rejected] == ["CLM-2"]
    assert timeline.rejected[0].as_written == "1890"


def test_a_rejected_line_adds_no_witness_to_the_page() -> None:
    timeline = build_timeline(
        "PER-1",
        [
            source(
                Conclusion("CLM-1", ClaimType.BIRTH, "1884", score=95, evidence=("EVD-1", "EVD-2"))
            ),
            source(
                Conclusion(
                    "CLM-2",
                    ClaimType.DEATH,
                    "1960",
                    score=95,
                    status=ClaimStatus.REJECTED,
                    evidence=("EVD-3",),
                )
            ),
        ],
    )

    assert timeline.witness_count == 2


def test_witnesses_are_distinct_across_conclusions() -> None:
    timeline = build_timeline(
        "PER-1",
        [
            source(
                Conclusion("CLM-1", ClaimType.BIRTH, "1884", score=95, evidence=("EVD-1", "EVD-2"))
            ),
            source(Conclusion("CLM-2", ClaimType.RESIDENCE, "1901", score=88, evidence=("EVD-2",))),
        ],
    )

    assert timeline.witness_count == 2
    assert timeline.entries[0].evidence_count == 2


# ------------------------------------------------------------------ the band, read off the page


def test_proven_entries_are_separated_from_the_rest_of_the_line() -> None:
    timeline = build_timeline(
        "PER-1",
        [
            source(
                Conclusion("CLM-1", ClaimType.BIRTH, "1884", score=97, status=ClaimStatus.PROVEN)
            ),
            source(Conclusion("CLM-2", ClaimType.MARRIAGE, "1907", score=97)),
        ],
    )

    assert [entry.claim_id for entry in timeline.proven_entries] == ["CLM-1"]
    assert len(timeline.entries) == 2


def test_an_entry_carries_the_band_its_score_bears_and_no_policy_is_needed() -> None:
    # The chronology reports the band the scoring engine already computed; it does not re-decide it.
    # That is why `build_timeline` takes no policy: a page that re-banded a date would be a second
    # place for the floor to be applied, and SPEC §4 allows only one.
    timeline = build_timeline(
        "PER-1", [source(Conclusion("CLM-1", ClaimType.BIRTH, "1884", score=88))]
    )

    assert DEFAULT_POLICY.tree_band_floor is ConfidenceBand.HIGHLY_LIKELY
    assert timeline.entries[0].band is ConfidenceBand.HIGHLY_LIKELY


def test_an_unreadable_date_is_marked_undatable_and_kept_on_the_line() -> None:
    """A date nobody can anchor still belongs on the chronology, flagged as such (SPEC §4).

    Dropping it would make the page look complete; anchoring it to "1884" anyway would invent a
    year the record never gave.
    """
    timeline = build_timeline(
        "PER-1",
        [source(Conclusion("CLM-1", ClaimType.BIRTH, "sometime before the war", score=61))],
    )

    entry = timeline.entries[0]
    assert entry.undatable is True
    assert entry.anchor_year is None
    assert entry.as_written == "sometime before the war"


def test_anchored_entries_are_not_undatable() -> None:
    timeline = build_timeline("PER-1", [source(Conclusion("CLM-1", ClaimType.BIRTH, "1884"))])

    assert timeline.entries[0].undatable is False

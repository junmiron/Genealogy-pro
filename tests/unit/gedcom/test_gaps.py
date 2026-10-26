"""Coverage-gap preview tests over a parsed file (Task 1.5, slice 4).

The gap report is the coverage-first framing of M1 acceptance 1a: unsourced people must surface as
a ranked research list with canned next steps -- deterministic text, never generated advice.
"""

from __future__ import annotations

from pathlib import Path

from genealogy_pro.gedcom.gaps import coverage_gaps, render_gap_preview
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.tokenizer import tokenize

FIXTURE = (
    Path(__file__).parents[3]
    / "tests"
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)


def _parse_text(text: str):
    return parse(tokenize(text.encode("utf-8")))


def test_fixture_persons_rank_unsourced_first_then_most_gaps() -> None:
    gaps = coverage_gaps(parse(tokenize(FIXTURE.read_bytes())))
    assert [g.record_id for g in gaps] == ["I3", "I2"]  # I1 is fully sourced and dated: absent
    i3, i2 = gaps
    assert i3.gaps == ("no_source", "no_death_record", "no_place")
    assert i2.gaps == ("no_source", "no_death_record")


def test_advice_is_canned_and_keyed_on_what_exists() -> None:
    gaps = coverage_gaps(parse(tokenize(FIXTURE.read_bytes())))
    i3, i2 = gaps
    # I3 has no place anywhere: the death advice must not name a locality it does not have
    assert "search civil and parish registers" in i3.advice[1]
    # I2's birth is placed at A Coruna: the death advice may point there
    assert any("A Coruña, Galicia, Spain" in step for step in i2.advice)


def test_inline_source_text_under_an_indi_does_not_count_as_a_reference() -> None:
    """Only pointer references count as a citation; inline text is preserved but not one."""
    text = "0 @I1@ INDI\n1 NAME A /X/\n1 SOUR Some archive name\n1 DEAT\n2 DATE 1 JAN 1990"
    (gap,) = coverage_gaps(_parse_text(text))
    assert "no_source" in gap.gaps


def test_person_with_everything_is_not_listed() -> None:
    text = (
        "0 @I1@ INDI\n"
        "1 NAME A /X/\n"
        "1 BIRT\n2 DATE 5 JUN 1980\n2 PLAC Ourense, Galicia, Spain\n"
        "1 DEAT\n2 DATE 1 JAN 1990\n"
        "1 SOUR @S1@\n"
        "0 @S1@ SOUR\n1 DATA\n2 TEXT Registry"
    )
    assert coverage_gaps(_parse_text(text)) == ()


def test_missing_birth_date_with_a_known_place_points_at_that_place() -> None:
    text = (
        "0 @I1@ INDI\n"
        "1 NAME A /X/\n"
        "1 BIRT\n2 PLAC Ourense, Galicia, Spain\n"
        "1 DEAT\n2 DATE 1 JAN 1990\n"
        "1 SOUR @S1@\n"
        "0 @S1@ SOUR\n1 DATA\n2 TEXT Registry"
    )
    (gap,) = coverage_gaps(_parse_text(text))
    assert gap.gaps == ("no_birth_date",)
    assert gap.advice == ("look for the baptism/civil birth record at Ourense, Galicia, Spain",)


def test_unnamed_person_without_a_pointer_is_still_identifiable() -> None:
    text = "0 INDI\n1 BIRT\n2 DATE 5 JUN 1980"
    (gap,) = coverage_gaps(_parse_text(text))
    assert gap.record_id is None
    assert gap.name is None
    assert gap.line_no == 1


def test_render_gap_preview_lists_ranked_people_with_next_steps() -> None:
    gaps = coverage_gaps(parse(tokenize(FIXTURE.read_bytes())))
    lines = render_gap_preview(gaps).split("\n")
    assert lines[0] == "coverage gaps (2 individual(s) with at least one):"
    assert lines[1] == "  Ana /García López/ I3: no_source, no_death_record, no_place"
    assert lines[5] == "  María /Pérez Seoane/ I2: no_source, no_death_record"


def test_render_gap_preview_falls_back_to_the_line_number() -> None:
    """A person with no pointer and no name must still be locatable in the report."""
    text = "0 INDI\n1 BIRT\n2 DATE 5 JUN 1980"
    preview = render_gap_preview(coverage_gaps(_parse_text(text)))
    assert "(unnamed) line 1:" in preview


def test_render_gap_preview_with_no_gaps_says_so_plainly() -> None:
    assert render_gap_preview(()) == (
        "coverage gaps: none -- every individual has a source, dates and places"
    )

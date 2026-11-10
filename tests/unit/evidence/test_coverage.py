"""The gap report's vocabulary, ranking and next steps (Task 1.17; SPEC §14 acceptance 1a).

Pure functions over facts, no database: the report's shape is a policy question, and a policy that
can only be exercised against a seeded corpus is a policy nobody can argue with.
"""

from __future__ import annotations

from genealogy_pro.evidence.coverage import (
    GAP_KINDS,
    GAP_WORDS,
    PersonFacts,
    coverage_report,
    gap_kinds,
    next_step,
    rank_people,
    render_report,
)


def _fact(person_id: str, *, label: str = "Test Person", **known: object) -> PersonFacts:
    """One person's facts, spelled as the things the record *has*.

    `place_name` is a string, not a flag: a place is only a place if the record names it, and the
    next-step wording depends on that name.
    """
    place_name = known.get("place_name")
    return PersonFacts(
        person_id=person_id,
        label=label,
        has_any_source=bool(known.get("any_source", False)),
        has_authority_source=bool(known.get("authority", False)),
        has_birth_date=bool(known.get("birth_date", False)),
        has_death_record=bool(known.get("death", False)),
        has_place=bool(known.get("place", False)) or place_name is not None,
        place=place_name if isinstance(place_name, str) else None,
    )


def test_the_vocabulary_is_closed_and_words_are_human() -> None:
    assert GAP_KINDS == ("no_source", "no_birth_date", "no_death_record", "no_place")
    assert set(GAP_WORDS) == set(GAP_KINDS)
    for kind in GAP_KINDS:
        assert GAP_WORDS[kind], f"{kind} has no human wording"


def test_an_unknown_gap_kind_is_an_error_not_a_quiet_nothing() -> None:
    try:
        next_step("no_witness", None)
    except ValueError as exc:
        assert "no_witness" in str(exc)
    else:
        raise AssertionError("next_step accepted a gap that is not in the vocabulary")


def test_a_person_is_only_missing_what_is_actually_missing() -> None:
    facts = _fact("PER-1", authority=True, birth_date=True, death=True, place=True)
    assert gap_kinds(facts) == ()

    partial = _fact("PER-2", authority=True, birth_date=True)
    assert gap_kinds(partial) == ("no_death_record", "no_place")


def test_a_tree_citation_is_a_pointer_and_not_coverage() -> None:
    """SPEC §5: a user-generated tree never stands alone, so it cannot close the source gap.

    Mapping doc §9 makes `no_source` mean "no non-user-generated source", which is exactly what
    the headline counts. The pointer still shows up as its own line so a researcher is not told
    they have nothing when they have a lead.
    """
    tree_only = _fact("PER-1", any_source=True)
    assert "no_source" in gap_kinds(tree_only)

    report = coverage_report([tree_only, _fact("PER-2", any_source=True, authority=True)])
    assert report.people_with_any_source == 2
    assert report.people_with_authority_source == 1
    assert report.unsourced_people == 1
    assert "1 of 2" in report.headline
    assert "%" not in report.headline
    pointer_line = report.pointer_line
    assert pointer_line is not None and "1 person cites" in pointer_line


def test_unsourced_people_come_first_then_themost_gaps_then_person_id() -> None:
    # Ranking is the mapping doc §9 order: unsourced, then gap count, then id.
    sourced = _fact("PER-A", authority=True, birth_date=True, place=True)
    one_gap = _fact("PER-B", any_source=True, birth_date=True, place=True)
    everything = _fact("PER-C")
    two_gaps = _fact("PER-D", authority=True)

    ranked = rank_people([sourced, one_gap, everything, two_gaps])
    # PER-C (unsourced, 4 gaps), then the two unsourced with 3 gaps in id order, then the sourced
    # person, who still has gaps and is therefore still on the list.
    assert [gap.person_id for gap in ranked] == ["PER-C", "PER-B", "PER-D", "PER-A"]
    assert ranked[0].gaps == GAP_KINDS
    assert "no_source" in ranked[1].gaps
    assert "no_source" not in ranked[3].gaps


def test_people_with_no_gaps_are_not_listed_as_gaps() -> None:
    ranked = rank_people([_fact("PER-A", authority=True, birth_date=True, death=True, place=True)])
    assert ranked == ()
    report = coverage_report(
        [_fact("PER-A", authority=True, birth_date=True, death=True, place=True)]
    )
    assert "gaps: none" in render_report(report)


def test_every_gap_names_a_cheapest_next_step_and_a_place_when_there_is_one() -> None:
    with_place = _fact("PER-1", place=True, place_name="Ourense", death=False)
    steps = [next_step(kind, with_place.place) for kind in gap_kinds(with_place)]
    assert any("Ourense" in step for step in steps), "a known locality should shape the next step"
    assert all(step for step in steps), "a gap must never arrive without an action"

    no_place = _fact("PER-2")
    for kind in gap_kinds(no_place):
        step = next_step(kind, None)
        assert any(word in step for word in ("find", "look", "establish", "search")), (
            f"{kind}: {step!r} is not something a researcher can do next"
        )


def test_the_report_prints_headline_before_the_list_and_says_what_is_bounded() -> None:
    report = coverage_report([_fact(f"PER-{index}") for index in range(4)])
    printed = render_report(report, limit=2)
    lines = printed.splitlines()
    assert lines[0].startswith("source coverage:")
    assert "4 person(s) with at least one" in printed
    assert "0 of 4 people have a conclusion" in printed
    assert "next:" in printed
    assert "2 more" in printed
    assert "run without --limit" in printed
    assert len(render_report(report, limit=None).splitlines()) > len(printed.splitlines())

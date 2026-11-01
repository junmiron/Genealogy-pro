"""The sweep as a pure function (Task 1.15; SPEC §4, §5).

Nothing here touches a database: these tests are about which fields get compared, which pairs count
as disagreements, and what the sweep refuses to invent. The database half lives in
`tests/integration/test_conflicts_view.py`.
"""

from __future__ import annotations

import pytest

from genealogy_pro.domain.enums import ComparisonResult, ConflictSeverity
from genealogy_pro.domain.places import JurisdictionAssertion
from genealogy_pro.evidence.conflict_scan import (
    POSITION_FIELD,
    SWEPT_FIELDS,
    LocatedConflict,
    Side,
    Statement,
    find_conflicts,
)
from genealogy_pro.evidence.contradictions import Assertion, AssertionKind, PlaceFacts
from genealogy_pro.normalization.dates import parse_date


def date_statement(person: str, claim: str, field: str, text: str) -> Statement:
    return Statement(
        person_id=person,
        field_name=field,
        claim_id=claim,
        assertion=Assertion(
            holder_id=claim,
            kind=AssertionKind.DATE,
            stated_as=text,
            date=parse_date(text),
        ),
    )


def place_statement(
    person: str, claim: str, field: str, label: str, authority: str | None = None
) -> Statement:
    return Statement(
        person_id=person,
        field_name=field,
        claim_id=claim,
        assertion=Assertion(
            holder_id=claim,
            kind=AssertionKind.PLACE,
            stated_as=label,
            place=PlaceFacts(label=label, authority_id=authority),
        ),
    )


def parent_statement(child: str, claim: str, role: str, parent: str, name: str) -> Statement:
    return Statement(
        person_id=child,
        field_name=role,
        claim_id=claim,
        assertion=Assertion(
            holder_id=claim,
            kind=AssertionKind.PERSON,
            stated_as=name,
            person_id=parent,
        ),
    )


def test_the_swept_fields_are_the_single_valued_ones() -> None:
    assert set(SWEPT_FIELDS) == {
        "birth_date",
        "birth_place",
        "death_date",
        "death_place",
        "mother",
        "father",
    }


def test_marriage_residence_and_occupation_are_not_swept() -> None:
    """One person can marry twice and live in three villages; sweeping those files lies."""
    for field in ("marriage", "residence", "occupation", "name_variant"):
        assert field not in SWEPT_FIELDS


def test_two_dates_for_one_birth_are_a_major_conflict() -> None:
    conflicts = find_conflicts(
        (
            date_statement("PER-1", "CLM-1", "birth_date", "1884-03-12"),
            date_statement("PER-1", "CLM-2", "birth_date", "1885"),
        )
    )

    assert len(conflicts) == 1
    conflict = conflicts[0]
    assert conflict.person_id == "PER-1"
    assert conflict.field_name == "birth_date"
    assert conflict.severity is ConflictSeverity.MAJOR
    assert conflict.comparison is ComparisonResult.CONFLICTING


def test_an_approximate_year_against_an_exact_one_files_nothing() -> None:
    conflicts = find_conflicts(
        (
            date_statement("PER-1", "CLM-1", "birth_date", "ABT 1884"),
            date_statement("PER-1", "CLM-2", "birth_date", "1884-03-12"),
        )
    )

    assert conflicts == ()


def test_identical_statements_of_the_same_field_file_nothing() -> None:
    conflicts = find_conflicts(
        (
            date_statement("PER-1", "CLM-1", "birth_date", "1884-03-12"),
            date_statement("PER-1", "CLM-2", "birth_date", "1884-03-12"),
        )
    )

    assert conflicts == ()


def test_two_different_places_for_one_birth_are_a_major_conflict() -> None:
    conflicts = find_conflicts(
        (
            place_statement("PER-1", "CLM-1", "birth_place", "Santiago de Ourense", "Q123"),
            place_statement("PER-1", "CLM-2", "birth_place", "Ourense (province)", "Q456"),
        )
    )

    assert len(conflicts) == 1
    assert conflicts[0].severity is ConflictSeverity.MAJOR
    assert conflicts[0].field_name == "birth_place"


def test_a_coarser_place_is_a_minor_conflict_not_a_block() -> None:
    fine = PlaceFacts(
        label="Santiago de Ourense",
        authority_id="Q123",
        chain=(
            JurisdictionAssertion(
                parent_label="Ourense (province)", level="province", parent_authority_id="Q456"
            ),
        ),
    )
    coarse = PlaceFacts(label="Ourense (province)", authority_id="Q456")

    conflicts = find_conflicts(
        (
            Statement(
                person_id="PER-1",
                field_name="birth_place",
                claim_id="CLM-1",
                assertion=Assertion(
                    holder_id="CLM-1", kind=AssertionKind.PLACE, stated_as="Santiago", place=fine
                ),
            ),
            Statement(
                person_id="PER-1",
                field_name="birth_place",
                claim_id="CLM-2",
                assertion=Assertion(
                    holder_id="CLM-2", kind=AssertionKind.PLACE, stated_as="Ourense", place=coarse
                ),
            ),
        )
    )

    assert len(conflicts) == 1
    assert conflicts[0].severity is ConflictSeverity.MINOR
    assert conflicts[0].comparison is ComparisonResult.CONSISTENT


def test_two_women_in_one_mother_position_is_a_conflict() -> None:
    conflicts = find_conflicts(
        (
            parent_statement("PER-1", "CLM-1", "mother", "PER-2", "Maria Seoane"),
            parent_statement("PER-1", "CLM-2", "mother", "PER-3", "Rosa Seoane"),
        )
    )

    assert len(conflicts) == 1
    assert conflicts[0].field_name == "mother"
    assert conflicts[0].severity is ConflictSeverity.MAJOR


def test_a_father_claimed_as_the_mother_of_the_same_child_conflicts_on_position() -> None:
    conflicts = find_conflicts(
        (
            parent_statement("PER-1", "CLM-1", "mother", "PER-2", "Maria Seoane"),
            parent_statement("PER-1", "CLM-2", "father", "PER-2", "Maria Seoane"),
        )
    )

    assert len(conflicts) == 1
    conflict = conflicts[0]
    assert conflict.field_name == POSITION_FIELD
    assert conflict.severity is ConflictSeverity.MAJOR
    assert "either the mother or the father" in conflict.explanation
    assert conflict.sides[0].stated_as == "Maria Seoane stated as mother"
    assert conflict.sides[1].stated_as == "Maria Seoane stated as father"


def test_a_child_with_one_father_and_one_mother_has_no_conflict() -> None:
    conflicts = find_conflicts(
        (
            parent_statement("PER-1", "CLM-1", "mother", "PER-2", "Maria Seoane"),
            parent_statement("PER-1", "CLM-2", "father", "PER-3", "Jacinto Outeiro"),
        )
    )

    assert conflicts == ()


def test_different_children_do_not_conflict_with_each_other() -> None:
    conflicts = find_conflicts(
        (
            parent_statement("PER-1", "CLM-1", "mother", "PER-2", "Maria Seoane"),
            parent_statement("PER-9", "CLM-2", "mother", "PER-3", "Rosa Seoane"),
        )
    )

    assert conflicts == ()


def test_three_statements_of_one_field_produce_every_pair() -> None:
    conflicts = find_conflicts(
        (
            date_statement("PER-1", "CLM-1", "birth_date", "1884"),
            date_statement("PER-1", "CLM-2", "birth_date", "1885"),
            date_statement("PER-1", "CLM-3", "birth_date", "1886"),
        )
    )

    assert len(conflicts) == 3
    assert {(c.sides[0].claim_id, c.sides[1].claim_id) for c in conflicts} == {
        ("CLM-1", "CLM-2"),
        ("CLM-1", "CLM-3"),
        ("CLM-2", "CLM-3"),
    }


def test_side_one_is_always_the_lower_claim_id() -> None:
    conflicts = find_conflicts(
        (
            date_statement("PER-1", "CLM-9", "birth_date", "1885"),
            date_statement("PER-1", "CLM-2", "birth_date", "1884"),
        )
    )

    assert len(conflicts) == 1
    assert conflicts[0].sides[0].claim_id == "CLM-2"
    assert conflicts[0].sides[1].claim_id == "CLM-9"


def test_the_order_of_the_input_does_not_change_the_result() -> None:
    forward = (
        date_statement("PER-1", "CLM-1", "birth_date", "1884"),
        date_statement("PER-1", "CLM-2", "birth_date", "1885"),
        parent_statement("PER-1", "CLM-3", "mother", "PER-2", "Maria Seoane"),
        parent_statement("PER-1", "CLM-4", "father", "PER-2", "Maria Seoane"),
    )
    backward = tuple(reversed(forward))

    assert find_conflicts(forward) == find_conflicts(backward)


def test_a_statement_about_a_field_the_sweep_does_not_understand_is_refused() -> None:
    with pytest.raises(ValueError, match="not a swept field"):
        date_statement("PER-1", "CLM-1", "marriage", "1884-03-12")


def test_a_date_field_carrying_a_place_is_refused() -> None:
    with pytest.raises(ValueError, match="the comparison would be the wrong one"):
        Statement(
            person_id="PER-1",
            field_name="birth_date",
            claim_id="CLM-1",
            assertion=Assertion(
                holder_id="CLM-1",
                kind=AssertionKind.PLACE,
                stated_as="Santiago",
                place=PlaceFacts(label="Santiago"),
            ),
        )


def test_an_assertion_attributed_to_somebody_else_is_refused() -> None:
    with pytest.raises(ValueError, match="has to answer for it"):
        Statement(
            person_id="PER-1",
            field_name="birth_date",
            claim_id="CLM-1",
            assertion=Assertion(
                holder_id="CLM-2",
                kind=AssertionKind.DATE,
                stated_as="1884",
                date=parse_date("1884"),
            ),
        )


def test_two_bare_labels_say_nothing_until_somebody_resolves_them() -> None:
    """No gazetteer id on either side: the sweep refuses to guess whether it is one hamlet."""
    conflicts = find_conflicts(
        (
            place_statement("PER-1", "CLM-1", "birth_place", "Aldeia do Rio"),
            place_statement("PER-1", "CLM-2", "birth_place", "Aldea del Rio"),
        )
    )

    assert conflicts == ()


def test_a_conflict_explained_in_no_words_is_refused() -> None:
    with pytest.raises(ValueError, match="why the two sides cannot both stand"):
        LocatedConflict(
            person_id="PER-1",
            field_name="birth_date",
            severity=ConflictSeverity.MAJOR,
            comparison=ComparisonResult.CONFLICTING,
            sides=(Side("CLM-1", "1884"), Side("CLM-2", "1885")),
            explanation="",
        )


def test_no_statements_find_nothing() -> None:
    assert find_conflicts(()) == ()


def test_a_statement_without_a_subject_is_refused() -> None:
    """A sweep that does not know whose field it is reading would compare strangers."""
    with pytest.raises(ValueError, match="whose field"):
        Statement(
            person_id="",
            field_name="birth_date",
            claim_id="CLM-1",
            assertion=Assertion(
                holder_id="CLM-1",
                kind=AssertionKind.DATE,
                stated_as="1884",
                date=parse_date("1884"),
            ),
        )


def test_a_statement_without_a_claim_is_refused() -> None:
    with pytest.raises(ValueError, match="which conclusion"):
        Statement(
            person_id="PER-1",
            field_name="birth_date",
            claim_id="  ",
            assertion=Assertion(
                holder_id="CLM-1",
                kind=AssertionKind.DATE,
                stated_as="1884",
                date=parse_date("1884"),
            ),
        )


def test_a_field_statement_carrying_the_wrong_kind_of_value_is_refused() -> None:
    """A "birth date" statement holding a place would be compared with the wrong arithmetic."""
    with pytest.raises(ValueError, match="wrong one for that field"):
        Statement(
            person_id="PER-1",
            field_name="birth_date",
            claim_id="CLM-1",
            assertion=Assertion(
                holder_id="CLM-1",
                kind=AssertionKind.PLACE,
                stated_as="Santiago",
                place=PlaceFacts(label="Santiago"),
            ),
        )


def test_a_conflict_with_three_sides_is_refused() -> None:
    with pytest.raises(ValueError, match="two sides"):
        LocatedConflict(
            person_id="PER-1",
            field_name="birth_date",
            severity=ConflictSeverity.MAJOR,
            comparison=ComparisonResult.CONFLICTING,
            sides=(Side("CLM-1", "1884"), Side("CLM-2", "1885"), Side("CLM-3", "1886")),
            explanation="three different years",
        )


def test_a_conflict_severity_must_be_one_the_vocabulary_knows() -> None:
    """The severity comes from the comparison; a hand-written word is not a severity."""
    with pytest.raises(ValueError, match="not a ConflictSeverity"):
        LocatedConflict(
            person_id="PER-1",
            field_name="birth_date",
            severity="catastrophic",
            comparison=ComparisonResult.CONFLICTING,
            sides=(Side("CLM-1", "1884"), Side("CLM-2", "1885")),
            explanation="two years",
        )


def test_a_conflict_comparison_must_name_the_comparison_that_found_it() -> None:
    with pytest.raises(ValueError, match="not a ComparisonResult"):
        LocatedConflict(
            person_id="PER-1",
            field_name="birth_date",
            severity=ConflictSeverity.MAJOR,
            comparison="definitely opposite",
            sides=(Side("CLM-1", "1884"), Side("CLM-2", "1885")),
            explanation="two years",
        )


def test_side_one_is_always_the_lower_claim_id_so_a_rerun_finds_the_same_conflict() -> None:
    """The sweep is re-runnable because side order never depends on input order."""
    statements = (
        date_statement("PER-1", "CLM-9", "birth_date", "1885"),
        date_statement("PER-1", "CLM-2", "birth_date", "1884-03-12"),
    )
    reversed_statements = (
        date_statement("PER-1", "CLM-2", "birth_date", "1884-03-12"),
        date_statement("PER-1", "CLM-9", "birth_date", "1885"),
    )

    first = find_conflicts(statements)[0]
    second = find_conflicts(reversed_statements)[0]

    assert first.sides == second.sides
    assert first.sides[0].claim_id == "CLM-2"

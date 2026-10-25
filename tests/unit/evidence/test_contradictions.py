"""Task 1.3 -- contradiction detection and derived severity (SPEC §4, §5).

The property every test here defends is that **severity is a consequence of comparison, never a
choice.** SPEC §5 makes the two severities behave differently -- major scores `consistency` at 0.0
and
blocks `PROVEN`, minor scores 0.4 and does not -- so any freedom to pick the word is freedom to
decide
whether a conclusion is proven.

The single most important case is `INDETERMINATE -> no conflict`. Approximate dates are the normal
case
in parish registers, and treating "ABT 1884" as contradicting "12 MAR 1884" would block proof on
half
the tree while teaching the researcher that contradictions are noise to be cleared. Treating it as
agreement would raise a score on missing information. Neither: it is a gap.
"""

from __future__ import annotations

import pytest

from genealogy_pro.domain.entities import (
    Contradiction,
    ContradictionResolution,
    ContradictionSide,
)
from genealogy_pro.domain.enums import ComparisonResult, ConflictSeverity, ResolutionOutcome
from genealogy_pro.domain.places import JurisdictionAssertion
from genealogy_pro.evidence.contradictions import (
    Assertion,
    AssertionKind,
    PlaceFacts,
    classify_severity,
    compare_assertions,
    resolved_in_favour_of,
)
from genealogy_pro.normalization.dates import parse_date

# --- fixtures: two assertions of one field, varied by knob ---------------------------------------


def date_assertion(stated_as: str, holder_id: str = "EVI-left") -> Assertion:
    return Assertion(
        holder_id=holder_id,
        kind=AssertionKind.DATE,
        stated_as=stated_as,
        date=parse_date(stated_as),
    )


def place_assertion(
    label: str,
    *,
    authority_id: str | None = None,
    chain: tuple[JurisdictionAssertion, ...] = (),
    unresolved: bool = False,
    holder_id: str = "EVI-left",
) -> Assertion:
    return Assertion(
        holder_id=holder_id,
        kind=AssertionKind.PLACE,
        stated_as=label,
        place=PlaceFacts(
            label=label, authority_id=authority_id, chain=chain, unresolved=unresolved
        ),
    )


def person_assertion(person_id: str, holder_id: str = "EVI-left") -> Assertion:
    return Assertion(
        holder_id=holder_id, kind=AssertionKind.PERSON, stated_as=person_id, person_id=person_id
    )


# --- classify_severity: the whole policy in one pure function ------------------------------------


def test_conflicting_comparison_is_always_major() -> None:
    """Two values that cannot both be true put the conclusion at risk, however they are written."""
    assert (
        classify_severity(ComparisonResult.CONFLICTING, surface_difference=True)
        is ConflictSeverity.MAJOR
    )


def test_indeterminate_comparison_is_not_a_conflict_at_all() -> None:
    """The load-bearing rule. Unknown is not contradictory, and must never become a logged conflict.

    Asserted as ``None`` rather than "not MAJOR": returning MINOR here would look harmless while
    filling the review queue with every approximate date in the corpus -- and a queue of noise gets
    cleared by ignoring it, including the conflicts that deserved attention.
    """
    assert classify_severity(ComparisonResult.INDETERMINATE) is None
    assert classify_severity(ComparisonResult.INDETERMINATE, surface_difference=True) is None


def test_consistent_values_written_differently_are_minor() -> None:
    assert classify_severity(ComparisonResult.CONSISTENT, surface_difference=True) is (
        ConflictSeverity.MINOR
    )


def test_agreement_records_nothing_even_though_it_differs_from_a_conflict_by_one_word() -> None:
    assert classify_severity(ComparisonResult.CONSISTENT) is None


def test_unknown_verdict_is_refused_rather_than_read_as_harmless() -> None:
    """A verdict this code predates must not default to "no conflict".

    That default would hand consistency points to whatever comparison result gets invented next --
    the fail-open direction, and invisible when it happens.
    """
    with pytest.raises(ValueError, match="not a ComparisonResult"):
        classify_severity("sort_of_conflicting")  # type: ignore[arg-type]


# --- dates ---------------------------------------------------------------------------------------


def test_two_exact_dates_on_the_same_day_agree() -> None:
    left = date_assertion("12 MAR 1884")
    right = date_assertion("12 MAR 1884", holder_id="EVI-right")
    assert compare_assertions("event_date", left, right) is None


def test_month_only_and_day_specific_dates_overlap_rather_than_conflict() -> None:
    """Overlapping date statements are not in conflict.

    "MAR 1884" and "12 MAR 1884" can both be true of one baptism; only exclusion conflicts.
    """
    left = date_assertion("MAR 1884")
    right = date_assertion("12 MAR 1884", holder_id="EVI-right")
    assert compare_assertions("event_date", left, right) is None


def test_dates_whose_extents_exclude_each_other_are_a_major_conflict() -> None:
    left = date_assertion("12 MAR 1884")
    right = date_assertion("3 OCT 1892", holder_id="EVI-right")

    conflict = compare_assertions("event_date", left, right)

    assert conflict is not None
    assert conflict.severity is ConflictSeverity.MAJOR
    assert conflict.comparison is ComparisonResult.CONFLICTING
    # The explanation quotes both holders and both texts: it is stored in
    # `contradiction.explanation` and has to still mean something once this module has been
    # rewritten twice.
    assert "EVI-left" in conflict.explanation and "EVI-right" in conflict.explanation
    assert "12 MAR 1884" in conflict.explanation and "3 OCT 1892" in conflict.explanation


def test_approximate_date_never_conflicts_with_an_exact_one() -> None:
    """`ABT` has no extent, so the pair is undecidable -- and undecidable is not a contradiction.

    This is why detection exists as its own module instead of being `if result is CONFLICTING`
    written inline somewhere: the temptation to treat "not equal" as "conflicting" is exactly
    what this case punishes, and in a Galician corpus most dates are approximate.
    """
    left = date_assertion("ABT 1884")
    right = date_assertion("12 MAR 1884", holder_id="EVI-right")

    assert compare_assertions("event_date", left, right) is None


def test_unreadable_date_is_a_gap_and_not_a_disagreement() -> None:
    """An unparsed string says nothing; it cannot contradict the date beside it."""
    left = date_assertion("the spring of eighty four")
    right = date_assertion("12 MAR 1884", holder_id="EVI-right")

    assert compare_assertions("event_date", left, right) is None


def test_ranges_that_share_a_day_are_not_conflicting() -> None:
    left = date_assertion("BET 1880 AND 1885")
    right = date_assertion("12 MAR 1884", holder_id="EVI-right")

    assert compare_assertions("event_date", left, right) is None


def test_ranges_on_opposite_sides_of_a_boundary_conflict() -> None:
    left = date_assertion("BET 1880 AND 1883")
    right = date_assertion("12 MAR 1884", holder_id="EVI-right")

    conflict = compare_assertions("event_date", left, right)

    assert conflict is not None
    assert conflict.severity is ConflictSeverity.MAJOR


# --- places --------------------------------------------------------------------------------------


def test_unresolved_place_string_is_never_compared() -> None:
    """SPEC §4 keeps unresolved places out of joins; comparing them resolves them by assertion.

    Both directions are pinned because the guard is two lines and either half failing would
    silently invent a disagreement about a village nobody has identified yet.
    """
    unresolved = place_assertion("aldea desconocida", unresolved=True)
    resolved = place_assertion("Ourense", authority_id="Q714305", holder_id="EVI-right")

    assert compare_assertions("birth_place", unresolved, resolved) is None
    assert compare_assertions("birth_place", resolved, unresolved) is None


def test_two_unresolved_strings_are_not_a_conflict_even_when_they_differ() -> None:
    left = place_assertion("san Xoan", unresolved=True)
    right = place_assertion("san juan", unresolved=True, holder_id="EVI-right")

    assert compare_assertions("birth_place", left, right) is None


def test_same_authority_written_two_ways_is_minor_not_major() -> None:
    """ "A Coruña" and "La Coruña" are one place; the difference is clerical and worth showing."""
    left = place_assertion("A Coruña", authority_id="Q19550")
    right = place_assertion("La Coruna", authority_id="Q19550", holder_id="EVI-right")

    conflict = compare_assertions("birth_place", left, right)

    assert conflict is not None
    assert conflict.severity is ConflictSeverity.MINOR
    assert "both can stand" in conflict.explanation


def test_village_and_the_parish_containing_it_are_a_minor_discrepancy() -> None:
    """Containment through the jurisdiction chain leaves both statements standing."""
    parish = JurisdictionAssertion(
        parent_label="Ourense", level="province", parent_authority_id="Q714305"
    )
    village = place_assertion("Cea", authority_id="Q1234567", chain=(parish,))
    province = place_assertion("Ourense", authority_id="Q714305", holder_id="EVI-right")

    conflict = compare_assertions("birth_place", village, province)

    assert conflict is not None
    assert conflict.severity is ConflictSeverity.MINOR


def test_containment_is_checked_in_both_directions() -> None:
    """The coarser record may arrive first; a one-directional test would call that a conflict."""
    parish = JurisdictionAssertion(
        parent_label="Ourense", level="province", parent_authority_id="Q714305"
    )
    village = place_assertion(
        "Cea", authority_id="Q1234567", chain=(parish,), holder_id="EVI-right"
    )
    province = place_assertion("Ourense", authority_id="Q714305")

    conflict = compare_assertions("birth_place", province, village)

    assert conflict is not None
    assert conflict.severity is ConflictSeverity.MINOR


def test_two_places_with_distinct_authorities_conflict() -> None:
    left = place_assertion("Ourense", authority_id="Q714305")
    right = place_assertion("Ponferrada", authority_id="Q985622", holder_id="EVI-right")

    conflict = compare_assertions("birth_place", left, right)

    assert conflict is not None
    assert conflict.severity is ConflictSeverity.MAJOR


def test_a_chain_that_names_another_qid_does_not_make_the_two_places_equal() -> None:
    """Containment needs the *outer* place's own id, not a similar label.

    Without this, "Ourense" the province and "Ourense" the diocese would absorb every village under
    either of them, and no place conflict could ever be reported in the whole corpus.
    """
    other = JurisdictionAssertion(
        parent_label="Ourense", level="diocese", parent_authority_id="Q100"
    )
    village = place_assertion("Cea", authority_id="Q1234567", chain=(other,))
    province = place_assertion("Ourense", authority_id="Q714305", holder_id="EVI-right")

    conflict = compare_assertions("birth_place", village, province)

    assert conflict is not None
    assert conflict.severity is ConflictSeverity.MAJOR


def test_two_bare_labels_that_differ_say_nothing_about_being_different_places() -> None:
    """Without authority, a different spelling and a different place look the same here."""
    left = place_assertion("Barreiro")
    right = place_assertion("Vilar", holder_id="EVI-right")

    assert compare_assertions("birth_place", left, right) is None


def test_two_bare_labels_that_match_agree_without_a_discrepancy() -> None:
    left = place_assertion("Núñez")
    right = place_assertion("nunez", holder_id="EVI-right")

    assert compare_assertions("birth_place", left, right) is None


# --- persons -------------------------------------------------------------------------------------


def test_the_same_person_named_twice_is_not_a_conflict() -> None:
    left = person_assertion("PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7")
    right = person_assertion("PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7", holder_id="CLM-right")

    assert compare_assertions("mother", left, right) is None


def test_competing_parentage_is_a_major_conflict() -> None:
    """Two different people as the mother of one child: both cannot be true.

    M3's identity resolution may soften this when two records merge; that is why the verdict comes
    from a function rather than a comparison nobody will think to revisit.
    """
    left = person_assertion("PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5aaaa")
    right = person_assertion("PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5bbbb", holder_id="CLM-right")

    conflict = compare_assertions("mother", left, right)

    assert conflict is not None
    assert conflict.severity is ConflictSeverity.MAJOR


# --- misuse --------------------------------------------------------------------------------------


def test_comparing_different_kinds_of_fact_is_refused_as_a_programming_error() -> None:
    """A date and a place have not contradicted each other; the caller meant something else."""
    with pytest.raises(ValueError, match="cannot compare a date against a place"):
        compare_assertions("event_date", date_assertion("1884"), place_assertion("Ourense"))


def test_a_date_assertion_without_a_parsed_date_is_refused_at_construction() -> None:
    """Not a convenience check: without it the comparison would reach `None` and guess."""
    with pytest.raises(ValueError, match="needs its parsed date"):
        Assertion(holder_id="EVI-x", kind=AssertionKind.DATE, stated_as="1884")


def test_an_unattributed_assertion_is_refused() -> None:
    with pytest.raises(ValueError, match="must be attributed"):
        Assertion(holder_id="  ", kind=AssertionKind.PERSON, stated_as="PER-1", person_id="PER-1")


def test_a_blank_stated_text_is_refused() -> None:
    with pytest.raises(ValueError, match="as written"):
        Assertion(holder_id="EVI-x", kind=AssertionKind.PERSON, stated_as="", person_id="PER-1")


def test_a_place_reference_must_carry_its_label() -> None:
    with pytest.raises(ValueError, match="label as written"):
        PlaceFacts(label="  ")


# --- resolution attribution ----------------------------------------------------------------------


def sides(*, left_claim: str | None = "CLM-a", right_claim: str | None = "CLM-b") -> tuple:
    return (
        ContradictionSide(side=1, assertion="12 MAR 1884", claim_id=left_claim),
        ContradictionSide(side=2, assertion="3 OCT 1892", claim_id=right_claim),
    )


def contradiction(resolution: ContradictionResolution | None = None) -> Contradiction:
    return Contradiction(
        id="CON-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
        subject_kind="claim",
        subject_id="CLM-a",
        field_name="event_date",
        explanation="two dates that exclude each other",
        sides=sides(),
        resolution=resolution,
    )


def test_an_open_conflict_favours_nobody() -> None:
    assert resolved_in_favour_of(contradiction(), "CLM-a") is False


def test_reconciling_is_not_winning() -> None:
    """Both statements stand, so no conclusion earned anything.

    Scoring this as 0.7 would pay out for work that produced no adjudication -- and reconciled
    rows are exactly the ones a tired researcher is tempted to treat as "sorted".
    """
    reconciled = contradiction(ContradictionResolution(outcome=ResolutionOutcome.RECONCILED))

    assert resolved_in_favour_of(reconciled, "CLM-a") is False


def test_a_conflict_resolved_in_favour_credit_only_the_winning_claim() -> None:
    won = ContradictionResolution(outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=1)

    assert resolved_in_favour_of(contradiction(won), "CLM-a") is True
    assert resolved_in_favour_of(contradiction(won), "CLM-b") is False


def test_a_winner_that_names_no_conclusion_cannot_credit_any_claim() -> None:
    """The side cites an extract only, so nothing shows which conclusion won."""
    evidence_only = Contradiction(
        id="CON-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6c7",
        subject_kind="claim",
        subject_id="CLM-a",
        field_name="event_date",
        explanation="two dates",
        sides=(
            ContradictionSide(side=1, assertion="1884", evidence_id="EVI-1"),
            ContradictionSide(side=2, assertion="1892", evidence_id="EVI-2"),
        ),
        resolution=ContradictionResolution(
            outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=1
        ),
    )

    assert resolved_in_favour_of(evidence_only, "CLM-a") is False


# --- entity invariants ---------------------------------------------------------------------------


def test_a_contradiction_needs_both_alternatives() -> None:
    """SPEC §4 keeps both sides; a one-sided row cannot be re-scored or attributed a winner."""
    with pytest.raises(ValueError, match="exactly the two sides"):
        Contradiction(
            id="CON-x",
            subject_kind="claim",
            subject_id="CLM-a",
            field_name="event_date",
            explanation="one side only",
            sides=(ContradictionSide(side=1, assertion="1884"),),
        )


def test_a_third_side_is_refused_because_the_pair_was_never_one_disagreement() -> None:
    with pytest.raises(ValueError, match="side must be 1 or 2"):
        ContradictionSide(side=3, assertion="1896")


def test_resolved_in_favour_without_a_winner_is_refused() -> None:
    """'In favour' with no side named is indistinguishable from a conflict nobody settled."""
    with pytest.raises(ValueError, match="must name preferred_side"):
        ContradictionResolution(outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR)


def test_reconciled_with_a_winner_is_refused_as_self_contradictory() -> None:
    with pytest.raises(ValueError, match="both"):
        ContradictionResolution(outcome=ResolutionOutcome.RECONCILED, preferred_side=1)


def test_preferred_side_must_be_one_of_the_two_alternatives() -> None:
    with pytest.raises(ValueError, match="must be 1 or 2"):
        ContradictionResolution(outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=7)


def test_a_winner_that_cites_neither_extract_nor_conclusion_is_refused() -> None:
    """Otherwise every claim the conflict touches would look adjudicated in its favour."""
    with pytest.raises(ValueError, match="cites neither extract nor conclusion"):
        Contradiction(
            id="CON-y",
            subject_kind="claim",
            subject_id="CLM-a",
            field_name="event_date",
            explanation="two dates",
            sides=(
                ContradictionSide(side=1, assertion="1884"),
                ContradictionSide(side=2, assertion="1892"),
            ),
            resolution=ContradictionResolution(
                outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=1
            ),
        )


def test_unknown_severity_word_is_refused_rather_than_defaulted() -> None:
    with pytest.raises(ValueError, match="not a ConflictSeverity"):
        Contradiction(
            id="CON-z",
            subject_kind="claim",
            subject_id="CLM-a",
            field_name="event_date",
            explanation="two dates",
            sides=sides(),
            severity="catastrophic",  # type: ignore[arg-type]
        )


def test_severity_defaults_to_major_so_an_unclassified_conflict_blocks_proof() -> None:
    """Fail closed: forgetting to classify must never read as "harmless"."""
    unclassified = contradiction()

    assert unclassified.severity is ConflictSeverity.MAJOR

"""The tree is derived from claims, and derivation must not choose for anyone (Task 1.4).

SPEC §4 gives one rule whose two halves pull against each other. An edge exists when a claim is
strong enough to draw it, *and* competing parents render **both** with a warning badge -- "never
silently pick one". So most of these tests are about what the projection must not do:

* drop a weaker alternative (that would be picking);
* flag a normal mother-and-father family as conflicted (that would train researchers to ignore the
  badge);
* order candidates by strength (a list that reads as a ranking picks without saying so);
* change shape depending on the order rows arrived in -- the acceptance criterion, as a property.

Two places where "unknown" could quietly become an answer are pinned hardest: an unscored claim
is not treated as strong enough to draw an edge (fail closed), and two parents of unrecorded sex
are not guessed into mother and father -- they stay visible, with the ambiguity named.
"""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from genealogy_pro.domain.enums import (
    ClaimStatus,
    ConfidenceBand,
    LineageRole,
    ParentSlot,
)
from genealogy_pro.domain.graph import LineageEdge
from genealogy_pro.evidence.projection import (
    TreeProjection,
    UnshownReason,
    project_parent_sets,
)

CHILD = "PER-child"


def edge(
    claim_number: int,
    parent_id: str,
    *,
    role: LineageRole = LineageRole.PARENT,
    score: int | None = 96,
    status: ClaimStatus = ClaimStatus.PROVEN,
) -> LineageEdge:
    """One lineage row at depth 1 -- the depth a `parents_of` call returns.

    Depth is fixed rather than parameterised because projection ignores it (layout belongs to
    whoever ran the walk), so varying it here would test traversal's bookkeeping and not this
    module. The one test that needs two depths builds those rows directly. `role` defaults to plain
    parenthood, which is what a record states when it names parents without HUSB/WIFE positions.
    """
    return LineageEdge(
        child_id=CHILD,
        parent_id=parent_id,
        claim_id=f"CLM-{claim_number:03d}",
        role=role,
        status=status,
        score=score,
        depth=1,
    )


MOTHER_AND_FATHER = (
    edge(1, "PER-father"),
    edge(2, "PER-mother"),
)

SEXED = {"PER-father": ParentSlot.FATHER, "PER-mother": ParentSlot.MOTHER}


def parents_of(projection: TreeProjection, child_id: str = CHILD) -> tuple[str, ...]:
    for parent_set in projection.parent_sets:
        if parent_set.child_id == child_id:
            return tuple(parent.parent_id for parent in parent_set.parents)
    raise AssertionError(f"no projected parent set for {child_id}")


# --- what draws an edge----------------------------------------------------------------------------


def test_two_parents_of_opposite_sex_are_a_family_not_a_conflict() -> None:
    """It must read clean, or the badge gets ignored like every other false alarm."""
    projection = project_parent_sets(MOTHER_AND_FATHER, slots=SEXED)

    assert parents_of(projection) == ("PER-father", "PER-mother")
    (parent_set,) = projection.parent_sets
    assert parent_set.contested is False
    assert all(not parent.unresolved_conflict for parent in parent_set.parents)


def test_a_link_below_the_tree_floor_is_reported_rather_than_dropped() -> None:
    """SPEC §4 draws edges at `highly_likely`; "too weak" is a finding, not an absence."""
    projection = project_parent_sets((edge(1, "PER-mother", score=80),))

    assert projection.parent_sets == ()
    (unshown,) = projection.unshown
    assert unshown.reason_code is UnshownReason.BELOW_FLOOR
    assert unshown.band is ConfidenceBand.PROBABLE
    assert "floor" in unshown.detail


def test_the_default_floor_is_the_one_spec_4_names() -> None:
    """85 draws a line and 84 does not; the boundary is §5's table, not a literal here."""
    assert project_parent_sets((edge(1, "PER-mother", score=85),)).parent_sets != ()
    assert project_parent_sets((edge(1, "PER-mother", score=84),)).parent_sets == ()


@pytest.mark.parametrize("band", list(ConfidenceBand))
def test_a_score_at_its_own_band_floor_draws_however_the_floor_is_set(band: ConfidenceBand) -> None:
    """Each floor is asked for its own lower bound, so no boundary is written down twice."""
    drawn = project_parent_sets((edge(1, "PER-mother", score=band.lower_bound),), min_band=band)

    assert drawn.parent_sets != ()


@pytest.mark.parametrize(
    "band", [band for band in ConfidenceBand if band is not ConfidenceBand.SPECULATIVE]
)
def test_one_point_below_the_floor_is_reported_instead_of_drawn(band: ConfidenceBand) -> None:
    """`speculative` starts at 0, so it has no score beneath it -- only unscored links fall out."""
    missed = project_parent_sets(
        (edge(1, "PER-mother", score=band.lower_bound - 1),), min_band=band
    )

    assert missed.parent_sets == ()
    assert [link.reason_code for link in missed.unshown] == [UnshownReason.BELOW_FLOOR]


def test_the_caller_can_lower_the_floor_without_moving_any_number() -> None:
    """A person page showing weak links is a display choice, not a new threshold."""
    projection = project_parent_sets(
        (edge(1, "PER-mother", score=80),), min_band=ConfidenceBand.PROBABLE
    )

    assert parents_of(projection) == ("PER-mother",)


def test_an_unscored_claim_does_not_draw_an_edge_even_at_the_lowest_floor() -> None:
    """Never scored is unknown strength, and unknown never counts as sufficient (§5)."""
    unscored = project_parent_sets((edge(1, "PER-mother", score=None),))
    widest = project_parent_sets(
        (edge(1, "PER-mother", score=None),), min_band=ConfidenceBand.SPECULATIVE
    )

    assert unscored.parent_sets == ()
    assert widest.parent_sets == ()
    (unshown,) = unscored.unshown
    assert unshown.reason_code is UnshownReason.UNSCORED
    assert "never scored" in unshown.detail


def test_a_rejected_conclusion_draws_no_edge_however_high_it_scored() -> None:
    """A conclusion that was rejected cannot put a line in somebody's tree by being confident."""
    projection = project_parent_sets(
        (edge(1, "PER-mother", score=100, status=ClaimStatus.REJECTED),)
    )

    assert projection == TreeProjection(parent_sets=(), unshown=())


def test_a_child_whose_only_links_were_rejected_appears_nowhere() -> None:
    """ "Nothing stands" is a different answer from "no parents", so no empty set is invented."""
    projection = project_parent_sets((edge(1, "PER-mother", status=ClaimStatus.REJECTED),))

    assert projection.parent_sets == ()
    assert projection.unshown == ()


def test_an_empty_input_projects_to_an_empty_tree_rather_than_an_error() -> None:
    """Unlike validation, arriving with nothing is the normal case: a leaf has no parent claims."""
    assert project_parent_sets(()) == TreeProjection(parent_sets=(), unshown=())


# --- one edge per pair-----------------------------------------------------------------------------


def test_two_claims_naming_the_same_pair_become_one_edge_carrying_both() -> None:
    """One relationship, two conclusions -- and both must stay traceable (SPEC §4)."""
    projection = project_parent_sets(
        (edge(1, "PER-mother", score=88), edge(2, "PER-mother", score=97)), slots=SEXED
    )

    (parent_set,) = projection.parent_sets
    (mother,) = parent_set.parents
    assert mother.claim_ids == ("CLM-001", "CLM-002")
    assert (mother.score, mother.band) == (97, ConfidenceBand.PROVEN)


def test_pedigree_collapse_is_one_edge_however_many_times_the_walk_met_it() -> None:
    """The same couple reached at depth 1 and depth 3 is one relationship, not two."""
    shallow = edge(1, "PER-mother")
    deep = LineageEdge(
        child_id=CHILD,
        parent_id="PER-mother",
        claim_id="CLM-002",
        role=LineageRole.PARENT,
        status=ClaimStatus.PROVEN,
        score=96,
        depth=3,
    )

    projection = project_parent_sets((shallow, deep), slots=SEXED)

    assert len(projection.parent_sets[0].parents) == 1
    assert projection.parent_sets[0].parents[0].claim_ids == ("CLM-001", "CLM-002")


def test_the_strongest_claim_on_a_pair_governs_its_band() -> None:
    """§4's "max over those claims": a weak witness does not drag the link down."""
    projection = project_parent_sets(
        (edge(1, "PER-mother", score=60), edge(2, "PER-mother", score=95)), slots=SEXED
    )

    (mother,) = projection.parent_sets[0].parents
    assert mother.band is ConfidenceBand.PROVEN


# --- competing candidates--------------------------------------------------------------------------


def test_two_women_both_named_as_mother_are_one_conflict_and_neither_is_dropped() -> None:
    """SPEC §4's whole point: both alternatives render, with the disagreement visible."""
    first = edge(1, "PER-mother-a")
    second = edge(2, "PER-mother-b", score=95)
    projection = project_parent_sets(
        (first, second),
        slots={"PER-mother-a": ParentSlot.MOTHER, "PER-mother-b": ParentSlot.MOTHER},
    )

    assert parents_of(projection) == ("PER-mother-a", "PER-mother-b")
    (parent_set,) = projection.parent_sets
    assert parent_set.contested is True
    assert [parent.unresolved_conflict for parent in parent_set.parents] == [True, True]
    assert "mother" in parent_set.parents[0].conflict_reasons[0]


def test_candidates_are_ordered_by_id_and_never_by_score() -> None:
    """Ordering by strength picks a winner silently; §4 forbids that even presentationally."""
    projection = project_parent_sets(
        (edge(1, "PER-z-weak-mother", score=86), edge(2, "PER-a-strong-mother", score=100)),
        slots={"PER-z-weak-mother": ParentSlot.MOTHER, "PER-a-strong-mother": ParentSlot.MOTHER},
    )

    assert parents_of(projection) == ("PER-a-strong-mother", "PER-z-weak-mother")


def test_both_alternatives_keep_their_claims_so_a_reviewer_can_compare_them() -> None:
    projection = project_parent_sets(
        (edge(1, "PER-mother-a"), edge(2, "PER-mother-b")),
        slots={"PER-mother-a": ParentSlot.MOTHER, "PER-mother-b": ParentSlot.MOTHER},
    )

    assert [parent.claim_ids for parent in projection.parent_sets[0].parents] == [
        ("CLM-001",),
        ("CLM-002",),
    ]


def test_two_parents_of_unrecorded_sex_stay_visible_without_a_conflict_flag() -> None:
    """Guessing mother-and-father is wrong for rivals; guessing rivalry flags every family."""
    projection = project_parent_sets((edge(1, "PER-parent-a"), edge(2, "PER-parent-b")))

    (parent_set,) = projection.parent_sets
    assert parent_set.contested is False
    assert parents_of(projection) == ("PER-parent-a", "PER-parent-b")
    assert "sex" in parent_set.caveat


def test_three_parents_are_contested_whatever_their_sexes() -> None:
    """Two is the most a person can have, so a third is a disagreement even if no slot repeats."""
    projection = project_parent_sets((edge(1, "PER-a"), edge(2, "PER-b"), edge(3, "PER-c")))

    (parent_set,) = projection.parent_sets
    assert parent_set.contested is True
    assert all(parent.unresolved_conflict for parent in parent_set.parents)
    assert any("two" in reason for reason in parent_set.parents[0].conflict_reasons)


def test_an_unplaced_candidate_does_not_join_the_known_slot_s_rivalry() -> None:
    """A candidate whose sex was never recorded cannot be placed, so it competes with nobody."""
    projection = project_parent_sets(
        (edge(1, "PER-mother-a"), edge(2, "PER-mother-b")),
        slots={"PER-mother-a": ParentSlot.MOTHER},
    )

    (parent_set,) = projection.parent_sets
    assert parent_set.contested is False  # only one known mother; the other is unplaced


def test_conflict_reasons_come_in_a_fixed_order_whatever_the_input_order() -> None:
    """A reason list that shuffled would make two identical trees look like different findings."""
    edges = (edge(1, "PER-a"), edge(2, "PER-b"), edge(3, "PER-c"))

    forward = project_parent_sets(edges)
    backward = project_parent_sets(tuple(reversed(edges)))

    assert [p.conflict_reasons for p in forward.parent_sets[0].parents] == [
        p.conflict_reasons for p in backward.parent_sets[0].parents
    ]


def test_a_contest_is_reported_even_when_neither_side_clears_the_floor() -> None:
    """Rivalry is decided before the floor, not after it.

    Both mothers score speculative, so neither draws an edge. Reporting them as two unrelated gaps
    would be the silent pick §4 forbids, done by omission: the reader sees two dotted lines and no
    sign that one position is disputed. The disagreement is a property of what the records assert,
    not of how well either side happens to score.
    """
    projection = project_parent_sets(
        (
            edge(1, "PER-mother-a", role=LineageRole.MOTHER, score=16),
            edge(2, "PER-mother-b", role=LineageRole.MOTHER, score=16),
        )
    )

    assert projection.parent_sets == ()
    assert len(projection.unshown) == 2
    assert all(link.unresolved_conflict for link in projection.unshown)
    assert all("mother position" in link.conflict_reasons[0] for link in projection.unshown)
    assert all("floor" in link.detail for link in projection.unshown), (
        "the gap report still says why no line was drawn"
    )


def test_an_unscored_rival_still_names_the_position_it_is_competing_for() -> None:
    """A claim nobody scored has no strength, but it is still an asserted parent (SPEC §5)."""
    projection = project_parent_sets(
        (
            edge(1, "PER-mother-a", role=LineageRole.MOTHER, score=95),
            edge(2, "PER-mother-b", role=LineageRole.MOTHER, score=None),
        )
    )

    (drawn,) = projection.parent_sets
    (gap,) = projection.unshown
    assert drawn.parents[0].unresolved_conflict is True
    assert gap.unresolved_conflict is True
    assert gap.reason_code is UnshownReason.UNSCORED


def test_the_contest_reported_on_gaps_does_not_depend_on_row_order() -> None:
    """The same disagreement, stated in the same words, whichever order the rows arrived in."""
    edges = (
        edge(1, "PER-mother-a", role=LineageRole.MOTHER, score=16),
        edge(2, "PER-mother-b", role=LineageRole.MOTHER, score=30),
    )

    forward = project_parent_sets(edges)
    backward = project_parent_sets(tuple(reversed(edges)))

    assert forward.unshown == backward.unshown


# --- stated positions outrank inferred ones (ADR-012)---------------------------------------------


def test_a_stated_position_outranks_recorded_sex_on_both_sides_at_once() -> None:
    """HUSB/WIFE say who held which position; a person's recorded sex cannot move them."""
    projection = project_parent_sets(
        (
            edge(1, "PER-stated-mother", role=LineageRole.MOTHER),
            edge(2, "PER-stated-father", role=LineageRole.FATHER),
        ),
        slots={
            "PER-stated-mother": ParentSlot.FATHER,  # recorded sex says otherwise
            "PER-stated-father": ParentSlot.MOTHER,
        },
    )

    (parent_set,) = projection.parent_sets
    by_id = {parent.parent_id: parent for parent in parent_set.parents}
    assert by_id["PER-stated-mother"].slot is ParentSlot.MOTHER
    assert by_id["PER-stated-father"].slot is ParentSlot.FATHER
    assert parent_set.contested is False


def test_a_plain_parent_edge_falls_back_to_recorded_sex() -> None:
    """When the record stated only parenthood, the person's recorded sex places them."""
    projection = project_parent_sets((edge(1, "PER-mother"), edge(2, "PER-father")), slots=SEXED)

    by_id = {parent.parent_id: parent for parent in projection.parent_sets[0].parents}
    assert by_id["PER-mother"].slot is ParentSlot.MOTHER
    assert by_id["PER-father"].slot is ParentSlot.FATHER


def test_two_stated_mothers_conflict_with_no_sex_data_at_all() -> None:
    """The conflict must be visible from the records alone; sex data may not exist at all."""
    projection = project_parent_sets(
        (
            edge(1, "PER-mother-a", role=LineageRole.MOTHER),
            edge(2, "PER-mother-b", role=LineageRole.MOTHER),
        ),
    )

    assert parents_of(projection) == ("PER-mother-a", "PER-mother-b")
    (parent_set,) = projection.parent_sets
    assert parent_set.contested is True
    assert all(parent.unresolved_conflict for parent in parent_set.parents)
    assert all(
        "mother" in reason for parent in parent_set.parents for reason in parent.conflict_reasons
    )


def test_a_stated_position_joins_rivalry_with_a_sex_inferred_one() -> None:
    """Stated and inferred slots are the same position: a named mother rivals a sex-mapped one."""
    projection = project_parent_sets(
        (edge(1, "PER-stated", role=LineageRole.MOTHER), edge(2, "PER-inferred")),
        slots={"PER-inferred": ParentSlot.MOTHER},
    )

    (parent_set,) = projection.parent_sets
    assert parent_set.contested is True
    assert all(parent.unresolved_conflict for parent in parent_set.parents)


def test_a_candidate_named_both_positions_is_flagged_and_left_unplaced() -> None:
    """Corrupted data names one person mother and father; neither position may be assumed."""
    projection = project_parent_sets(
        (
            edge(1, "PER-both", role=LineageRole.MOTHER),
            edge(2, "PER-both", role=LineageRole.FATHER),
        ),
        slots={"PER-both": ParentSlot.MOTHER},  # recorded sex must not break the tie
    )

    (parent_set,) = projection.parent_sets
    (candidate,) = parent_set.parents
    assert candidate.slot is ParentSlot.UNKNOWN
    assert candidate.unresolved_conflict is True
    assert any("mother" in reason and "father" in reason for reason in candidate.conflict_reasons)


# --- determinism (the acceptance criterion)--------------------------------------------------------


def test_reversing_the_rows_changes_nothing_about_the_projection() -> None:
    edges = (
        edge(1, "PER-mother-a", score=95),
        edge(2, "PER-father", score=88),
        edge(3, "PER-mother-b", score=96),
        edge(4, "PER-weak", score=70),
    )

    assert project_parent_sets(edges) == project_parent_sets(tuple(reversed(edges)))


@st.composite
def lineage_edges(draw: st.DrawFn) -> list[LineageEdge]:
    """A handful of claim rows over two children and four candidate parents.

    Claim ids come from the row's position, so every draw holds distinct conclusions while parents
    repeat -- which is what produces competing candidates, collapsed pairs and mixed statuses.
    """
    count = draw(st.integers(min_value=0, max_value=6))
    return [
        LineageEdge(
            child_id=draw(st.sampled_from(["PER-c1", "PER-c2"])),
            parent_id=draw(st.sampled_from(["PER-p1", "PER-p2", "PER-p3", "PER-p4"])),
            claim_id=f"CLM-{position:03d}",
            role=draw(
                st.sampled_from((LineageRole.PARENT, LineageRole.MOTHER, LineageRole.FATHER))
            ),
            status=draw(st.sampled_from(ClaimStatus)),
            score=draw(st.one_of(st.none(), st.integers(min_value=0, max_value=100))),
            depth=draw(st.integers(min_value=1, max_value=4)),
        )
        for position in range(count)
    ]


@given(data=st.data())
def test_the_projection_is_identical_under_any_permutation_of_the_rows(
    data: st.DataObject,
) -> None:
    """Claim order is an artefact of whichever query ran last; the tree may not inherit it.

    The permutation is drawn rather than one fixed reversal, because the bug this guards against
    -- a first-wins merge, or a note built in arrival order -- only shows up for particular orders.
    """
    edges = data.draw(lineage_edges())
    shuffled = data.draw(st.permutations(edges))

    assert project_parent_sets(shuffled) == project_parent_sets(edges)

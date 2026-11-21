"""The tree layout: who is drawn, who is reported, and in what order (Task 1.13; SPEC §4).

SPEC §4's tree rule has three parts, and each is a different kind of failure if the layout gets it
wrong:

**The floor decides what draws a line.** A link below the policy band is not invisible -- it is
listed as *not supported by the evidence*. Dropping it silently is how a family tree quietly becomes
one that nobody chose.

**The floor comes from the policy object.** No number in this file says `HIGHLY_LIKELY`. A pack that
tightens the policy tightens every reader at once, and a test that passes a different policy proves
the wiring, not just the default.

**Collateral relatives are in the tree.** Siblings, nephews and nieces are reached through a shared
parent, so the layout has to walk in both directions; an upward-only walk would be a pedigree chart
with the people below the root missing.

Everything here is checked against the pure builder. The database adds nothing to these rules, and
that is the point: the same assertions hold whether the edges came from a CTE or a hand-built list.
"""

from __future__ import annotations

from itertools import permutations

from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ConfidenceBand,
    LineageRole,
    ParentSlot,
)
from genealogy_pro.domain.graph import LineageEdge
from genealogy_pro.evidence.policy import ConfidencePolicy
from genealogy_pro.evidence.tree_view import (
    MAX_TREE_NODES,
    TreeLayout,
    TreeNode,
    build_tree_view,
)

PROVEN = 95
HIGHLY = 88
PROBABLE = 72

PEOPLE: dict[str, Person] = {
    "root": Person(
        id="root",
        normalized_name="Outeiro, Aurora",
        given_name="Aurora",
        surname="Outeiro",
        birth_year=1884,
    ),
    "father": Person(
        id="father", normalized_name="Outeiro, Jacinto", given_name="Jacinto", surname="Outeiro"
    ),
    "mother": Person(
        id="mother", normalized_name="Seoane, Maria", given_name="Maria", surname="Seoane"
    ),
    "brother": Person(
        id="brother", normalized_name="Outeiro, Xoan", given_name="Xoan", surname="Outeiro"
    ),
    "nephew": Person(
        id="nephew", normalized_name="Outeiro, Ramon", given_name="Ramon", surname="Outeiro"
    ),
    "grandfather": Person(
        id="grandfather",
        normalized_name="Outeiro, Manuel",
        given_name="Manuel",
        surname="Outeiro",
    ),
    "possible": Person(
        id="possible", normalized_name="Unknown, Woman", given_name="Unknown", surname="Unknown"
    ),
}


def edge(
    child: str, parent: str, score: int | None = HIGHLY, claim_id: str = "CLM-1"
) -> LineageEdge:
    return LineageEdge(
        child_id=child,
        parent_id=parent,
        claim_id=claim_id,
        role=LineageRole.PARENT,
        status=ClaimStatus.HYPOTHESIS,
        score=score,
        depth=1,
    )


def layout(people: dict[str, Person] = PEOPLE, **overrides: object) -> TreeLayout:
    return TreeLayout(people=people, **overrides)  # type: ignore[arg-type]


def drawn_pairs(tree) -> set[tuple[str, str]]:
    return {(link.child_id, link.parent_id) for link in tree.links}


def person(tree, person_id: str) -> TreeNode:
    """A node the test is about, refusing to compare against `None`."""
    node = tree.node(person_id)
    assert node is not None, f"{person_id} is not in the tree"
    return node


def relation_of(tree, person_id: str) -> str:
    return person(tree, person_id).relation


# ------------------------------------------------------------------ the floor is the policy's


def test_default_floor_draws_highly_likely_and_not_probable() -> None:
    tree = build_tree_view(
        "root",
        [edge("root", "father", HIGHLY), edge("root", "possible", PROBABLE)],
        ConfidencePolicy(),
        layout(),
    )

    assert drawn_pairs(tree) == {("root", "father")}
    assert tree.band_floor is ConfidenceBand.HIGHLY_LIKELY
    assert [(gap.child_id, gap.parent_id) for gap in tree.unproven] == [("root", "possible")]
    assert tree.unproven[0].reason_code == "below_floor"
    assert "highly_likely" in tree.unproven[0].detail


def test_a_stricter_policy_moves_the_line_and_no_number_is_written_down() -> None:
    edges = [edge("root", "father", HIGHLY), edge("root", "grandfather", PROVEN)]
    stricter = ConfidencePolicy(tree_band_floor=ConfidenceBand.PROVEN)

    tree = build_tree_view("root", edges, stricter, layout())

    assert drawn_pairs(tree) == {("root", "grandfather")}
    assert tree.band_floor is ConfidenceBand.PROVEN
    assert tree.node("father") is None
    assert relation_of(tree, "grandfather") == "parent"
    assert [(gap.parent_id, gap.band) for gap in tree.unproven] == [
        ("father", ConfidenceBand.HIGHLY_LIKELY)
    ]


def test_a_looser_floor_draws_a_weak_link_as_a_line_not_a_gap() -> None:
    edges = [edge("root", "possible", PROBABLE)]

    silent = build_tree_view("root", edges, ConfidencePolicy(), layout())
    assert silent.links == ()

    dashed = build_tree_view(
        "root", edges, ConfidencePolicy(tree_band_floor=ConfidenceBand.POSSIBLE), layout()
    )
    assert len(dashed.links) == 1
    assert dashed.links[0].dashed is False  # the floor asked for it, so it is a real line
    assert relation_of(dashed, "possible") == "parent"


def test_unproven_links_are_drawn_only_when_the_caller_asks() -> None:
    edges = [edge("root", "father", HIGHLY), edge("root", "possible", PROBABLE)]
    shown = build_tree_view("root", edges, ConfidencePolicy(), layout(include_unproven=True))

    assert len(shown.links) == 2
    gap = next(link for link in shown.links if link.parent_id == "possible")
    assert gap.dashed is True
    assert gap.slot.value == "unknown"  # projection refused to place it; layout does not guess
    assert relation_of(shown, "possible") == "parent"


# ------------------------------------------------------------------ collateral relatives


def test_a_sibling_is_reached_through_the_shared_parent() -> None:
    tree = build_tree_view(
        "root",
        [
            edge("root", "father", HIGHLY),
            edge("brother", "father", HIGHLY),
        ],
        ConfidencePolicy(),
        layout(),
    )

    assert relation_of(tree, "brother") == "sibling"
    assert person(tree, "brother").generation == 0  # same generation, one step sideways
    assert drawn_pairs(tree) == {("root", "father"), ("brother", "father")}


def test_a_spouse_reached_through_a_shared_child_is_spouse_not_sibling() -> None:
    tree = build_tree_view(
        "vladimirus",
        [
            edge("child", "vladimirus", HIGHLY),
            edge("child", "catalina", HIGHLY),
        ],
        ConfidencePolicy(),
        layout(
            people={
                **PEOPLE,
                "vladimirus": Person(id="vladimirus", normalized_name="Vladimirus Lubieniecki"),
                "catalina": Person(id="catalina", normalized_name="Luisa Catalina Puppo Colluzzi"),
                "child": Person(id="child", normalized_name="Susana Maria Lubieniecki"),
            }
        ),
    )

    assert relation_of(tree, "catalina") == "spouse"
    assert person(tree, "catalina").generation == 0
    assert relation_of(tree, "child") == "child"
    assert person(tree, "child").generation == -1


def test_a_nephew_is_in_the_tree_though_he_is_not_a_descendant() -> None:
    tree = build_tree_view(
        "root",
        [
            edge("root", "father", HIGHLY),
            edge("brother", "father", HIGHLY),
            edge("nephew", "brother", HIGHLY),
        ],
        ConfidencePolicy(),
        layout(),
    )

    assert relation_of(tree, "nephew") == "niece/nephew"
    assert person(tree, "nephew").generation == -1


def test_depth_is_measured_from_the_root_not_along_the_chain() -> None:
    # grandfather's other child is a sibling's sibling: still two up, one down from the root.
    tree = build_tree_view(
        "root",
        [
            edge("root", "father", HIGHLY),
            edge("father", "grandfather", HIGHLY),
            edge("brother", "father", HIGHLY),
        ],
        ConfidencePolicy(),
        layout(),
    )

    assert person(tree, "grandfather").generation == 2
    assert relation_of(tree, "brother") == "sibling"
    assert relation_of(tree, "father") == "parent"


def test_descendants_are_named_as_children_not_as_ancestors() -> None:
    tree = build_tree_view(
        "root",
        [edge("child", "root", HIGHLY)],
        ConfidencePolicy(),
        layout(people={**PEOPLE, "child": Person(id="child", normalized_name="Mendez, Belen")}),
    )

    assert relation_of(tree, "child") == "child"
    assert person(tree, "child").generation == -1


# ------------------------------------------------------------------ competing parentage


def test_two_distinct_positions_are_a_family_not_a_conflict() -> None:
    tree = build_tree_view(
        "root",
        [
            edge("root", "father", HIGHLY, claim_id="CLM-1"),
            edge("root", "mother", HIGHLY, claim_id="CLM-2"),
        ],
        ConfidencePolicy(),
        layout(slots={"father": ParentSlot.FATHER, "mother": ParentSlot.MOTHER}),
    )

    assert len(tree.links) == 2
    assert tree.contested_links == ()  # two distinct positions is a family, not a conflict
    assert not person(tree, "root").contested


def test_two_candidates_for_one_position_are_both_drawn_and_both_flagged() -> None:
    # `possible` outscores `father`: if the layout ranked candidates, the weaker one would vanish.
    tree = build_tree_view(
        "root",
        [
            edge("root", "possible", PROVEN, claim_id="CLM-1"),
            edge("root", "father", HIGHLY, claim_id="CLM-2"),
        ],
        ConfidencePolicy(),
        layout(slots={"father": ParentSlot.FATHER, "possible": ParentSlot.FATHER}),
    )

    root = person(tree, "root")
    assert root.contested is True
    assert len(tree.contested_links) == 2
    # Candidates come back in id order, never ranked: ranking them would pick for the researcher.
    assert [link.parent_id for link in tree.links] == ["father", "possible"]
    assert all(
        "father position" in reason for link in tree.links for reason in link.conflict_reasons
    )
    assert root.caveat == ""  # the disagreement already has a name


def test_parents_whose_position_the_records_left_blank_are_caveated_not_conflicted() -> None:
    tree = build_tree_view(
        "root",
        [edge("root", "father", HIGHLY), edge("root", "mother", HIGHLY)],
        ConfidencePolicy(),
        layout(),  # no slots given: nobody stated a position, so nothing is competing
    )

    root = person(tree, "root")
    assert root.caveat
    assert root.contested is False
    assert tree.contested_links == ()


def test_order_of_the_edges_does_not_change_the_tree() -> None:
    edges = [
        edge("root", "father", HIGHLY),
        edge("brother", "father", HIGHLY),
        edge("nephew", "brother", HIGHLY),
    ]
    reference = build_tree_view("root", edges, ConfidencePolicy(), layout())

    for shuffled in permutations(edges):
        assert build_tree_view("root", list(shuffled), ConfidencePolicy(), layout()) == reference


# ------------------------------------------------------------------ the node budget


def test_a_walk_over_the_cap_is_truncated_and_says_so() -> None:
    extra = 40
    edges = [edge("root", f"parent{index}", HIGHLY) for index in range(MAX_TREE_NODES + extra)]
    tree = build_tree_view("root", edges, ConfidencePolicy(), layout())

    assert tree.truncated is True
    assert tree.discovered_nodes == MAX_TREE_NODES + extra + 1  # the parents, plus the root
    assert tree.omitted_nodes == extra + 1
    assert len(tree.nodes) == MAX_TREE_NODES
    assert len(tree.links) == MAX_TREE_NODES - 1


def test_the_cap_can_be_raised_for_a_report_without_moving_the_rule() -> None:
    edges = [edge("root", f"parent{index}", HIGHLY) for index in range(MAX_TREE_NODES + 100)]
    capped = build_tree_view("root", edges, ConfidencePolicy(), layout())
    full = build_tree_view("root", edges, ConfidencePolicy(), layout(max_nodes=700))

    assert capped.truncated and not full.truncated
    assert len(full.nodes) == 601


def test_a_gap_is_reported_only_when_it_touches_the_people_on_the_page() -> None:
    # A line between two strangers is not this person's tree; the panel reports gaps around the
    # people actually shown, so a page never wanders into somebody else's research.
    tree = build_tree_view(
        "root",
        [
            edge("root", "father", HIGHLY),
            edge("root", "possible", PROBABLE),
            edge("stranger", "ghost", PROBABLE),
        ],
        ConfidencePolicy(),
        layout(
            people={
                **PEOPLE,
                "stranger": Person(id="stranger", normalized_name="Nobody, Stranger"),
                "ghost": Person(id="ghost", normalized_name="Ghost, Nobody"),
            }
        ),
    )

    assert person(tree, "father") is not None
    assert tree.node("possible") is None
    assert tree.node("ghost") is None
    assert tree.node("stranger") is None
    assert [(gap.child_id, gap.parent_id) for gap in tree.unproven] == [("root", "possible")]


# ------------------------------------------------------------------ identity that is not a guess


def test_the_root_is_shown_even_when_nothing_supports_it() -> None:
    tree = build_tree_view("root", [], ConfidencePolicy(), layout())

    assert len(tree.nodes) == 1
    assert tree.root_label == "Aurora Outeiro"
    assert person(tree, "root").generation == 0
    assert person(tree, "root").relation == "self"


def test_a_person_without_a_record_shows_the_id_rather_than_a_blank() -> None:
    tree = build_tree_view(
        "root",
        [edge("root", "unknown_parent", HIGHLY)],
        ConfidencePolicy(),
        layout(),
    )

    assert person(tree, "unknown_parent").label == "unknown_parent"


def test_witnesses_are_distinct_extracts_not_claim_rows() -> None:
    tree = build_tree_view(
        "root",
        [
            edge("root", "father", HIGHLY, claim_id="CLM-1"),
            edge("root", "father", HIGHLY, claim_id="CLM-2"),
        ],
        ConfidencePolicy(),
        layout(evidence_ids={"CLM-1": ("EVD-1",), "CLM-2": ("EVD-1", "EVD-2")}),
    )

    assert len(tree.links) == 1
    assert tree.links[0].evidence_count == 2
    assert tree.links[0].claim_ids == ("CLM-1", "CLM-2")

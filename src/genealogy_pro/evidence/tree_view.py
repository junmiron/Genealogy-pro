"""The tree a person sees, laid out from a traversal (Task 1.13; SPEC §4).

Pure, and deliberately so: `projection.py` decides *which links qualify*, and this module only
arranges them around a root. No database, no clock, no locale. That separation is what makes the
acceptance criterion testable in one file -- the band floor arrives through the `policy` argument,
so a display module never writes `HIGHLY_LIKELY` down, and a pack that wants stricter trees changes
one field of the policy object and every reader (CLI, API, browser, report) follows.

Layout rules, in the order they matter:

**Root at the person asked about.** The tree is not the whole forest. It is one person's direct
line plus the collateral relatives reachable through it -- siblings, nieces, nephews -- which is
what a researcher actually reads when they open a person.

**Links below the floor are reported, not drawn.** SPEC §4 forbids silently dropping them. They
come back in `unproven`, a separate panel; a dashed edge appears only when the caller asks for one,
because a dashed line in a printed tree is easy to mistake for a real one.

**Determinism.** Node order comes from a breadth-first walk whose neighbours are sorted by person
id, so the same claims in a different order produce the same tree. Nothing depends on which row the
database happened to return first.

**Node cap.** SPEC §13 targets 500 nodes for the tree view. When a walk would show more, the tree
stops at the cap and says so: `truncated: true` plus how many nodes were left out. Silently
trimming the deep generations would present a partial tree as the whole answer.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ConfidenceBand, ParentSlot
from genealogy_pro.domain.graph import MAX_TRAVERSAL_DEPTH, LineageEdge
from genealogy_pro.evidence.policy import ConfidencePolicy
from genealogy_pro.evidence.projection import (
    TreeProjection,
    UnshownLink,
    project_parent_sets,
)

#: SPEC §13: "tree view ≤ 500 nodes" at p95 under 200 ms. A display limit, not a claim about the
#: data: everything walked is still counted, and the truncation is reported.
MAX_TREE_NODES: Final[int] = 500

#: How far up and down the walk goes by default. Five generations reaches great-great
#: grandparents -- the depth where a real export's gaps start to bite -- without turning a person
#: page into an unbounded crawl of every collateral branch.
DEFAULT_TREE_GENERATIONS: Final[int] = 5

#: The deepest walk any reader may ask for: the traversal port's own ceiling. The node cap
#: above is what protects the read's time, not the depth -- a 25-generation walk of a real
#: pedigree is small; a 25-generation walk of a dense one is cut at 500 nodes and reported.
MAX_TREE_GENERATIONS: Final[int] = MAX_TRAVERSAL_DEPTH

#: (steps up, steps down) -> the word a researcher uses for it. Past two generations in either
#: direction the label states what was measured instead of guessing a genealogy term.
_RELATIONS: Final[Mapping[tuple[int, int], str]] = {
    (0, 0): "self",
    (1, 0): "parent",
    (2, 0): "grandparent",
    (0, 1): "child",
    (0, 2): "grandchild",
    (1, 1): "sibling",
    (1, 2): "niece/nephew",
    (2, 1): "aunt/uncle",
    (2, 2): "cousin",
}

#: Reach words used only when the walk descended to the target: the same (up, down) measured from
#: below is a marriage, not a blood line -- (1, 1) is a spouse here, and a sibling in _RELATIONS.
_DOWN_RELATIONS: Final[Mapping[tuple[int, int], str]] = {
    (1, 1): "spouse",
    (2, 1): "parent-in-law",
    (1, 2): "child's spouse",
    (1, 3): "grandchild's spouse",
}


@dataclass(frozen=True, slots=True)
class TreeLink:
    """One parent-child line drawn in the tree.

    `evidence_ids` are the *distinct* extracts standing behind the merged claims (SPEC §4: several
    records asserting the same pair is one edge with several witnesses). The ids travel with the
    edge so a witness count can be checked, not just read; the count is never a claim count and
    never a percentage.
    """

    child_id: str
    parent_id: str
    slot: ParentSlot
    band: ConfidenceBand | None
    score: int | None
    evidence_ids: tuple[str, ...]
    claim_ids: tuple[str, ...]
    conflict_reasons: tuple[str, ...]
    dashed: bool

    @property
    def evidence_count(self) -> int:
        """The witness count, derived from the ids so the two can never disagree."""
        return len(self.evidence_ids)

    @property
    def contested(self) -> bool:
        return bool(self.conflict_reasons)


@dataclass(frozen=True, slots=True)
class TreeNode:
    """A person in the tree, with where they sit relative to the root.

    `generation` is signed: ancestors positive, descendants negative, so a sibling shares the
    root's generation and a nephew sits one below it. `relation` names the path the walk took,
    which is why a nephew and a grandchild can share a generation and still read differently.
    """

    person_id: str
    label: str
    generation: int
    relation: str
    birth_year: int | None
    death_year: int | None
    links: tuple[TreeLink, ...]
    caveat: str
    contested: bool


@dataclass(frozen=True, slots=True)
class UnprovenLink:
    """A link the claims assert and the evidence does not support (SPEC §4's gap report).

    The projection's `detail` travels through verbatim: why a line is missing is part of the
    finding, not a footnote a display layer may rephrase.
    """

    child_id: str
    child_label: str
    parent_id: str
    parent_label: str
    band: ConfidenceBand | None
    score: int | None
    reason_code: str
    detail: str
    evidence_ids: tuple[str, ...]
    claim_ids: tuple[str, ...]
    #: The rivalry this gap belongs to, if any. A link too weak to draw is still an asserted
    #: parent, and an asserted rival is part of the disagreement (SPEC §4).
    conflict_reasons: tuple[str, ...] = ()

    @property
    def evidence_count(self) -> int:
        return len(self.evidence_ids)


@dataclass(frozen=True, slots=True)
class TreeLayout:
    """What the caller hands the layout: the records, the witnesses, and the display choices.

    A bundle rather than six keyword arguments because the builder already takes the root, the
    edges and the policy; passing the rest as one object keeps the call site readable and makes the
    display choices something a caller can build once and reuse for CLI, API and report.
    """

    people: Mapping[str, Person]
    evidence_ids: Mapping[str, tuple[str, ...]] | None = None
    slots: Mapping[str, ParentSlot] | None = None
    include_unproven: bool = False
    generations: int = DEFAULT_TREE_GENERATIONS
    max_nodes: int = MAX_TREE_NODES
    retired_endpoints: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TreeView:
    """A person-rooted tree, ready to render."""

    root_id: str
    root_label: str
    generations: int
    band_floor: ConfidenceBand
    nodes: tuple[TreeNode, ...]
    links: tuple[TreeLink, ...]
    unproven: tuple[UnprovenLink, ...]
    truncated: bool
    omitted_nodes: int
    discovered_nodes: int
    retired_endpoints: tuple[str, ...]

    @property
    def contested_nodes(self) -> tuple[TreeNode, ...]:
        """Nodes whose parentage somebody disagrees about -- the badge the tree must show."""
        return tuple(node for node in self.nodes if node.contested)

    @property
    def contested_links(self) -> tuple[TreeLink, ...]:
        """Drawn edges that carry a conflict, so competing parentage is listable, not implied."""
        return tuple(link for link in self.links if link.contested)

    def node(self, person_id: str) -> TreeNode | None:
        return next((item for item in self.nodes if item.person_id == person_id), None)


def build_tree_view(
    root_id: str,
    edges: Iterable[LineageEdge],
    policy: ConfidencePolicy,
    layout: TreeLayout,
) -> TreeView:
    """Arrange a walked set of lineage edges into a person-rooted tree.

    Args:
        root_id: the person the tree is about.
        edges: lineage edges from a `GraphStore` walk; their order is irrelevant.
        policy: supplies the band floor. Nothing in this function names a band.
        layout: the person records, the live extracts behind each claim, and the display choices.

    Returns:
        A :class:`TreeView`. The root is always in it, even when nothing stands behind it: a person
        with no proven parentage is a finding, not an empty page.
    """
    projection = project_parent_sets(edges, slots=layout.slots, min_band=policy.tree_band_floor)
    caveats = {parent_set.child_id: parent_set.caveat for parent_set in projection.parent_sets}

    links = _drawn_links(projection, layout.evidence_ids)
    if layout.include_unproven:
        links += [_dashed_link(gap, layout.evidence_ids) for gap in projection.unshown]
    drawn = tuple(links)

    walk = _breadth_first_walk(root_id, _adjacency(drawn))
    shown = walk[: layout.max_nodes]
    shown_ids = {item[0] for item in shown}

    return TreeView(
        root_id=root_id,
        root_label=_label(root_id, layout.people),
        generations=layout.generations,
        band_floor=policy.tree_band_floor,
        nodes=tuple(_node(item[0], item[1:], drawn, caveats, layout.people) for item in shown),
        links=tuple(
            link for link in drawn if link.child_id in shown_ids and link.parent_id in shown_ids
        ),
        unproven=tuple(
            _unproven_link(gap, layout.people, layout.evidence_ids)
            for gap in projection.unshown
            if gap.child_id in shown_ids or gap.parent_id in shown_ids
        ),
        truncated=len(walk) > layout.max_nodes,
        omitted_nodes=len(walk) - min(len(walk), layout.max_nodes),
        discovered_nodes=len(walk),
        retired_endpoints=tuple(sorted(layout.retired_endpoints)),
    )


def _drawn_links(
    projection: TreeProjection,
    evidence_ids: Mapping[str, tuple[str, ...]] | None,
) -> list[TreeLink]:
    """One drawn line per qualifying projected parent, in projection's own child-first order."""
    return [
        TreeLink(
            child_id=parent.child_id,
            parent_id=parent.parent_id,
            slot=parent.slot,
            band=parent.band,
            score=parent.score,
            evidence_ids=_evidence_ids(parent.claim_ids, evidence_ids),
            claim_ids=parent.claim_ids,
            conflict_reasons=parent.conflict_reasons,
            dashed=False,
        )
        for parent_set in projection.parent_sets
        for parent in parent_set.parents
    ]


def _dashed_link(gap: UnshownLink, evidence_ids: Mapping[str, tuple[str, ...]] | None) -> TreeLink:
    """A gap link rendered as an edge, on request: dashed, and never carrying a band it lacks.

    `slot` stays unknown. Projection already refused to place this candidate; guessing a position
    to make the drawing tidier would put back the assumption the gap report exists to expose. The
    conflict reasons travel with the gap, so two weak rival mothers still read as a contest rather
    than as two unrelated dotted lines (SPEC §4, §14 item 3).
    """
    return TreeLink(
        child_id=gap.child_id,
        parent_id=gap.parent_id,
        slot=ParentSlot.UNKNOWN,
        band=gap.band,
        score=gap.score,
        evidence_ids=_evidence_ids(gap.claim_ids, evidence_ids),
        claim_ids=gap.claim_ids,
        conflict_reasons=gap.conflict_reasons,
        dashed=True,
    )


def _adjacency(links: Iterable[TreeLink]) -> dict[str, list[tuple[str, int, int]]]:
    """Neighbours of each person, tagged with the step they represent: a parent is up, a child down.

    A sibling is only ever reached through the shared parent, so direction has to travel with the
    edge; a plain undirected set would make a sibling read as an ancestor.
    """
    adjacency: dict[str, list[tuple[str, int, int]]] = defaultdict(list)
    for link in links:
        adjacency[link.child_id].append((link.parent_id, 1, 0))
        adjacency[link.parent_id].append((link.child_id, 0, 1))
    return adjacency


def _breadth_first_walk(
    root_id: str, adjacency: Mapping[str, list[tuple[str, int, int]]]
) -> tuple[tuple[str, int, int, str], ...]:
    """Everyone connected to the root, nearest first, carrying (up, down, branch direction).

    Neighbours are visited in person-id order. That single sort is the determinism: without it the
    node order follows whatever row sequence the query returned, and two runs of the same tree
    would disagree. A person reachable by two equal-length routes is placed by whichever route the
    sorted traversal reached first -- stable for a given set of edges, and stated in the label as
    measured rather than as a genealogical claim.
    """
    walk: list[tuple[str, int, int, str]] = [(root_id, 0, 0, "root")]
    seen = {root_id}
    queue: deque[tuple[str, int, int, str]] = deque([(root_id, 0, 0, "root")])
    while queue:
        current, up, down, origin_dir = queue.popleft()
        for neighbour, step_up, step_down in sorted(
            adjacency.get(current, ()), key=lambda item: item[0]
        ):
            if neighbour in seen:
                continue
            seen.add(neighbour)
            step_dir = "up" if step_up > 0 else "down"
            branch_dir = step_dir if current == root_id else origin_dir
            entry = (neighbour, up + step_up, down + step_down, branch_dir)
            walk.append(entry)
            queue.append(entry)
    return tuple(walk)


def _node(
    person_id: str,
    position: tuple[int, int, str],
    links: tuple[TreeLink, ...],
    caveats: Mapping[str, str],
    people: Mapping[str, Person],
) -> TreeNode:
    """One tree node: where it sits, how it relates to the root, and which lines attach it."""
    up, down, branch_dir = position
    own_parentage = tuple(
        sorted(
            (link for link in links if link.child_id == person_id),
            key=lambda link: link.parent_id,
        )
    )
    # A person is also caught up in a conflict when they are the contested parent of someone in the
    # tree: the disagreement is about them as much as about the child.
    contested_elsewhere = any(link.contested for link in links if link.parent_id == person_id)
    return TreeNode(
        person_id=person_id,
        label=_label(person_id, people),
        generation=up - down,
        relation=_relation_name(up, down, branch_dir),
        birth_year=_year(people, person_id, "birth_year"),
        death_year=_year(people, person_id, "death_year"),
        links=own_parentage,
        caveat=caveats.get(person_id, ""),
        contested=any(link.contested for link in own_parentage) or contested_elsewhere,
    )


def _relation_name(up: int, down: int, branch_dir: str = "up") -> str:
    """Label a path. Past two generations the label states what was measured."""
    if (up, down) == (0, 0):
        return "self"
    if branch_dir == "down":
        reached_by_marriage = _DOWN_RELATIONS.get((up, down))
        if reached_by_marriage is not None:
            return reached_by_marriage
    named = _RELATIONS.get((up, down))
    if named is not None:
        return named
    if down == 0:
        return f"ancestor ({up} generations up)"
    if up == 0:
        return f"descendant ({down} generations down)"
    return f"collateral relative ({up} up, {down} down)"


def _label(person_id: str, people: Mapping[str, Person]) -> str:
    """The name as written, or the bare id when no record was supplied.

    Falling back to the id rather than an empty string is deliberate: a blank name reads as a
    person who does not exist, which is a lie, and the id is at least checkable.
    """
    person = people.get(person_id)
    return person.display_name if person is not None else person_id


def _year(people: Mapping[str, Person], person_id: str, field: str) -> int | None:
    person = people.get(person_id)
    return None if person is None else getattr(person, field)


def _evidence_ids(
    claim_ids: Iterable[str], evidence_ids: Mapping[str, tuple[str, ...]] | None
) -> tuple[str, ...]:
    """The distinct live extracts behind a set of claims -- not the number of claims.

    Two conclusions citing one document are one witness, which is how SPEC §5's gate counts them;
    adding claims instead would inflate the edge.
    """
    if evidence_ids is None:
        return ()
    return tuple(sorted({e for claim_id in claim_ids for e in evidence_ids.get(claim_id, ())}))


def _unproven_link(
    gap: UnshownLink,
    people: Mapping[str, Person],
    evidence_ids: Mapping[str, tuple[str, ...]] | None,
) -> UnprovenLink:
    """A gap, labelled: the panel has to say *who* is not supported, not just that something is."""
    return UnprovenLink(
        child_id=gap.child_id,
        child_label=_label(gap.child_id, people),
        parent_id=gap.parent_id,
        parent_label=_label(gap.parent_id, people),
        band=gap.band,
        score=gap.score,
        reason_code=gap.reason_code.value,
        detail=gap.detail,
        evidence_ids=_evidence_ids(gap.claim_ids, evidence_ids),
        claim_ids=gap.claim_ids,
        conflict_reasons=gap.conflict_reasons,
    )


__all__ = [
    "DEFAULT_TREE_GENERATIONS",
    "MAX_TREE_GENERATIONS",
    "MAX_TREE_NODES",
    "TreeLayout",
    "TreeLink",
    "TreeNode",
    "TreeView",
    "UnprovenLink",
    "build_tree_view",
]

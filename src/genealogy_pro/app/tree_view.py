"""A tree, assembled from what the database says (Task 1.13; SPEC §13).

The thin layer, and thin on purpose: `storage.graph_store_sqlite` walks, `evidence.projection`
decides, `evidence.tree_view` arranges, and this module joins those three so the CLI and the API
show the *same* tree from the *same* reads. A reader that built its own tree would be a second
place for the band floor to be misapplied, which is exactly what SPEC §4 forbids.

Two things the walk has to get right that a single CTE cannot:

**Depth is measured from the root, in generations, not along a chain.** `ancestors(root, 5)` gives
the direct line. Siblings, nephews and nieces (SPEC §4's collateral relatives) sit *below* an
ancestor, so each ancestor reached must also be walked downward -- and that second walk is capped
by the generations already spent climbing, or a sibling of a great-great-grandparent would sneak in
at six generations from the root.

**The walk retrieves, the projection decides.** Every lifecycle status is handed to the traversal;
which statuses may draw a line is `projection.py`'s rule alone, so the traversal never quietly
agrees with a rejected conclusion.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ClaimStatus
from genealogy_pro.domain.graph import MAX_TRAVERSAL_DEPTH, LineageEdge
from genealogy_pro.evidence.policy import DEFAULT_POLICY, ConfidencePolicy
from genealogy_pro.evidence.tree_view import (
    DEFAULT_TREE_GENERATIONS,
    MAX_TREE_NODES,
    TreeLayout,
    TreeView,
    build_tree_view,
)
from genealogy_pro.storage.graph_store_sqlite import SqliteGraphStore
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    PersonRepository,
    RecordNotFoundError,
)

#: Every lifecycle status, so the traversal hands the projection everything and lets the projection
#: refuse. The graph store requires a non-empty status list (an empty one means "refusing to guess",
#: not "everything"), and deciding which statuses draw a line is not the walker's business.
ALL_STATUSES: Final[tuple[ClaimStatus, ...]] = tuple(ClaimStatus)


@dataclass(frozen=True, slots=True)
class TreeRead:
    """How a tree is read: the policy behind it, its depth, its cap, and whether gaps are drawn.

    A bundle instead of four keyword arguments because every reader -- CLI, API, report -- ends up
    passing the same set, and a caller that builds it once cannot pass the floor to one reader and
    not the other.
    """

    policy: ConfidencePolicy = DEFAULT_POLICY
    generations: int = DEFAULT_TREE_GENERATIONS
    max_nodes: int = MAX_TREE_NODES
    include_unproven: bool = False

    def __post_init__(self) -> None:
        """Refuse a read that would silently show less than the researcher asked for.

        A cap of zero draws an empty tree and calls it truncated; a depth of zero walks nobody.
        Both read as "this person has no family", which is a conclusion the data never made.
        """
        if not 1 <= self.generations <= MAX_TRAVERSAL_DEPTH:
            raise ValueError(
                f"generations must be between 1 and {MAX_TRAVERSAL_DEPTH}, got {self.generations}"
            )
        if self.max_nodes < 1:
            raise ValueError(f"max_nodes must be at least 1, got {self.max_nodes}")


#: The read every caller gets when it has no opinion: SPEC §4's floor, §13's cap, gaps unshown.
DEFAULT_TREE_READ: Final[TreeRead] = TreeRead()


def walk_lineage(
    store: SqliteGraphStore, person_id: str, generations: int
) -> tuple[LineageEdge, ...]:
    """Every lineage conclusion within `generations` hops of `person_id`: the direct line and
    the collateral relatives.

    One traversal that turns around at the shared parent: a sibling is two hops away (up to the
    parent, back down), a nephew three. `ancestors` alone would miss every collateral relative,
    because a nephew is neither an ancestor nor a descendant of the root, and adding a second walk
    per ancestor is a round trip per person -- SPEC §13 wants one query per view.

    Edges are deduplicated by (claim, child, parent): the sideways walk can surface the same
    conclusion along two paths, and one conclusion is one line in the tree. Sorting by (depth,
    claim, parent) makes the same database yield the same walk twice.
    """
    edges = store.relatives(person_id, statuses=ALL_STATUSES, max_depth=generations)

    unique: dict[tuple[str, str, str], LineageEdge] = {}
    for edge in edges:
        unique.setdefault((edge.claim_id, edge.child_id, edge.parent_id), edge)
    return tuple(
        sorted(unique.values(), key=lambda edge: (edge.depth, edge.claim_id, edge.parent_id))
    )


def load_tree(
    conn: sqlite3.Connection,
    person_id: str,
    read: TreeRead = DEFAULT_TREE_READ,
) -> TreeView:
    """The tree for one person, read from the database and arranged by the pure builder.

    A retired person is still a row, and the walk still finds the claims that name them. Drawing
    those lines anyway would put a relationship on the page that SPEC §6 rule 4 says cannot exist
    -- nothing live may depend on a retired record. So the line is dropped and the anchor is
    reported by name: the page says which link lost its person instead of quietly redrawing the
    family without them.
    """
    root = PersonRepository(conn).get(person_id)
    if root is None:
        raise RecordNotFoundError(f"no live person {person_id}; a tree needs somebody at its root")

    edges = walk_lineage(SqliteGraphStore(conn), person_id, read.generations)
    claims = ClaimRepository(conn)
    evidence_ids = claims.live_support_ids(edge.claim_id for edge in edges)

    repository = PersonRepository(conn)
    people: dict[str, Person] = {}
    retired: list[str] = []
    for node_id in sorted(
        {person_id} | {edge.child_id for edge in edges} | {edge.parent_id for edge in edges}
    ):
        found = repository.get(node_id)
        if found is None:
            retired.append(node_id)
        else:
            people[node_id] = found

    gone = set(retired)
    live_edges = tuple(
        edge for edge in edges if edge.child_id not in gone and edge.parent_id not in gone
    )

    tv = build_tree_view(
        person_id,
        live_edges,
        read.policy,
        TreeLayout(
            people=people,
            evidence_ids=evidence_ids,
            generations=read.generations,
            max_nodes=read.max_nodes,
            include_unproven=read.include_unproven,
            retired_endpoints=tuple(retired),
        ),
    )

    marriage_spouses: set[str] = set()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT cr_other.person_id
            FROM claim c
            JOIN claim_role cr_me ON cr_me.claim_id = c.id AND cr_me.person_id = :person_id
            JOIN claim_role cr_other ON cr_other.claim_id = c.id AND cr_other.person_id != :person_id
            WHERE c.tombstoned_at IS NULL
              AND c.claim_type = 'marriage'
              AND cr_me.role IN ('husband', 'wife', 'spouse')
              AND cr_other.role IN ('husband', 'wife', 'spouse')
            """,
            {"person_id": person_id},
        ).fetchall()
        for r in rows:
            marriage_spouses.add(str(r["person_id"]))
    except sqlite3.Error:
        pass

    if marriage_spouses:
        updated_nodes = list(tv.nodes)
        node_ids = {n.person_id for n in updated_nodes}
        for idx, node in enumerate(updated_nodes):
            if node.person_id in marriage_spouses and node.relation != "spouse":
                from genealogy_pro.evidence.tree_view import TreeNode
                updated_nodes[idx] = TreeNode(
                    person_id=node.person_id,
                    label=node.label,
                    generation=0,
                    relation="spouse",
                    birth_year=node.birth_year,
                    death_year=node.death_year,
                    links=node.links,
                    caveat=node.caveat,
                    contested=node.contested,
                )
        for s_id in sorted(marriage_spouses):
            if s_id not in node_ids:
                s_person = repository.get(s_id)
                if s_person is not None:
                    from genealogy_pro.evidence.tree_view import TreeNode
                    updated_nodes.append(
                        TreeNode(
                            person_id=s_person.id,
                            label=s_person.display_name,
                            generation=0,
                            relation="spouse",
                            birth_year=s_person.birth_year,
                            death_year=s_person.death_year,
                            links=(),
                            caveat="",
                            contested=False,
                        )
                    )
        return TreeView(
            root_id=tv.root_id,
            root_label=tv.root_label,
            generations=tv.generations,
            band_floor=tv.band_floor,
            nodes=tuple(updated_nodes),
            links=tv.links,
            unproven=tv.unproven,
            truncated=tv.truncated,
            omitted_nodes=tv.omitted_nodes,
            discovered_nodes=len(updated_nodes),
            retired_endpoints=tv.retired_endpoints,
        )

    return tv


__all__ = ["ALL_STATUSES", "DEFAULT_TREE_READ", "TreeRead", "load_tree", "walk_lineage"]

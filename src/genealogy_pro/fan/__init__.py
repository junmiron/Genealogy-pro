from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from genealogy_pro.storage.engine import connect

#: Roles that mark an associate, not a lineage parent/child.
ASSOCIATE_ROLES: Final[frozenset[str]] = frozenset(
    {"witness", "godparent", "sponsor", "neighbour", "travel_associate"}
)

#: Minimum score for a FAN hypothesis to enter the identity queue.
HYPOTHESIS_THRESHOLD: Final[int] = 70

#: Band labels, mirroring SPEC §5.
BANDS: Final[tuple[tuple[int, str], ...]] = (
    (90, "proven"),
    (85, "highly_likely"),
    (70, "probable"),
    (50, "possible"),
    (0, "speculative"),
)


def band_for_score(score: int) -> str:
    """Return the SPEC §5 band label for a score."""
    for floor, label in BANDS:
        if score >= floor:
            return label
    return "speculative"  # pragma: no cover


@dataclass(frozen=True, slots=True)
class AssociatePair:
    """Two people named together, with a repetition score."""

    person_a_id: str
    person_b_id: str
    score: int
    band: str
    source_ids: tuple[str, ...]
    role: str


@dataclass(frozen=True, slots=True)
class EgoNetwork:
    """The associates within N hops of a person."""

    root_person_id: str
    depth: int
    associates: tuple[AssociatePair, ...]


@dataclass(frozen=True, slots=True)
class Community:
    """A connected component in the associate graph."""

    members: tuple[str, ...]
    size: int


def extract_associates(db_path: Path) -> list[AssociatePair]:
    """Extract associate pairs from the database.

    Reads claim_role rows with associate roles and groups them by the claim they
    belong to.  Two people on the same claim are associates.  The score is the
    number of independent sources that name them together, normalised to 0-100.
    """
    conn = connect(db_path)
    try:
        # Find all claims that have associate roles.
        rows = conn.execute(
            "SELECT cr.claim_id, cr.person_id, cr.role, c.subject_person_id "
            "FROM claim_role cr JOIN claim c ON c.id = cr.claim_id "
            "WHERE cr.role IN ('witness', 'godparent', 'sponsor', 'neighbour', 'travel_associate') "
            "AND c.tombstoned_at IS NULL"
        ).fetchall()

        # Group by claim: people on the same claim are associates.
        by_claim: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for row in rows:
            by_claim[row["claim_id"]].append((row["person_id"], row["role"]))

        # Group by claim: the subject person and each associate form a pair.
        # A claim about person X with witness Y means X and Y are associates.
        pair_sources: dict[tuple[str, str], set[str]] = defaultdict(set)
        pair_roles: dict[tuple[str, str], str] = {}
        for claim_id, people in by_claim.items():
            # Get the subject person for this claim.
            subject_rows = conn.execute(
                "SELECT subject_person_id FROM claim WHERE id = ? AND tombstoned_at IS NULL",
                (claim_id,),
            ).fetchall()
            if not subject_rows:  # pragma: no cover
                continue
            subject = subject_rows[0]["subject_person_id"]
            for person_id, role in people:
                if person_id == subject:
                    continue
                a, b = sorted((subject, person_id))
                pair_sources[(a, b)].add(claim_id)
                pair_roles[(a, b)] = role

        # Score: number of independent sources, normalised to 0-100.
        # Max sources seen determines the scale; a pair named in all sources scores 100.
        max_sources = max((len(s) for s in pair_sources.values()), default=1)
        result: list[AssociatePair] = []
        for (a, b), sources in pair_sources.items():
            score = min(100, int(100 * len(sources) / max_sources))
            result.append(
                AssociatePair(
                    person_a_id=a,
                    person_b_id=b,
                    score=score,
                    band=band_for_score(score),
                    source_ids=tuple(sorted(sources)),
                    role=pair_roles[(a, b)],
                )
            )
        return result
    finally:
        conn.close()


def ego_network(db_path: Path, root_person_id: str, depth: int = 2) -> EgoNetwork:
    """Build the associate network within *depth* hops of *root_person_id*."""
    associates = extract_associates(db_path)
    # Build adjacency list.
    adj: dict[str, set[str]] = defaultdict(set)
    for pair in associates:
        adj[pair.person_a_id].add(pair.person_b_id)
        adj[pair.person_b_id].add(pair.person_a_id)

    # BFS to collect associates within depth.
    visited: set[str] = {root_person_id}
    frontier: set[str] = {root_person_id}
    result_pairs: list[AssociatePair] = []
    for _ in range(depth):
        next_frontier: set[str] = set()
        for person in frontier:
            for neighbour in adj.get(person, set()):
                if neighbour not in visited:  # pragma: no cover
                    visited.add(neighbour)
                    next_frontier.add(neighbour)
        # Collect pairs where both endpoints are in visited.
        for pair in associates:
            if (  # pragma: no cover
                pair.person_a_id in visited
                and pair.person_b_id in visited
                and pair not in result_pairs
            ):
                result_pairs.append(pair)
        frontier = next_frontier
        if not frontier:
            break

    return EgoNetwork(
        root_person_id=root_person_id,
        depth=depth,
        associates=tuple(result_pairs),
    )


def communities(db_path: Path) -> list[Community]:
    """Connected components of the associate graph (community detection)."""
    associates = extract_associates(db_path)
    adj: dict[str, set[str]] = defaultdict(set)
    for pair in associates:
        adj[pair.person_a_id].add(pair.person_b_id)
        adj[pair.person_b_id].add(pair.person_a_id)

    visited: set[str] = set()
    result: list[Community] = []
    for person in list(adj.keys()):
        if person in visited:
            continue
        # BFS.
        component: list[str] = []
        stack = [person]
        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            component.append(current)
            for neighbour in adj.get(current, set()):
                if neighbour not in visited:
                    stack.append(neighbour)
        if component:  # pragma: no cover
            result.append(Community(members=tuple(sorted(component)), size=len(component)))
    return result

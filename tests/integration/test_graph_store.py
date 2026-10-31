"""Traversal and explainability over SQLite (Task 0.8).

Three things are proven here that a unit test of SQL cannot, because they only exist once real rows
are walked:

**A cycle cannot hang the application.** Claim data can assert that A descends from B and B from
A -- two GEDCOM imports pointing the other way are enough. Traversal must return an answer; it must
never spin.

**Competing hypotheses survive traversal.** Two claims naming different mothers for one child must
both come back (SPEC §4). An adapter that quietly preferred the higher-scored or most recent one
would draw a tidy tree and destroy the research question at the same time.

**Independence is counted in originals, not websites.** The explanation path collapses two copies of
one register page onto their shared root, and it must agree with `ClaimRepository.proof_check` about
how many witnesses there are -- if those two disagreed, the UI would show one number while the gate
that decides "proven" used another.

Role edges are inserted with raw SQL because no repository writes them yet: the GEDCOM importer and
the manual-entry path arrive in M1. Everything else goes through the repositories, so the provenance
trail under these fixtures is real.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import Claim, Evidence, Person, Source
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ConfidenceBand,
    EvidenceType,
    LineageRole,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.graph import MAX_TRAVERSAL_DEPTH, GraphStore, LineageEdge
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.domain.scoring import ComponentScores
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.graph_store_sqlite import SqliteGraphStore
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    CitationAssertion,
    ClaimRepository,
    EvidenceRepository,
    PersonRepository,
    RepositoryError,
    SourceRepository,
)

MOMENT = datetime(2026, 10, 24, 9, 30, tzinfo=UTC)
ALL_STATUSES = (ClaimStatus.HYPOTHESIS, ClaimStatus.PROVEN, ClaimStatus.REJECTED)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "graph.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def store(db: sqlite3.Connection) -> SqliteGraphStore:
    return SqliteGraphStore(db)


class Seeder:
    """Builds records through the repositories so the provenance log under these tests is real."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.provider_id = new_id(IdPrefix.PROVIDER)
        conn.execute(
            "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
            (self.provider_id, "MyHeritage", str(ProviderKind.TREES), MOMENT.isoformat()),
        )

    def person(self, name: str) -> str:
        person_id = new_id(IdPrefix.PERSON)
        PersonRepository(self.conn).create(
            Person(id=person_id, normalized_name=name), reason="fixture"
        )
        return person_id

    def source(self, title: str = "Bautismos, San Bartolomeu, libro 12") -> str:
        source_id = new_id(IdPrefix.SOURCE)
        SourceRepository(self.conn).create(
            Source(
                id=source_id,
                provider_id=self.provider_id,
                title=title,
                citation="AHCA, Parroquial de San Bartolomeu de Rosais, libro 12, f.47v",
                retrieved_at=MOMENT,
                tier=SourceTier.PRIMARY,
            ),
            reason="fixture",
        )
        return source_id

    def extract(
        self,
        source_id: str,
        text: str = "Xoan, fillo de Xoan e de Maria Seoane",
        segments: tuple[str, ...] = (),
    ) -> str:
        evidence_id = new_id(IdPrefix.EVIDENCE)
        EvidenceRepository(self.conn).create(
            Evidence(
                id=evidence_id,
                source_id=source_id,
                evidence_type=EvidenceType.PARENT_RELATIONSHIP,
                extracted_text=text,
                created_at=MOMENT,
                confidence=91,
                transcript_segment_ids=segments,
            ),
            reason="fixture",
        )
        return evidence_id

    def role_edges(
        self,
        claim_id: str,
        child: str,
        parents: tuple[str, ...],
        parent_roles: tuple[LineageRole, ...] | None = None,
    ) -> None:
        """The claim's role rows. `parent_roles` states each parent's position (HUSB/WIFE); absent
        it, every parent is plain parenthood -- what a record says when it gives no positions."""
        roles = (
            parent_roles if parent_roles is not None else tuple(LineageRole.PARENT for _ in parents)
        )
        rows = [(child, str(LineageRole.CHILD))] + [
            (parent, str(role)) for parent, role in zip(parents, roles, strict=True)
        ]
        self.conn.executemany(
            "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)",
            [(claim_id, person_id, role) for person_id, role in rows],
        )

    def lineage_claim(
        self,
        child: str,
        parents: tuple[str, ...],
        status: ClaimStatus = ClaimStatus.HYPOTHESIS,
        parent_roles: tuple[LineageRole, ...] | None = None,
    ) -> str:
        """A parent-child conclusion with its role edges and one supporting extract."""
        claim_id = new_id(IdPrefix.CLAIM)
        claim = Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=status,
        )
        ClaimRepository(self.conn).create(claim, [self.extract(self.source())], reason="fixture")
        self.role_edges(claim_id, child, parents, parent_roles)
        return claim_id


@pytest.fixture
def seeder(db: sqlite3.Connection) -> Seeder:
    return Seeder(db)


@dataclass(frozen=True, slots=True)
class Family:
    """Xoán + Maria → Ramón; Ramón + Rosa → Aurora; Aurora + Carlos → Belén (Buenos Aires)."""

    xoa: str
    maria: str
    ramon: str
    rosa: str
    aurora: str
    carlos: str
    belen: str
    claim_ramon: str
    claim_aurora: str
    claim_belen: str


def build_family(seeder: Seeder) -> Family:
    xoa = seeder.person("Outeiro, Xoán")
    maria = seeder.person("Seoane, Maria")
    ramon = seeder.person("Outeiro, Ramón")
    rosa = seeder.person("Fandiño, Rosa")
    aurora = seeder.person("Outeiro, Aurora")
    carlos = seeder.person("Mendez, Carlos")
    belen = seeder.person("Mendez Outeiro, Belén")
    return Family(
        xoa=xoa,
        maria=maria,
        ramon=ramon,
        rosa=rosa,
        aurora=aurora,
        carlos=carlos,
        belen=belen,
        claim_ramon=seeder.lineage_claim(ramon, (xoa, maria)),
        claim_aurora=seeder.lineage_claim(aurora, (ramon, rosa)),
        claim_belen=seeder.lineage_claim(belen, (aurora, carlos)),
    )


def edge_pairs(edges: tuple[LineageEdge, ...]) -> set[tuple[int, str, str]]:
    """(depth, child, parent) triples -- the shape an ancestor report actually prints."""
    return {(edge.depth, edge.child_id, edge.parent_id) for edge in edges}


# ------------------------------------------------------------------ the port itself


def test_store_satisfies_the_graphstore_port(store: SqliteGraphStore) -> None:
    assert isinstance(store, GraphStore)


# ------------------------------------------------------------------ ancestors and descendants


def test_ancestors_return_every_generation_with_the_claim_asserting_it(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    family = build_family(seeder)

    edges = store.ancestors(family.belen, statuses=ALL_STATUSES, max_depth=3)

    assert edge_pairs(edges) == {
        (1, family.belen, family.aurora),
        (1, family.belen, family.carlos),
        (2, family.aurora, family.ramon),
        (2, family.aurora, family.rosa),
        (3, family.ramon, family.xoa),
        (3, family.ramon, family.maria),
    }
    assert {edge.status for edge in edges} == {ClaimStatus.HYPOTHESIS}
    assert len({edge.claim_id for edge in edges}) == 3


def test_depth_cap_truncates_the_walk_without_error(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    family = build_family(seeder)

    one = store.ancestors(family.belen, statuses=ALL_STATUSES, max_depth=1)
    two = store.ancestors(family.belen, statuses=ALL_STATUSES, max_depth=2)

    assert edge_pairs(one) == {
        (1, family.belen, family.aurora),
        (1, family.belen, family.carlos),
    }
    assert len(two) == 4
    assert all(edge.depth <= 2 for edge in two)


def test_walk_at_the_ceiling_reaches_every_generation(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """The cap is a limit, not a shorter default: a pedigree that deep comes back complete."""
    chain = [seeder.person(f"Ancestro {index}") for index in range(MAX_TRAVERSAL_DEPTH + 1)]
    for child, parent in zip(chain[1:], chain[:-1], strict=False):
        seeder.lineage_claim(child, (parent,))

    edges = store.ancestors(chain[-1], statuses=ALL_STATUSES, max_depth=MAX_TRAVERSAL_DEPTH)

    assert len(edges) == MAX_TRAVERSAL_DEPTH
    assert {edge.depth for edge in edges} == set(range(1, MAX_TRAVERSAL_DEPTH + 1))


def test_max_depth_above_the_ceiling_is_refused(seeder: Seeder, store: SqliteGraphStore) -> None:
    person = seeder.person("Outeiro, Xoán")

    with pytest.raises(ValueError, match=str(MAX_TRAVERSAL_DEPTH)):
        store.ancestors(person, statuses=ALL_STATUSES, max_depth=MAX_TRAVERSAL_DEPTH + 1)


def test_max_depth_below_one_is_refused(store: SqliteGraphStore) -> None:
    with pytest.raises(ValueError, match="max_depth"):
        store.ancestors(new_id(IdPrefix.PERSON), statuses=ALL_STATUSES, max_depth=0)


def test_empty_statuses_is_refused_rather_than_read_as_nothing(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """`statuses=()` would mean "no conclusion draws any edge"; nobody means that by accident."""
    person = seeder.person("Outeiro, Xoán")

    with pytest.raises(ValueError, match="at least one ClaimStatus"):
        store.ancestors(person, statuses=(), max_depth=5)


def test_parents_of_and_children_of_are_exactly_one_generation(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    family = build_family(seeder)

    parents = store.parents_of(family.belen, statuses=ALL_STATUSES)
    children = store.children_of(family.ramon, statuses=ALL_STATUSES)

    assert edge_pairs(parents) == {
        (1, family.belen, family.aurora),
        (1, family.belen, family.carlos),
    }
    assert edge_pairs(children) == {(1, family.aurora, family.ramon)}


def test_descendants_orient_the_child_and_parent_ends_correctly(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """One claim row is read upward and downward; only the direction decides which end is which."""
    family = build_family(seeder)

    edges = store.descendants(family.xoa, statuses=ALL_STATUSES, max_depth=3)

    assert edge_pairs(edges) == {
        (1, family.ramon, family.xoa),
        (2, family.aurora, family.ramon),
        (3, family.belen, family.aurora),
    }


def test_traversals_are_reproducible(seeder: Seeder, store: SqliteGraphStore) -> None:
    family = build_family(seeder)

    first = store.ancestors(family.belen, statuses=ALL_STATUSES, max_depth=5)
    second = store.ancestors(family.belen, statuses=ALL_STATUSES, max_depth=5)

    assert first == second
    assert [edge.depth for edge in first] == sorted(edge.depth for edge in first)


def test_a_person_with_no_claims_has_an_empty_lineage(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    lonely = seeder.person("Descoñecido, quen sexa")

    assert store.ancestors(lonely, statuses=ALL_STATUSES, max_depth=5) == ()
    assert store.descendants(lonely, statuses=ALL_STATUSES, max_depth=5) == ()


# ------------------------------------------------------------------ competing hypotheses (SPEC §4)


# ------------------------------------------------------------------ the sideways walk


def test_the_sideways_walk_reaches_a_sibling_no_directed_walk_finds(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """Siblings, uncles and nephews live between two directed walks.

    Xosé and Ramón are brothers. Climbing from Aurora reaches Ramón and then the grandparents, but
    never the uncle; descending from Aurora reaches nobody. Only a walk that turns around at the
    shared parent finds him, and a tree that lost every collateral relative would be a family tree
    with the family taken out of it.
    """
    grandfather = seeder.person("Outeiro, Xoán")
    grandmother = seeder.person("Seoane, Maria")
    ramon = seeder.person("Outeiro, Ramón")
    uncle = seeder.person("Outeiro, Xosé")
    rosa = seeder.person("Fandiño, Rosa")
    aurora = seeder.person("Outeiro, Aurora")
    seeder.lineage_claim(ramon, (grandfather, grandmother))
    seeder.lineage_claim(uncle, (grandfather, grandmother))
    seeder.lineage_claim(aurora, (ramon, rosa))

    edges = store.relatives(aurora, statuses=ALL_STATUSES, max_depth=3)
    up = store.ancestors(aurora, statuses=ALL_STATUSES, max_depth=3)
    down = store.descendants(aurora, statuses=ALL_STATUSES, max_depth=3)

    assert (3, uncle, grandfather) in edge_pairs(edges)
    assert uncle not in {edge.parent_id for edge in up}
    assert uncle not in {edge.child_id for edge in down}
    assert not any(edge.child_id == uncle for edge in edges if edge.depth < 3)


def test_the_sideways_walk_stops_where_the_caller_asked(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    family = build_family(seeder)

    one_hop = store.relatives(family.aurora, statuses=ALL_STATUSES, max_depth=1)
    two_hops = store.relatives(family.aurora, statuses=ALL_STATUSES, max_depth=2)

    assert edge_pairs(one_hop) == {
        (1, family.aurora, family.ramon),
        (1, family.aurora, family.rosa),
        (1, family.belen, family.aurora),
    }
    assert all(edge.depth <= 2 for edge in two_hops)
    assert (2, family.ramon, family.xoa) in edge_pairs(two_hops)
    assert (2, family.ramon, family.maria) in edge_pairs(two_hops)


def test_the_sideways_walk_never_invents_a_link_between_two_parents(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """One record names a child, a mother and a father. Stepping from the mother must not make the
    father her child: the join only crosses between a child end and a parent end."""
    child = seeder.person("Outeiro, Aurora")
    mother = seeder.person("Seoane, Maria")
    father = seeder.person("Outeiro, Jacinto")
    claim_id = seeder.lineage_claim(
        child, (mother, father), parent_roles=(LineageRole.MOTHER, LineageRole.FATHER)
    )

    edges = store.relatives(mother, statuses=ALL_STATUSES, max_depth=2)
    pairs = {(edge.child_id, edge.parent_id) for edge in edges}

    assert pairs == {(child, mother), (child, father)}
    assert {edge.claim_id for edge in edges} == {claim_id}


def test_the_sideways_walk_reports_a_stated_position_on_its_own_side(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """Reaching a child from a parent still carries what the record called that parent."""
    child = seeder.person("Outeiro, Aurora")
    mother = seeder.person("Seoane, Maria")
    seeder.lineage_claim(child, (mother,), parent_roles=(LineageRole.MOTHER,))

    edges = store.relatives(mother, statuses=ALL_STATUSES, max_depth=1)

    assert len(edges) == 1
    assert edges[0].child_id == child
    assert edges[0].parent_id == mother
    assert edges[0].role is LineageRole.MOTHER


def test_the_sideways_walk_honours_the_status_filter(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    seeder.lineage_claim(seeder.person("Outeiro, Xoán"), (seeder.person("Outeiro, Xosé"),))
    uncle = seeder.person("Outeiro, Xosé")
    grandfather = seeder.person("Outeiro, Xoán")
    seeder.lineage_claim(grandfather, (uncle,), status=ClaimStatus.REJECTED)

    asked = store.relatives(grandfather, statuses=(ClaimStatus.REJECTED,), max_depth=1)
    not_asked = store.relatives(grandfather, statuses=(ClaimStatus.HYPOTHESIS,), max_depth=1)

    assert edge_pairs(asked) == {(1, grandfather, uncle)}
    assert edge_pairs(not_asked) == set()


def test_the_sideways_walk_terminates_on_cyclic_claim_data(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """A descends from B and B descends from A: the walk stops rather than hanging."""
    first = seeder.person("First, Person")
    second = seeder.person("Second, Person")
    seeder.lineage_claim(first, (second,))
    seeder.lineage_claim(second, (first,))

    edges = store.relatives(first, statuses=ALL_STATUSES, max_depth=5)

    assert len(edges) == 2
    assert {edge.depth for edge in edges} == {1}


def test_the_sideways_walk_is_reproducible(seeder: Seeder, store: SqliteGraphStore) -> None:
    family = build_family(seeder)

    assert store.relatives(family.aurora, statuses=ALL_STATUSES, max_depth=4) == store.relatives(
        family.aurora, statuses=ALL_STATUSES, max_depth=4
    )


def test_the_sideways_walk_refuses_the_same_bad_requests_as_the_directed_ones(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    person = seeder.person("Outeiro, Xoán")

    with pytest.raises(ValueError, match="statuses"):
        store.relatives(person, statuses=(), max_depth=3)
    with pytest.raises(ValueError, match="max_depth"):
        store.relatives(person, statuses=ALL_STATUSES, max_depth=0)
    with pytest.raises(ValueError, match=str(MAX_TRAVERSAL_DEPTH)):
        store.relatives(person, statuses=ALL_STATUSES, max_depth=MAX_TRAVERSAL_DEPTH + 1)


def test_competing_parents_both_survive_traversal(seeder: Seeder, store: SqliteGraphStore) -> None:
    """Two claims name two different mothers for Ramón; traversal must not pick a winner."""
    family = build_family(seeder)
    second_mother = seeder.person("Oliveira, Antonia")

    seeder.lineage_claim(family.ramon, (family.xoa, second_mother))

    parents = store.parents_of(family.ramon, statuses=ALL_STATUSES)

    assert {edge.parent_id for edge in parents} == {family.xoa, family.maria, second_mother}
    assert len({edge.claim_id for edge in parents}) == 2


def test_status_filter_prunes_the_walk(seeder: Seeder, store: SqliteGraphStore) -> None:
    """Asking only for proven conclusions stops the walk where the evidence stops being proven."""
    child = seeder.person("Mendez Outeiro, Belén")
    aurora = seeder.person("Outeiro, Aurora")
    carlos = seeder.person("Mendez, Carlos")
    ramon = seeder.person("Outeiro, Ramón")
    rosa = seeder.person("Fandiño, Rosa")

    seeder.lineage_claim(child, (aurora, carlos), status=ClaimStatus.PROVEN)
    seeder.lineage_claim(aurora, (ramon, rosa), status=ClaimStatus.HYPOTHESIS)

    proven_only = store.ancestors(child, statuses=(ClaimStatus.PROVEN,), max_depth=5)
    everything = store.ancestors(child, statuses=ALL_STATUSES, max_depth=5)

    assert edge_pairs(proven_only) == {(1, child, aurora), (1, child, carlos)}
    assert len(everything) == 4


def test_rejected_conclusion_is_excluded_when_not_asked_for(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    child = seeder.person("Outeiro, Aurora")
    father = seeder.person("Outeiro, Ramón")
    rejected_father = seeder.person("Fernandez, Xose")

    seeder.lineage_claim(child, (father,), status=ClaimStatus.PROVEN)
    seeder.lineage_claim(child, (rejected_father,), status=ClaimStatus.REJECTED)

    assert {e.parent_id for e in store.parents_of(child, statuses=(ClaimStatus.PROVEN,))} == {
        father
    }
    both = store.parents_of(child, statuses=(ClaimStatus.PROVEN, ClaimStatus.REJECTED))
    assert len(both) == 2


def test_retired_claim_stops_being_an_edge(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    family = build_family(seeder)

    ClaimRepository(db).tombstone(family.claim_aurora, reason="wrong generation")

    assert edge_pairs(store.ancestors(family.belen, statuses=ALL_STATUSES, max_depth=1)) == {
        (1, family.belen, family.aurora),
        (1, family.belen, family.carlos),
    }


def test_unknown_status_vocabulary_stops_the_walk_rather_than_vanishing(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    """SPEC §4 fail-closed: a status word from an older build must block, not silently prune.

    The contrast that matters is with `test_rejected_conclusion_is_excluded_when_not_asked_for`: a
    known word the caller did not ask for is dropped (that is policy), while an unknown word is not
    a policy decision at all -- it is corruption, and dropping it would lose a branch of somebody's
    family tree without saying so.
    """
    family = build_family(seeder)
    db.execute("UPDATE claim SET status = 'CERTAIN' WHERE id = ?", (family.claim_aurora,))

    with pytest.raises(RepositoryError, match="not in the ClaimStatus vocabulary"):
        store.ancestors(family.belen, statuses=ALL_STATUSES, max_depth=3)


def test_unknown_status_vocabulary_stops_the_explanation_too(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    family = build_family(seeder)
    db.execute("UPDATE claim SET status = 'CERTAIN' WHERE id = ?", (family.claim_belen,))

    with pytest.raises(RepositoryError, match="not in the ClaimStatus vocabulary"):
        store.explain_claim(family.claim_belen)


# ------------------------------------------------------------------ bad data must not hang or lie


def test_cyclic_claim_data_terminates_instead_of_spinning(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """One import says A descends from B and another says the reverse; the walk still returns."""
    first = seeder.person("Loop, Unha")
    second = seeder.person("Loop, Outra")
    seeder.lineage_claim(first, (second,))
    seeder.lineage_claim(second, (first,))

    upward = store.ancestors(first, statuses=ALL_STATUSES, max_depth=MAX_TRAVERSAL_DEPTH)
    downward = store.descendants(first, statuses=ALL_STATUSES, max_depth=MAX_TRAVERSAL_DEPTH)

    assert edge_pairs(upward) == {(1, first, second)}
    assert edge_pairs(downward) == {(1, second, first)}


def test_someone_recorded_as_their_own_parent_yields_no_edge(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    person = seeder.person("Loop, Self")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(seeder.conn).create(
        Claim(id=claim_id, claim_type=ClaimType.PARENT_CHILD, subject_person_id=person),
        [seeder.extract(seeder.source())],
        reason="fixture",
    )
    seeder.conn.executemany(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)",
        [(claim_id, person, str(role)) for role in (LineageRole.CHILD, LineageRole.PARENT)],
    )

    assert store.parents_of(person, statuses=ALL_STATUSES) == ()
    assert store.children_of(person, statuses=ALL_STATUSES) == ()


def test_roles_outside_the_lineage_vocabulary_are_ignored(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """A marriage claim links spouses; reading that as parenthood would invent lineage outright."""
    spouse = seeder.person("Fernandez, Xose")
    partner = seeder.person("Castro, Dolores")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(seeder.conn).create(
        Claim(id=claim_id, claim_type=ClaimType.MARRIAGE, subject_person_id=spouse),
        [seeder.extract(seeder.source())],
        reason="fixture",
    )
    seeder.conn.executemany(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)",
        [(claim_id, spouse, "husband"), (claim_id, partner, "wife")],
    )

    assert store.parents_of(spouse, statuses=ALL_STATUSES) == ()
    assert store.children_of(partner, statuses=ALL_STATUSES) == ()


# ------------------------------------------------------------------ stated positions (ADR-012)


def test_stated_positions_come_back_on_the_edges(seeder: Seeder, store: SqliteGraphStore) -> None:
    """HUSB/WIFE arrive as mother/father role rows; traversal must carry them, not flatten to
    plain `parent`."""
    father = seeder.person("Outeiro, Xoán")
    mother = seeder.person("Seoane, Maria")
    child = seeder.person("Outeiro, Ramón")
    seeder.lineage_claim(
        child, (father, mother), parent_roles=(LineageRole.FATHER, LineageRole.MOTHER)
    )

    edges = store.parents_of(child, statuses=ALL_STATUSES)

    by_parent = {edge.parent_id: edge for edge in edges}
    assert by_parent[father].role is LineageRole.FATHER
    assert by_parent[mother].role is LineageRole.MOTHER


def test_stated_positions_survive_a_multi_generation_walk(
    seeder: Seeder, store: SqliteGraphStore
) -> None:
    """Each hop re-reads the claim's own role rows; a stated position must not stop at generation
    one."""
    grandmother = seeder.person("Fandiño, Rosa")
    mother = seeder.person("Outeiro, Aurora")
    child = seeder.person("Mendez Outeiro, Belén")
    seeder.lineage_claim(mother, (grandmother,), parent_roles=(LineageRole.MOTHER,))
    seeder.lineage_claim(child, (mother,), parent_roles=(LineageRole.MOTHER,))

    edges = store.ancestors(child, statuses=ALL_STATUSES, max_depth=2)

    by_parent = {edge.parent_id: edge for edge in edges}
    assert by_parent[mother].role is LineageRole.MOTHER
    assert by_parent[grandmother].role is LineageRole.MOTHER
    assert by_parent[grandmother].depth == 2


def test_children_of_reads_from_a_stated_mother(seeder: Seeder, store: SqliteGraphStore) -> None:
    """The downward walk accepts every stated position at its origin end, not only plain parent."""
    mother = seeder.person("Seoane, Maria")
    child = seeder.person("Outeiro, Ramón")
    seeder.lineage_claim(child, (mother,), parent_roles=(LineageRole.MOTHER,))

    edges = store.children_of(mother, statuses=ALL_STATUSES)

    assert edge_pairs(edges) == {(1, child, mother)}


# ------------------------------------------------------------------ explainability (SPEC §13)


def test_explain_claim_returns_the_whole_chain_in_one_call(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    family = build_family(seeder)
    claim_id = new_id(IdPrefix.CLAIM)
    source_id = seeder.source(title="Bautismos, Santa Maria de Castrelo, libro 3")
    evidence_id = seeder.extract(
        source_id, text="Aurora, filla de Ramón e de Rosa Fandiño", segments=("trs01", "trs02")
    )
    ClaimRepository(db).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=family.aurora,
            status=ClaimStatus.PROVEN,
        ),
        [evidence_id],
        reason="fixture",
    )

    explanation = store.explain_claim(claim_id)

    assert explanation is not None
    assert explanation.claim_id == claim_id
    assert explanation.claim_type is ClaimType.PARENT_CHILD
    assert explanation.subject_person_id == family.aurora
    assert explanation.status is ClaimStatus.PROVEN
    assert explanation.score is None
    (support,) = explanation.supported_by
    assert support.claim_id == claim_id
    assert support.evidence_id == evidence_id
    assert support.evidence_type is EvidenceType.PARENT_RELATIONSHIP
    assert support.extracted_text.startswith("Aurora, filla")
    assert support.confidence == 91
    assert support.transcript_segment_ids == ("trs01", "trs02")
    assert support.source_id == source_id
    assert support.source_title.startswith("Bautismos, Santa Maria")
    assert support.citation.startswith("AHCA, Parroquial de San Bartolomeu")
    assert support.tier is SourceTier.PRIMARY
    assert support.provider_id == seeder.provider_id
    assert support.provider_name == "MyHeritage"
    assert support.provider_kind is ProviderKind.TREES
    # Nothing attributed above this source, so it is its own root original.
    assert support.root_original_ids == (source_id,)
    assert explanation.source_ids == frozenset({source_id})
    assert explanation.root_original_ids == frozenset({source_id})


def test_citation_quality_and_analysis_note_travel_with_the_link(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    """GEDCOM QUALITY_OF_DATA belongs to the citation, so it must come back per support."""
    person = seeder.person("Outeiro, Aurora")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(id=claim_id, claim_type=ClaimType.BIRTH, subject_person_id=person),
        [seeder.extract(seeder.source())],
        reason="fixture",
    )
    second_evidence = seeder.extract(seeder.source(), text="Abuela: Maria Seoane (según nieta)")

    ClaimRepository(db).add_support(
        claim_id,
        second_evidence,
        citation=CitationAssertion(quality=2, note="Secondhand: named by the grand-daughter."),
        reason="fixture",
    )

    explanation = store.explain_claim(claim_id)

    assert explanation is not None
    qualities = {
        record.evidence_id: (record.quality, record.analysis_note)
        for record in explanation.supported_by
    }
    assert qualities[second_evidence] == (2, "Secondhand: named by the grand-daughter.")
    assert [record.quality for record in explanation.supported_by].count(None) == 1


def test_two_copies_of_one_page_are_one_witness(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    """The failure this design exists to catch: two sites holding one register page."""
    person = seeder.person("Seoane, Maria")
    original = seeder.source(title="Rexistro bautismal 1878-1882 (orixinal)")
    myheritage_copy = seeder.source(title="MyHeritage image of the same page")
    family_search_copy = seeder.source(title="FamilySearch image of the same page")
    SourceRepository(db).link_original(myheritage_copy, original, reason="fixture")
    SourceRepository(db).link_original(family_search_copy, original, reason="fixture")

    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(id=claim_id, claim_type=ClaimType.BIRTH, subject_person_id=person),
        [seeder.extract(myheritage_copy), seeder.extract(family_search_copy)],
        reason="fixture",
    )

    explanation = store.explain_claim(claim_id)

    assert explanation is not None
    assert len(explanation.source_ids) == 2
    assert explanation.root_original_ids == frozenset({original})
    # The gate and the explanation must never disagree about how many witnesses there are.
    check = ClaimRepository(db).proof_check(claim_id)
    assert check.independent_source_count == len(explanation.root_original_ids)
    assert check.source_count == len(explanation.source_ids)


def test_index_derived_from_several_originals_reports_them_all(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    """An index copied from a run of entries descends from many records; naming one is a lie."""
    person = seeder.person("Outeiro, Ramón")
    first_entry = seeder.source(title="Entry 12")
    second_entry = seeder.source(title="Entry 13")
    index = seeder.source(title="Index of baptisms 1878")
    SourceRepository(db).link_original(index, first_entry, reason="fixture")
    SourceRepository(db).link_original(index, second_entry, reason="fixture")

    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(id=claim_id, claim_type=ClaimType.BIRTH, subject_person_id=person),
        [seeder.extract(index)],
        reason="fixture",
    )

    explanation = store.explain_claim(claim_id)

    assert explanation is not None
    (support,) = explanation.supported_by
    assert support.root_original_ids == tuple(sorted((first_entry, second_entry)))
    assert ClaimRepository(db).proof_check(claim_id).independent_source_count == 2


def test_cyclic_derivation_is_refused_rather_than_reported_as_no_evidence(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    """Repositories refuse a loop; a restore containing one must not quietly read as having none."""
    person = seeder.person("Outeiro, Aurora")
    first = seeder.source(title="Copy A")
    second = seeder.source(title="Copy B")
    for derivative, original in ((first, second), (second, first)):
        db.execute(
            "INSERT INTO source_derivation (derivative_source_id, original_source_id, created_at)"
            " VALUES (?, ?, ?)",
            (derivative, original, MOMENT.isoformat()),
        )

    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(id=claim_id, claim_type=ClaimType.BIRTH, subject_person_id=person),
        [seeder.extract(first)],
        reason="fixture",
    )

    with pytest.raises(RepositoryError, match="no resolvable root original"):
        store.explain_claim(claim_id)


def test_explain_claim_returns_none_for_an_unknown_id(store: SqliteGraphStore) -> None:
    assert store.explain_claim(new_id(IdPrefix.CLAIM)) is None


def test_explain_claim_returns_none_for_a_retired_conclusion(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    family = build_family(seeder)

    ClaimRepository(db).tombstone(family.claim_belen, reason="duplicate record")

    assert store.explain_claim(family.claim_belen) is None


def test_live_claim_without_support_reports_its_emptiness(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    """Unreachable through the repositories, reachable through a hand-edited restore.

    Either way it is reported as what it is: a conclusion with nothing behind it.
    """
    person = seeder.person("Outeiro, Aurora")
    claim_id = new_id(IdPrefix.CLAIM)
    db.execute(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (claim_id, str(ClaimType.BIRTH), person, str(ClaimStatus.HYPOTHESIS), MOMENT.isoformat()),
    )

    explanation = store.explain_claim(claim_id)

    assert explanation is not None
    assert explanation.supported_by == ()
    assert explanation.source_ids == frozenset()
    assert explanation.root_original_ids == frozenset()


def test_un_linked_support_stops_being_reported(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    person = seeder.person("Outeiro, Aurora")
    keep = seeder.extract(seeder.source(), text="Bautismo: Aurora, 12 Xullo 1905")
    drop = seeder.extract(seeder.source(), text="Árbore doutro investigador")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(id=claim_id, claim_type=ClaimType.BIRTH, subject_person_id=person),
        [keep, drop],
        reason="fixture",
    )

    ClaimRepository(db).remove_support(claim_id, drop, reason="unsourced tree")

    explanation = store.explain_claim(claim_id)
    assert explanation is not None
    assert [record.evidence_id for record in explanation.supported_by] == [keep]


def test_retired_evidence_is_not_reported_as_support(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    """Retiring the extract takes it out of both the explanation and the witness count."""
    person = seeder.person("Outeiro, Aurora")
    claim_id = new_id(IdPrefix.CLAIM)
    kept = seeder.extract(seeder.source(), text="Bautismo de Aurora")
    retired = seeder.extract(seeder.source(), text="Nota marxinale ilegible")
    ClaimRepository(db).create(
        Claim(id=claim_id, claim_type=ClaimType.BIRTH, subject_person_id=person),
        [kept, retired],
        reason="fixture",
    )

    db.execute("UPDATE evidence SET tombstoned_at = ? WHERE id = ?", (MOMENT.isoformat(), retired))

    explanation = store.explain_claim(claim_id)
    assert explanation is not None
    assert [record.evidence_id for record in explanation.supported_by] == [kept]
    check = ClaimRepository(db).proof_check(claim_id)
    assert check.source_count == 1
    assert not check.provenance_complete


def test_score_and_band_come_back_with_the_conclusion(
    seeder: Seeder, store: SqliteGraphStore, db: sqlite3.Connection
) -> None:
    person = seeder.person("Outeiro, Aurora")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(id=claim_id, claim_type=ClaimType.BIRTH, subject_person_id=person),
        [seeder.extract(seeder.source())],
        reason="fixture",
    )

    ClaimRepository(db).set_score(
        claim_id, ComponentScores.without_explanation(total=88, policy_version=1)
    )

    explanation = store.explain_claim(claim_id)

    assert explanation is not None
    assert explanation.score == 88
    # The read model carries the score only: the band comes from the one band table in the domain,
    # so an explanation cannot disagree with the gate about how strong a conclusion is.
    assert ConfidenceBand.from_score(explanation.score or 0) is ConfidenceBand.HIGHLY_LIKELY

"""Reading a tree out of the database (Task 1.13; SPEC §4, §13).

The pure layout lives in `evidence/tree_view.py` and is tested on its own. These tests are about the
parts only a real database can prove: that the walk reaches sideways as well as up and down, that an
edge's witness count is documents rather than claim rows, that a link nobody scored is reported as
unknown rather than as weak, and that a line anchored on a retired person is not drawn at all.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.person_page import load_person_page
from genealogy_pro.app.tree_view import (
    DEFAULT_TREE_READ,
    TreeRead,
    load_tree,
    walk_lineage,
)
from genealogy_pro.domain.entities import Claim, Evidence, Person, Source
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    EvidenceType,
    LineageRole,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.domain.scoring import ComponentScores
from genealogy_pro.evidence.policy import ConfidenceBand, ConfidencePolicy
from genealogy_pro.evidence.tree_view import MAX_TREE_GENERATIONS, MAX_TREE_NODES
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.graph_store_sqlite import SqliteGraphStore
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    EvidenceRepository,
    PersonRepository,
    RecordNotFoundError,
    SourceRepository,
)

MOMENT = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)
PROVEN = 96
HIGHLY = 88
EXTRA_PARENTS = 600


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "tree.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


@dataclass(frozen=True, slots=True)
class Lineage:
    """One parent-child conclusion as the fixture writes it."""

    child: str
    parents: tuple[str, ...]
    score: int | None
    status: ClaimStatus = ClaimStatus.HYPOTHESIS
    positions: tuple[LineageRole, ...] = ()
    documents: tuple[str, ...] = ()
    event_date: str | None = None


class World:
    """Enough scaffolding to make a family, and nothing a tree read needs beyond the family."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        provider_id = new_id(IdPrefix.PROVIDER)
        conn.execute(
            "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
            (provider_id, "ARCHIP", str(ProviderKind.RECORDS), MOMENT.isoformat()),
        )
        self.provider_id = provider_id

    def person(
        self, name: str, *, given_name: str = "", surname: str = "", birth_year: int | None = None
    ) -> str:
        person_id = new_id(IdPrefix.PERSON)
        PersonRepository(self.conn).create(
            Person(
                id=person_id,
                normalized_name=name,
                given_name=given_name,
                surname=surname,
                birth_year=birth_year,
            ),
            reason="fixture",
        )
        return person_id

    def document(self, text: str) -> str:
        """One extract hanging off its own source: a witness an edge can name."""
        source_id = new_id(IdPrefix.SOURCE)
        SourceRepository(self.conn).create(
            Source(
                id=source_id,
                provider_id=self.provider_id,
                title="Parish register",
                citation="Parish register, folio 1",
                retrieved_at=MOMENT,
                tier=SourceTier.PRIMARY,
            ),
            reason="fixture",
        )
        evidence_id = new_id(IdPrefix.EVIDENCE)
        EvidenceRepository(self.conn).create(
            Evidence(
                id=evidence_id,
                source_id=source_id,
                evidence_type=EvidenceType.PARENT_RELATIONSHIP,
                extracted_text=text,
                created_at=MOMENT,
                confidence=90,
            ),
            reason="fixture",
        )
        return evidence_id

    def lineage(self, note: Lineage) -> str:
        claim_id = new_id(IdPrefix.CLAIM)
        documents = note.documents or (self.document("fillo de ..."),)
        ClaimRepository(self.conn).create(
            Claim(
                id=claim_id,
                claim_type=ClaimType.PARENT_CHILD,
                subject_person_id=note.child,
                status=note.status,
                event_date=note.event_date,
            ),
            list(documents),
            reason="fixture",
        )
        positions = note.positions or (
            (LineageRole.PARENT,)
            if len(note.parents) == 1
            else (LineageRole.FATHER, LineageRole.MOTHER)
        )
        self.conn.executemany(
            "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)",
            [(claim_id, note.child, str(LineageRole.CHILD))]
            + [
                (claim_id, parent, str(role))
                for parent, role in zip(note.parents, positions, strict=True)
            ],
        )
        if note.score is not None:
            ClaimRepository(self.conn).set_score(
                claim_id, ComponentScores.without_explanation(total=note.score, policy_version=1)
            )
        return claim_id


@dataclass(frozen=True, slots=True)
class Family:
    """Aurora at the centre: parents, a brother, that brother's son, a probable grandfather, and a
    parent claim nobody ever scored."""

    root: str
    father: str
    mother: str
    brother: str
    nephew: str
    grandfather: str
    unscored: str


def build_family(world: World) -> Family:
    root = world.person("Outeiro, Aurora", given_name="Aurora", surname="Outeiro", birth_year=1884)
    father = world.person("Outeiro, Jacinto", given_name="Jacinto", surname="Outeiro")
    mother = world.person("Seoane, Maria", given_name="Maria", surname="Seoane")
    brother = world.person("Outeiro, Xoan", given_name="Xoan", surname="Outeiro")
    nephew = world.person("Outeiro, Ramon", given_name="Ramon", surname="Outeiro")
    grandfather = world.person("Outeiro, Manuel", given_name="Manuel", surname="Outeiro")
    unscored = world.person("Unknown, Woman")
    world.lineage(Lineage(root, (father,), HIGHLY, event_date="1851-03-11"))
    world.lineage(Lineage(root, (mother,), PROVEN))
    world.lineage(Lineage(brother, (father,), HIGHLY))
    world.lineage(Lineage(nephew, (brother,), HIGHLY))
    world.lineage(Lineage(root, (grandfather,), 72))
    world.lineage(Lineage(root, (unscored,), None, positions=(LineageRole.MOTHER,)))
    return Family(root, father, mother, brother, nephew, grandfather, unscored)


def node(tree, person_id: str):
    found = tree.node(person_id)
    assert found is not None, f"{person_id} should be in the tree"
    return found


def lines(tree, child: str, parent: str) -> list:
    """Every drawn line between two people: normally one, because a pair is one position."""
    return [link for link in tree.links if link.child_id == child and link.parent_id == parent]


def place(tree, person_id: str) -> str:
    """Where a person appears in the read: drawn, reported as a gap, or absent."""
    if tree.node(person_id) is not None:
        return "node"
    if any(person_id in (gap.child_id, gap.parent_id) for gap in tree.unproven):
        return "gap"
    return "absent"


# ------------------------------------------------------------------ the walk


def test_the_walk_reaches_collateral_relatives_and_not_only_the_direct_line(
    db: sqlite3.Connection,
) -> None:
    world = World(db)
    family = build_family(world)

    edges = walk_lineage(SqliteGraphStore(db), family.root, generations=5)
    reached = {person for edge in edges for person in (edge.child_id, edge.parent_id)}

    assert reached == {
        family.root,
        family.father,
        family.mother,
        family.brother,
        family.nephew,
        family.grandfather,
        family.unscored,
    }


def test_a_sibling_and_a_nephew_are_named_as_they_actually_are(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)
    tree = load_tree(db, family.root)

    assert node(tree, family.father).relation == "parent"
    assert node(tree, family.brother).relation == "sibling"
    assert node(tree, family.nephew).relation == "niece/nephew"
    assert node(tree, family.father).generation == 1
    assert node(tree, family.nephew).generation == -1
    assert tree.node(family.grandfather) is None  # probable: under the floor, so not drawn


def test_the_walk_stops_at_the_depth_the_caller_asked_for(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)

    edges = walk_lineage(SqliteGraphStore(db), family.root, generations=1)

    assert {(edge.child_id, edge.parent_id) for edge in edges} == {
        (family.root, family.father),
        (family.root, family.mother),
        (family.root, family.grandfather),
        (family.root, family.unscored),
    }
    assert all(edge.depth == 1 for edge in edges)
    reached = {person for edge in edges for person in (edge.child_id, edge.parent_id)}
    assert family.brother not in reached  # a sibling is two hops: up to the parent, back down
    assert family.nephew not in reached


def test_two_reads_of_the_same_database_return_the_same_tree(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)
    store = SqliteGraphStore(db)

    assert walk_lineage(store, family.root, 5) == walk_lineage(store, family.root, 5)
    assert load_tree(db, family.root) == load_tree(db, family.root)


def test_a_person_with_no_evidence_is_a_page_of_one_that_says_nothing_else(
    db: sqlite3.Connection,
) -> None:
    world = World(db)
    alone = world.person("Outeiro, Isolated")

    tree = load_tree(db, alone)

    assert len(tree.nodes) == 1
    assert tree.links == ()
    assert tree.unproven == ()
    assert tree.truncated is False
    assert load_person_page(db, alone).timeline.entries == ()


# ------------------------------------------------------------------ what an edge carries


def test_several_claims_on_one_pair_are_one_line_with_several_witnesses(
    db: sqlite3.Connection,
) -> None:
    """SPEC §4: three records saying the same parentage is one edge with three witnesses."""
    world = World(db)
    family = build_family(world)
    baptism = world.document("Aurora, fillo de Jacinto")
    civil = world.document("Aurora, nacida el 3 de enero de 1884")
    index = world.document("Aurora Outeiro, hija de Jacinto")
    for document in (baptism, civil, index):
        world.lineage(Lineage(family.root, (family.father,), HIGHLY, documents=(document,)))

    tree = load_tree(db, family.root)
    drawn = lines(tree, family.root, family.father)

    assert len(drawn) == 1
    assert drawn[0].band is ConfidenceBand.HIGHLY_LIKELY
    assert drawn[0].claim_ids == tuple(sorted(drawn[0].claim_ids))
    assert len(drawn[0].claim_ids) == 4  # the fixture's line plus the three records added here
    assert {baptism, civil, index} <= set(drawn[0].evidence_ids)
    assert drawn[0].evidence_count == len(drawn[0].evidence_ids)


def test_an_unscored_link_is_reported_as_unknown_rather_than_weak(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)

    tree = load_tree(db, family.root)
    gaps = [gap for gap in tree.unproven if gap.parent_id == family.unscored]

    assert len(gaps) == 1
    assert gaps[0].reason_code == "unscored"
    assert gaps[0].band is None
    assert "never scored" in gaps[0].detail
    assert lines(tree, family.root, family.unscored) == []
    assert place(tree, family.unscored) == "gap"


def test_a_probable_line_is_out_of_the_tree_and_named_in_the_gap_report(
    db: sqlite3.Connection,
) -> None:
    world = World(db)
    family = build_family(world)

    tree = load_tree(db, family.root)
    gap = next(gap for gap in tree.unproven if gap.parent_id == family.grandfather)

    assert gap.reason_code == "below_floor"
    assert gap.band is ConfidenceBand.PROBABLE
    assert "highly_likely" in gap.detail  # the page states which floor the link fell under


def test_a_pack_that_raises_the_floor_draws_fewer_lines_and_changes_nothing_else(
    db: sqlite3.Connection,
) -> None:
    world = World(db)
    family = build_family(world)
    strict = load_tree(
        db,
        family.root,
        read=TreeRead(policy=ConfidencePolicy(tree_band_floor=ConfidenceBand.PROVEN)),
    )
    shipped = load_tree(db, family.root)

    assert strict.band_floor is ConfidenceBand.PROVEN
    assert len(strict.links) == 1
    assert lines(strict, family.root, family.mother)
    assert place(strict, family.father) == "gap"
    assert len(shipped.links) == 4  # the same tree read with the shipped floor


def test_a_rejected_conclusion_draws_no_line_and_adds_no_gap(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)
    rival = world.person("Lopez, Andres")
    world.lineage(Lineage(family.root, (rival,), PROVEN, ClaimStatus.REJECTED))

    tree = load_tree(db, family.root)

    assert tree.node(rival) is None
    assert place(tree, rival) == "absent"
    assert node(tree, family.mother).relation == "parent"


def test_two_records_naming_two_mothers_draw_both_lines_and_say_why(db: sqlite3.Connection) -> None:
    """SPEC §4: a stated position beats a guessed one.

    Two claims naming two different women for the same mother slot are a disagreement about who the
    mother is, not a family with two mothers. Both lines stay visible with the reason attached.
    """
    world = World(db)
    child = world.person("Outeiro, Aurora")
    first = world.person("Seoane, Maria")
    second = world.person("Seoane, Rosa")
    world.lineage(Lineage(child, (first,), HIGHLY, positions=(LineageRole.MOTHER,)))
    world.lineage(Lineage(child, (second,), HIGHLY, positions=(LineageRole.MOTHER,)))

    tree = load_tree(db, child)

    assert node(tree, child).contested is True
    assert len(tree.contested_links) == 2  # neither candidate is silently discarded
    assert all("mother position" in reason for reason in tree.contested_links[0].conflict_reasons)


def test_a_third_parent_is_kept_and_named_as_a_disagreement(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)
    rival = world.person("Seoane, Rosa")
    world.lineage(Lineage(family.root, (rival,), HIGHLY))

    tree = load_tree(db, family.root)

    assert len(tree.links) == 5  # the rest of the family is still drawn
    assert len(tree.contested_links) == 3  # only the root's three parent lines are contested
    assert any(
        "two biological parents" in reason for reason in tree.contested_links[0].conflict_reasons
    )


# ------------------------------------------------------------------ the node budget


def many_parents(world: World) -> str:
    """A root with more parent claims than SPEC §13's cap, for the truncation tests."""
    root = world.person("Outeiro, Aurora")
    for index in range(EXTRA_PARENTS):
        world.lineage(Lineage(root, (world.person(f"Candidate parent {index}"),), HIGHLY))
    return root


def test_a_tree_over_the_cap_is_cut_and_says_so(db: sqlite3.Connection) -> None:
    world = World(db)
    root = many_parents(world)

    tree = load_tree(db, root)

    assert tree.truncated is True
    assert len(tree.nodes) == MAX_TREE_NODES
    assert tree.discovered_nodes == EXTRA_PARENTS + 1  # the parents, plus the root
    assert tree.omitted_nodes == EXTRA_PARENTS + 1 - MAX_TREE_NODES
    assert len(tree.links) == MAX_TREE_NODES - 1


def test_a_report_can_widen_the_cap_without_moving_any_policy(db: sqlite3.Connection) -> None:
    world = World(db)
    root = many_parents(world)

    capped = load_tree(db, root)
    full = load_tree(db, root, read=TreeRead(max_nodes=EXTRA_PARENTS + 1))

    assert capped.truncated
    assert not full.truncated
    assert len(full.nodes) == EXTRA_PARENTS + 1
    assert len(capped.nodes) < len(full.nodes)


#: The timing corpus, built and measured in a clean subprocess. Coverage line-tracing
#: roughly triples the cost of every Python line, so a budget asserted inside the
#: instrumented process measures the tracer, not the walk. Raw SQL here is test
#: scaffolding for the benchmark corpus (SPEC §11 allows raw SQL in tests).
TREE_TIMING_PROBE: str = """
import json
import statistics
import sys
import time
from datetime import UTC, datetime

import sqlite3

from genealogy_pro.app.tree_view import TreeRead, load_tree
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, ConfidenceBand, LineageRole
from genealogy_pro.storage.migrator import init_database

NOW = datetime.now(UTC).isoformat()
init_database(sys.argv[1])
db = sqlite3.connect(sys.argv[1])
db.row_factory = sqlite3.Row

# A full binary pedigree: person i's parents are 2i+1 and 2i+2. 1023 reachable
# ancestors, so the walk discovers far past the 500-node cap and truncates. Each link
# is proven, so every one of them is a line the projection actually has to draw.
with db:
    people = [f"PER-{i:06d}" for i in range(1025)]
    db.executemany(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?, ?, ?)",
        [(p, p, NOW) for p in people],
    )
    claims = []
    roles = []
    for i in range(512):
        cid = f"CLM-{i:06d}"
        claims.append(
            (
                cid,
                ClaimType.PARENT_CHILD.value,
                people[i],
                ClaimStatus.PROVEN.value,
                96,
                ConfidenceBand.PROVEN.value,
                NOW,
            )
        )
        roles.append((cid, people[i], str(LineageRole.CHILD)))
        roles.append((cid, people[2 * i + 1], str(LineageRole.FATHER)))
        roles.append((cid, people[2 * i + 2], str(LineageRole.MOTHER)))
    db.executemany(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, score, band, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        claims,
    )
    db.executemany(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)", roles
    )

load_tree(db, people[0])  # warm the caches so the clock measures the read, not the first call
#: Ten generations of a binary pedigree is 2047 nodes, so the read always runs at the cap.
CAPPED_READ = TreeRead(generations=10)
samples = []
for _ in range(30):
    started = time.perf_counter()
    tree = load_tree(db, people[0], CAPPED_READ)
    samples.append((time.perf_counter() - started) * 1000)
print(json.dumps({"nodes": len(tree.nodes), "truncated": tree.truncated,
                  "p50": statistics.median(samples), "p95": sorted(samples)[28]}))
db.close()
"""


def test_a_tree_at_the_cap_is_read_inside_the_time_spec_13_promise(tmp_path: Path) -> None:
    """SPEC §13: a tree at the 500-node cap reads in under 200 ms at p95.

    Thirty warm reads, the 95th sample against the budget, measured in a subprocess so
    pytest-cov's per-line tracing is not what the clock is timing.
    """
    probe = tmp_path / "tree_timing_probe.py"
    probe.write_text(TREE_TIMING_PROBE, encoding="utf-8")
    outcome = subprocess.run(
        [sys.executable, str(probe), str(tmp_path / "tree_timing.db")],
        capture_output=True,
        text=True,
        check=True,
    )
    stats = json.loads(outcome.stdout)

    assert stats["truncated"], "the timing corpus must reach the cap, not a small tree"
    assert stats["nodes"] == MAX_TREE_NODES
    assert stats["p95"] < 200  # milliseconds, against SPEC §13's target


# ------------------------------------------------------------------ retired records


def test_a_retired_person_is_out_of_the_tree_and_named_as_such(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)
    db.execute(
        "UPDATE person SET tombstoned_at = ? WHERE id = ?",
        (MOMENT.isoformat(), family.brother),
    )

    tree = load_tree(db, family.root)

    assert tree.node(family.brother) is None
    assert tree.node(family.nephew) is None  # reachable only through the retired brother
    assert tree.retired_endpoints == (family.brother,)
    assert len(tree.links) == 2


def test_a_retired_extract_is_not_counted_as_a_witness(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)
    unverified = world.document("a page nobody has checked")
    claim_id = world.lineage(
        Lineage(family.root, (family.father,), HIGHLY, documents=(unverified,))
    )
    db.execute(
        "UPDATE evidence SET tombstoned_at = ? WHERE id = ?",
        (MOMENT.isoformat(), unverified),
    )

    supports = ClaimRepository(db).live_support_ids([claim_id])

    assert supports[claim_id] == ()


# ------------------------------------------------------------------ the person page


def test_the_person_page_sums_the_same_tree_it_shows(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)
    page = load_person_page(db, family.root)

    assert page.person.normalized_name == "Outeiro, Aurora"
    assert not page.tree.truncated
    assert page.supported_lineage == len(page.tree.links)
    assert page.unproven_links == len(page.tree.unproven)
    assert any(gap.parent_id == family.grandfather for gap in page.tree.unproven)
    drawn = {evidence for link in page.tree.links for evidence in link.evidence_ids}
    assert drawn <= set(page.evidence_ids)
    assert page.witness_count() == len(page.evidence_ids)
    assert all(gap.reason_code in {"below_floor", "unscored"} for gap in page.tree.unproven)


def test_the_timeline_is_ordered_by_the_parsed_date(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)
    world.lineage(Lineage(family.root, (family.mother,), PROVEN, event_date="1884-01-03"))
    world.lineage(
        Lineage(family.root, (family.father,), HIGHLY, ClaimStatus.PROVEN, event_date="circa 1882")
    )

    page = load_person_page(db, family.root)
    years = [entry.anchor_year for entry in page.timeline.entries]

    assert years == sorted(years)
    assert years == [1851, 1882, 1884]
    assert page.timeline.entries[1].as_written == "circa 1882"  # the record's words, not a year
    assert page.timeline.entries[1].band is ConfidenceBand.HIGHLY_LIKELY
    assert (
        page.timeline.entries[1].status is ClaimStatus.PROVEN
    )  # status and band are different things
    assert page.timeline.entries[0].evidence_count == 1


def test_a_rejected_conclusion_is_beside_the_timeline_not_on_it(db: sqlite3.Connection) -> None:
    world = World(db)
    family = build_family(world)
    rival = world.person("Lopez, Andres")
    world.lineage(
        Lineage(family.root, (rival,), PROVEN, ClaimStatus.REJECTED, event_date="1900-01-01")
    )

    page = load_person_page(db, family.root)
    on_the_line = {entry.anchor_year for entry in page.timeline.entries}

    assert len(page.timeline.rejected) == 1
    assert page.timeline.rejected[0].status is ClaimStatus.REJECTED
    assert page.timeline.rejected[0].anchor_year == 1900
    assert 1900 not in on_the_line


def test_a_conclusion_without_a_date_is_neither_dropped_nor_invented(
    db: sqlite3.Connection,
) -> None:
    world = World(db)
    family = build_family(world)

    page = load_person_page(db, family.root)

    assert len(page.timeline.undated) == 3  # mother, probable grandfather, unscored claim
    assert all(entry.anchor_year is not None for entry in page.timeline.entries)
    assert all(entry.as_written == "" for entry in page.timeline.undated)


def test_reading_a_person_who_is_not_there_is_a_refusal(db: sqlite3.Connection) -> None:
    with pytest.raises(RecordNotFoundError) as exc:
        load_tree(db, "PER-not-here")
    assert "no live person" in str(exc.value)

    with pytest.raises(RecordNotFoundError):
        load_person_page(db, "PER-not-here")


def test_a_read_the_walk_cannot_honour_is_refused_before_the_walk() -> None:
    """A request for zero generations is not "an empty tree"; it is a bad request.

    SPEC §4 forbids a display that quietly shows less than the data supports. Constructing the read
    is the first place the mistake is catchable, so catching it there means the CLI, the API and a
    report refuse the same way rather than each printing its own kind of nothing.
    """
    with pytest.raises(ValueError) as exc:
        TreeRead(generations=0)
    assert "between 1 and" in str(exc.value)

    with pytest.raises(ValueError) as exc:
        TreeRead(generations=MAX_TREE_GENERATIONS + 1)
    assert str(MAX_TREE_GENERATIONS + 1) in str(exc.value)

    with pytest.raises(ValueError) as exc:
        TreeRead(max_nodes=0)
    assert "max_nodes" in str(exc.value)

    # Every caller that has no opinion gets this read, so it has to be a read that works.
    assert DEFAULT_TREE_READ.generations == 5
    assert DEFAULT_TREE_READ.max_nodes == MAX_TREE_NODES

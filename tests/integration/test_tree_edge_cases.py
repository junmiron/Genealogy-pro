"""The parts of Task 1.13 a small happy-path family never reaches.

Three things a four-person fixture cannot test, and each is where a display layer most easily lies:
a relationship the walk cannot name, a line whose other end is a retired record, and a read that
quietly rewrites what it was only supposed to show.
"""

from __future__ import annotations

import time
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_OK
from genealogy_pro.app.tree_view import TreeRead, load_tree
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ClaimStatus, ConfidenceBand, LineageRole, ParentSlot
from genealogy_pro.domain.graph import LineageEdge
from genealogy_pro.evidence.policy import ConfidencePolicy
from genealogy_pro.evidence.tree_view import MAX_TREE_NODES, TreeLayout, build_tree_view
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from tests.integration.test_tree_cli import run
from tests.integration.test_tree_read import Lineage, World, build_family


def node(tree, person_id: str):
    """A node the test is about, refusing to compare against `None`."""
    found = tree.node(person_id)
    assert found is not None, f"{person_id} is not in the tree"
    return found


def edge(
    child: str,
    parent: str,
    claim_id: str = "CLM-1",
    role: LineageRole = LineageRole.PARENT,
) -> LineageEdge:
    return LineageEdge(
        child_id=child,
        parent_id=parent,
        claim_id=claim_id,
        role=role,
        status=ClaimStatus.HYPOTHESIS,
        score=88,
        depth=1,
    )


def test_a_line_past_the_named_table_is_labelled_by_what_it_measured() -> None:
    """Beyond two generations the label states the measurement, not a genealogical guess.

    "Great-great-grandparent" is a claim about a relationship the layout never verified; "ancestor
    (4 generations up)" is exactly what the walk counted. SPEC §6 rule 3: an inference becomes a
    recorded conclusion with a confidence band, or it is not stated at all.
    """
    people = {
        "root": Person(id="root", normalized_name="Outeiro, Aurora"),
        "father": Person(id="father", normalized_name="Outeiro, Jacinto"),
        "grandfather": Person(id="grandfather", normalized_name="Outeiro, Manuel"),
        "great": Person(id="great", normalized_name="Outeiro, Andres"),
        "greatgreat": Person(id="greatgreat", normalized_name="Outeiro, Belen"),
        "child": Person(id="child", normalized_name="Outeiro, Belen"),
        "grandchild": Person(id="grandchild", normalized_name="Outeiro, Suso"),
    }
    tree = build_tree_view(
        "root",
        [
            edge("root", "father"),
            edge("father", "grandfather", "CLM-2"),
            edge("grandfather", "great", "CLM-3"),
            edge("great", "greatgreat", "CLM-4"),
            edge("child", "root", "CLM-5"),
            edge("grandchild", "child", "CLM-6"),
        ],
        ConfidencePolicy(),
        TreeLayout(people=people),
    )

    assert node(tree, "greatgreat").relation == "ancestor (4 generations up)"
    assert node(tree, "greatgreat").generation == 4
    assert node(tree, "grandchild").relation == "grandchild"
    assert node(tree, "child").relation == "child"


def test_a_relation_the_table_does_not_name_is_described_not_invented() -> None:
    """A third-great-something is not a word the layout is allowed to guess at."""
    people = {
        "root": Person(id="root", normalized_name="Outeiro, Aurora"),
        "father": Person(id="father", normalized_name="Outeiro, Jacinto"),
        "grandfather": Person(id="grandfather", normalized_name="Outeiro, Manuel"),
        "greatgrandfather": Person(id="greatgrandfather", normalized_name="Outeiro, Andres"),
        "greataunt": Person(id="greataunt", normalized_name="Seoane, Marcial"),
        "child": Person(id="child", normalized_name="Outeiro, Belen"),
        "grandchild": Person(id="grandchild", normalized_name="Outeiro, Suso"),
        "greatgrandchild": Person(id="greatgrandchild", normalized_name="Outeiro, Uco"),
    }
    tree = build_tree_view(
        "root",
        [
            edge("root", "father"),
            edge("father", "grandfather", "CLM-2"),
            edge("grandfather", "greatgrandfather", "CLM-3"),
            edge("greataunt", "greatgrandfather", "CLM-4"),
            edge("child", "root", "CLM-5"),
            edge("grandchild", "child", "CLM-6"),
            edge("greatgrandchild", "grandchild", "CLM-7"),
        ],
        ConfidencePolicy(),
        TreeLayout(people=people),
    )

    # (3 up, 1 down) is a real relationship and no name in the table covers it, so the layout says
    # what it counted instead of reaching for "great-aunt" it did not verify.
    assert node(tree, "greataunt").relation == "collateral relative (3 up, 1 down)"
    assert node(tree, "greatgrandchild").relation == "descendant (3 generations down)"
    assert node(tree, "greatgrandchild").generation == -3


def test_contested_people_and_contested_lines_are_both_listable() -> None:
    """The badge is on the child *and* on each candidate parent, and both are queryable."""
    people = {
        "root": Person(id="root", normalized_name="Outeiro, Aurora"),
        "first": Person(id="first", normalized_name="Seoane, Maria"),
        "second": Person(id="second", normalized_name="Seoane, Rosa"),
    }
    tree = build_tree_view(
        "root",
        [
            edge("root", "first", "CLM-1", LineageRole.MOTHER),
            edge("root", "second", "CLM-2", LineageRole.MOTHER),
        ],
        ConfidencePolicy(),
        TreeLayout(people=people, slots={"first": ParentSlot.MOTHER, "second": ParentSlot.MOTHER}),
    )

    assert len(tree.contested_links) == 2
    assert [node.person_id for node in tree.contested_nodes] == ["root", "first", "second"]
    assert node(tree, "second").contested is True  # the disagreement is about them too


def test_a_line_whose_other_end_is_retired_is_named_and_not_drawn(tmp_path: Path, capsys) -> None:
    """SPEC §6 rule 4: nothing live may depend on a retired record.

    The line disappears from the tree, and the page says which anchor it lost. Silently redrawing
    the family without that person would make the tree look complete when it is not.
    """
    db_path = tmp_path / "retired.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    family = build_family(world)
    conn.execute(
        "UPDATE person SET tombstoned_at = '2026-11-01T00:00:00+00:00' WHERE id = ?",
        (family.grandfather,),
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["tree", family.root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "retired records behind these lines" in output
    assert family.grandfather in output

    tree = load_tree(connect(db_path), family.root)
    drawn = {(link.child_id, link.parent_id) for link in tree.links}
    assert all(family.grandfather not in pair for pair in drawn)
    assert tree.node(family.grandfather) is None
    assert family.grandfather in tree.retired_endpoints


def test_the_person_page_shows_what_cannot_go_on_the_timeline(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "timeline.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    family = build_family(world)
    first = world.person("Seoane, Rosa", given_name="Rosa", surname="Seoane")
    rejected = world.person("Lopez, Andres", given_name="Andres", surname="Lopez")
    world.lineage(Lineage(family.root, (first,), 88, positions=(LineageRole.MOTHER,)))
    world.lineage(
        Lineage(family.root, (rejected,), 96, ClaimStatus.REJECTED, event_date="1900-01-01")
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["person", family.root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "asserted but not supported by the evidence" in output
    assert "1900-01-01" in output  # the rejected date is named, not hidden
    assert "competing parentage" in output  # a live line and a rejected one for the same child


def test_a_display_floor_never_rewrites_a_stored_score(tmp_path: Path) -> None:
    """SPEC §4's tree floor is a display rule: tightening it changes no claim row.

    Otherwise a page that wanted stricter trees would quietly make the data stricter, and the
    scoring engine would be answering a question nobody asked.
    """
    db_path = tmp_path / "floor.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    family = build_family(world)
    before = conn.execute("SELECT id, score, band, status FROM claim ORDER BY id").fetchall()

    load_tree(
        conn, family.root, TreeRead(policy=ConfidencePolicy(tree_band_floor=ConfidenceBand.PROVEN))
    )
    load_tree(conn, family.root, TreeRead(include_unproven=True, generations=10))

    assert (
        conn.execute("SELECT id, score, band, status FROM claim ORDER BY id").fetchall() == before
    )
    conn.close()


def test_the_tree_read_stays_inside_spec_13_s_time_budget(tmp_path: Path) -> None:
    """500 nodes at p95 under 200 ms, measured rather than assumed."""
    db_path = tmp_path / "big.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    root = world.person("Outeiro, Aurora")
    for index in range(100):
        child = world.person(f"Child {index}")
        world.lineage(Lineage(child, (root,), 88))
        for offset in range(4):
            world.lineage(Lineage(world.person(f"Grandchild {index}-{offset}"), (child,), 88))
    conn.commit()

    load_tree(conn, root)  # warm the plan before timing it
    tree = load_tree(conn, root)
    samples: list[float] = []
    for _ in range(50):
        start = time.perf_counter()
        load_tree(conn, root)
        samples.append((time.perf_counter() - start) * 1000)
    conn.close()

    samples.sort()
    assert len(tree.nodes) == MAX_TREE_NODES
    assert tree.truncated is True
    assert samples[47] < 200  # p95 against SPEC §13's target


def test_two_named_mothers_are_reported_as_a_disagreement_not_two_parents(tmp_path: Path) -> None:
    """SPEC §4: three claims for two slots is a contradiction, and the reason names the slot."""
    db_path = tmp_path / "mothers.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    root = world.person("Outeiro, Aurora", given_name="Aurora", surname="Outeiro")
    first = world.person("Seoane, Rosa", given_name="Rosa", surname="Seoane")
    second = world.person("Outeiro, Carmen", given_name="Carmen", surname="Outeiro")
    world.lineage(Lineage(root, (first,), 88, positions=(LineageRole.MOTHER,)))
    world.lineage(Lineage(root, (second,), 90, positions=(LineageRole.MOTHER,)))
    conn.commit()

    tree = load_tree(conn, root)
    conn.close()

    assert len(tree.links) == 2  # both stay drawn: §4 keeps a disagreement visible
    assert len(tree.contested_links) == 2
    assert all("mother position" in link.conflict_reasons[0] for link in tree.contested_links)
    assert {link.slot for link in tree.links} == {ParentSlot.MOTHER}


def test_a_dated_conclusion_shows_its_era_and_its_documents(tmp_path: Path, capsys) -> None:
    """A timeline line reads as a date, a band, witnesses and the anchor year it sorted on."""
    db_path = tmp_path / "dated.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    root = world.person("Outeiro, Aurora", given_name="Aurora", surname="Outeiro", birth_year=1884)
    father = world.person("Outeiro, Jacinto", given_name="Jacinto", surname="Outeiro")
    world.lineage(Lineage(root, (father,), 96, ClaimStatus.PROVEN, event_date="1884-01-03"))
    conn.commit()
    conn.close()

    code, output = run(capsys, ["person", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "1884-01-03  parentage  proven  1 witness  anchor 1884" in output


def test_a_one_generation_read_does_not_claim_the_whale(tmp_path: Path, capsys) -> None:
    """When the cap is what stopped the walk, the CLI says how many people it left out."""
    db_path = tmp_path / "cap.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    root = world.person("Outeiro, Aurora")
    for index in range(600):
        world.lineage(Lineage(world.person(f"Child {index}"), (root,), 88))
    conn.commit()
    conn.close()

    code, output = run(capsys, ["tree", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "truncated: 601 people reached, 500 drawn; 101 not shown" in output

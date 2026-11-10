"""`gpro tree` and `gpro person` (Task 1.13; SPEC §1, §4, §13).

SPEC §1 says the tool works with no UI at all, so the tree is not a screen feature. These tests run
the real parser against a real database and check the three things the CLI must never do: print a
percentage, hide a gap, or cut a tree without saying how much it cut. The family is the same fixture
the read tests use, so the CLI and the library are provably looking at the same rows.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from genealogy_pro.app.cli import main
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK, EXIT_USAGE_ERROR
from genealogy_pro.app.tree_view import load_tree
from genealogy_pro.domain.enums import ClaimStatus, LineageRole
from genealogy_pro.evidence.tree_view import MAX_TREE_NODES
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from tests.integration.test_tree_read import EXTRA_PARENTS, Lineage, World, build_family


@pytest.fixture
def family(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    """The tree the library reads, on a database the CLI can open by path."""
    db_path = tmp_path / "tree.db"
    init_database(db_path)
    conn = connect(db_path)
    root = build_family(World(conn)).root
    conn.close()
    yield root, db_path


def run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str]:
    try:
        code = main(argv)
    except SystemExit as exc:  # argparse usage errors raise; the code they raise with is the code
        code = 2 if exc.code is None else int(exc.code)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_the_cli_names_the_relations_a_direct_walk_would_miss(family, capsys) -> None:
    root, db_path = family

    code, output = run(capsys, ["tree", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "sibling" in output
    assert "niece/nephew" in output
    assert "parent" in output
    assert "lines drawn at: highly likely or better" in output


def test_every_line_carries_a_band_and_a_witness_count_and_never_a_percentage(
    family, capsys
) -> None:
    root, db_path = family

    code, output = run(capsys, ["tree", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "highly likely  1 witness" in output
    assert "%" not in output


def test_an_asserted_but_unsupported_line_gets_its_own_heading(family, capsys) -> None:
    root, db_path = family

    code, output = run(capsys, ["tree", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "asserted but not supported by the evidence" in output
    assert "below_floor" in output
    assert "never scored" in output


def test_gaps_are_drawn_as_edges_only_when_asked_for(family, capsys) -> None:
    root, db_path = family

    plain = run(capsys, ["tree", root, "--db", str(db_path)])[1]
    dashed = run(capsys, ["tree", root, "--include-unproven", "--db", str(db_path)])[1]

    assert "dashed" not in plain
    assert "dashed " in dashed


def test_the_depth_flag_changes_what_the_walk_reaches(family, capsys) -> None:
    root, db_path = family

    one_hop = run(capsys, ["tree", root, "--generations", "1", "--db", str(db_path)])[1]
    five = run(capsys, ["tree", root, "--db", str(db_path)])[1]

    assert "1 generation " in one_hop
    assert "niece/nephew" not in one_hop
    assert "niece/nephew" in five


def test_a_contest_survives_when_neither_candidate_is_strong_enough_to_draw(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A disputed position stays disputed when both claimants are weak (SPEC §4, §14 item 3).

    The family fixture is big enough that its other gaps muddy this specific claim, so the test
    builds the smallest case that isolates it: one child, two women each named as her mother,
    neither scoring above the drawing floor. Neither draws a line, and reporting the two gaps as
    unrelated dotted lines would settle the disagreement by omission.
    """
    db_path = tmp_path / "contest.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    child = world.person("Seoane, Aurora", given_name="Aurora", surname="Seoane")
    first = world.person("Seoane, Rosa", given_name="Rosa", surname="Seoane")
    second = world.person("Seoane, Uba", given_name="Uba", surname="Seoane")
    world.lineage(Lineage(child, (first,), 16, positions=(LineageRole.MOTHER,)))
    world.lineage(Lineage(child, (second,), 30, positions=(LineageRole.MOTHER,)))
    conn.commit()
    conn.close()

    code, output = run(capsys, ["tree", child, "--include-unproven", "--db", str(db_path)])

    assert code == EXIT_OK
    gaps = [line for line in output.splitlines() if "below_floor" in line]
    assert len(gaps) == 2, "both candidates are reported, neither dropped"
    assert all("[contested:" in line for line in gaps), (
        "two dotted lines for one position must read as one disagreement"
    )
    assert all("mother position" in line for line in gaps)
    assert "Rosa Seoane" in gaps[0] and "Uba Seoane" in gaps[0], (
        "the contest names the people, not the row ids"
    )
    assert "%" not in output


def test_competing_parentage_is_printed_as_a_contest_not_a_choice(family, capsys) -> None:
    root, db_path = family
    conn = connect(db_path)
    world = World(conn)
    rival = world.person("Seoane, Rosa", given_name="Rosa", surname="Seoane")
    world.lineage(Lineage(root, (rival,), 88))
    conn.close()

    code, output = run(capsys, ["tree", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "[contested parentage]" in output
    assert "[contested:" in output


def test_a_caveat_names_the_people_it_is_about_when_the_tree_knows_them(family, capsys) -> None:
    """A conflict note must read as a family, not as a set of database keys (SPEC §4).

    Projection writes reasons with ids because ids are all two claims have in common. The CLI has
    the labels on hand, so it uses them. An id nobody drew keeps its id rather than getting a name
    the read never produced.
    """
    root, db_path = family
    conn = connect(db_path)
    world = World(conn)
    rival = world.person("Seoane, Rosa", given_name="Rosa", surname="Seoane")
    world.lineage(Lineage(root, (rival,), 88))
    conn.close()

    code, output = run(capsys, ["tree", root, "--db", str(db_path)])

    assert code == EXIT_OK
    caveat = next(line for line in output.splitlines() if "are asserted here" in line)
    assert "5 are asserted here" in caveat, (
        "the count is every asserted parent, not only the ones strong enough to draw a line"
    )
    assert "Jacinto Outeiro" in caveat and "Rosa Seoane" in caveat and "Manuel Outeiro" in caveat
    assert "PER-" not in caveat


def test_the_person_page_prints_the_chronology_beside_the_tree(family, capsys) -> None:
    root, db_path = family
    conn = connect(db_path)
    conn.execute(
        "UPDATE claim SET event_date = ?, status = ? "
        "WHERE subject_person_id = ? AND event_date IS NULL",
        ("circa 1882", str(ClaimStatus.PROVEN), root),
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["person", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "Aurora Outeiro" in output  # the display name, not the sort key
    assert "circa 1882" in output
    assert "distinct extracts" in output
    assert "%" not in output


def test_a_truncated_tree_says_exactly_how_much_it_left_out(family, capsys) -> None:
    root, db_path = family
    conn = connect(db_path)
    world = World(conn)
    for index in range(EXTRA_PARENTS):
        world.lineage(Lineage(root, (world.person(f"Candidate parent {index}"),), 88))
    conn.close()

    conn = connect(db_path)
    tree = load_tree(conn, root)
    conn.close()

    code, output = run(capsys, ["tree", root, "--db", str(db_path)])

    assert code == EXIT_OK
    # The CLI's numbers are the library's numbers: it reports the walk it did not redraw.
    assert (
        f"truncated: {tree.discovered_nodes} people reached, {len(tree.nodes)} drawn; "
        f"{tree.omitted_nodes} not shown"
    ) in output
    assert len(tree.nodes) == MAX_TREE_NODES == 500  # SPEC §13's cap, not a convenience limit


def test_reading_somebody_absent_is_a_refusal_not_an_empty_tree(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "tree.db"
    init_database(db_path)

    code, output = run(capsys, ["tree", "PER-not-here", "--db", str(db_path)])

    assert code == EXIT_FAILURE
    assert "no live person" in output


def test_a_missing_database_says_so_before_any_tree_is_walked(tmp_path: Path, capsys) -> None:
    code, output = run(capsys, ["tree", "PER-anyone", "--db", str(tmp_path / "nothing.db")])

    assert code == EXIT_FAILURE
    assert "no database" in output
    assert "gpro db init" in output


def test_an_unopenable_file_is_refused_with_a_reason(tmp_path: Path, capsys) -> None:
    decoy = tmp_path / "not-a-database.db"
    decoy.write_text("this is a text file wearing a .db name", encoding="utf-8")

    code, output = run(capsys, ["tree", "PER-anyone", "--db", str(decoy)])

    assert code == EXIT_FAILURE
    assert "cannot open" in output


def test_a_person_page_on_a_missing_database_refuses_before_printing_anything(
    tmp_path: Path, capsys
) -> None:
    code, output = run(capsys, ["person", "PER-anyone", "--db", str(tmp_path / "nothing.db")])

    assert code == EXIT_FAILURE
    assert "no database" in output
    assert "gpro db init" in output


def test_the_person_page_reports_somebody_absent_as_a_refusal(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "person.db"
    init_database(db_path)

    code, output = run(capsys, ["person", "PER-not-here", "--db", str(db_path)])

    assert code == EXIT_FAILURE
    assert "no live person" in output


def test_a_link_whose_only_witness_was_retired_says_so(family, capsys) -> None:
    """SPEC §6 rule 4: a retired extract stops witnessing, and the line must show that.

    The count is a count of *live* documents. Printing the number the line used to have would let a
    withdrawn record keep carrying weight.
    """
    root, db_path = family
    conn = connect(db_path)
    tree = load_tree(conn, root)
    link = next(item for item in tree.links if item.evidence_ids)
    child_node = tree.node(link.child_id)
    parent_node = tree.node(link.parent_id)
    assert child_node is not None and parent_node is not None
    child, parent = child_node.label, parent_node.label
    conn.executemany(
        "UPDATE evidence SET tombstoned_at = '2026-11-01T00:00:00+00:00' WHERE id = ?",
        [(evidence_id,) for evidence_id in link.evidence_ids],
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["tree", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert f"{child} <- {link.slot} {parent}  highly likely  no witness yet" in output

    after = load_tree(connect(db_path), root)
    unwitnessed = [
        item.evidence_count
        for item in after.links
        if item.child_id == link.child_id and item.parent_id == link.parent_id
    ]
    assert unwitnessed == [0]


def test_a_person_with_nothing_dated_says_so_instead_of_printing_an_empty_table(
    tmp_path: Path, capsys
) -> None:
    """An empty chronology is stated as empty, and an unconnected person as unconnected."""
    db_path = tmp_path / "quiet.db"
    init_database(db_path)
    conn = connect(db_path)
    loner = World(conn).person("Outeiro, Belen", given_name="Belen", surname="Outeiro")
    conn.close()

    code, output = run(capsys, ["person", loner, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "timeline: nothing dated about this person" in output
    assert "no lineage conclusion reaches this person yet" in output


def test_a_person_page_shows_what_cannot_be_ordered_or_drew_a_line(tmp_path: Path, capsys) -> None:
    """The three lists on a person page are three separate headings, not one blurred paragraph.

    A conclusion without a date cannot sit on a chronology; a rejected one asserts nothing; a
    contested line must name the people in the fight. Each gets its own heading so a reader can tell
    which is which without guessing (SPEC §4, §5).
    """
    db_path = tmp_path / "page.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    root = world.person("Outeiro, Aurora", given_name="Aurora", surname="Outeiro")
    first = world.person("Seoane, Rosa", given_name="Rosa", surname="Seoane")
    second = world.person("Outeiro, Carmen", given_name="Carmen", surname="Outeiro")
    rival = world.person("Lopez, Andres", given_name="Andres", surname="Lopez")
    world.lineage(Lineage(root, (first,), 88, positions=(LineageRole.MOTHER,)))
    world.lineage(Lineage(root, (second,), 90, positions=(LineageRole.MOTHER,)))
    world.lineage(Lineage(root, (rival,), 96, ClaimStatus.REJECTED, event_date="1900-01-01"))
    conn.commit()
    conn.close()

    code, output = run(capsys, ["person", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "conclusions with no date on them" in output
    assert "rejected (not on the timeline" in output
    assert "competing parentage" in output
    # Names, not ids, and the reason in the same line as the two people arguing.
    assert "Aurora Outeiro <- mother Rosa Seoane: 2 candidates occupy the mother position" in output
    assert "1900-01-01" in output
    assert "%" not in output
    # A claim type is a column name; the page is for a person. `parent_child` is what the row says,
    # `parentage` is what the researcher reads.
    assert "parentage" in output
    assert "parent_child" not in output


def test_a_page_shows_a_retired_anchor_as_lost_and_not_as_missing(tmp_path: Path, capsys) -> None:
    """SPEC §6 rule 4: a retired person leaves the tree, and the page names what it took with them.

    The line is not redrawn without them, and the page does not pretend the family is intact.
    """
    db_path = tmp_path / "retired.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    root = world.person("Outeiro, Aurora", given_name="Aurora", surname="Outeiro")
    father = world.person("Outeiro, Jacinto", given_name="Jacinto", surname="Outeiro")
    grandfather = world.person("Outeiro, Manuel", given_name="Manuel", surname="Outeiro")
    world.lineage(Lineage(root, (father,), 88))
    world.lineage(Lineage(father, (grandfather,), 88))
    conn.execute(
        "UPDATE person SET tombstoned_at = '2026-11-01T00:00:00+00:00' WHERE id = ?",
        (grandfather,),
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["tree", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "retired records behind these lines" in output
    assert grandfather in output
    assert "Manuel Outeiro" not in output  # a retired person is not drawn


def test_undated_and_rejected_conclusions_get_their_own_headings(tmp_path: Path, capsys) -> None:
    """A page never merges the three lists: dated lines, undated claims, rejected claims."""
    db_path = tmp_path / "lists.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    root = world.person("Outeiro, Aurora", given_name="Aurora", surname="Outeiro")
    father = world.person("Outeiro, Jacinto", given_name="Jacinto", surname="Outeiro")
    mother = world.person("Seoane, Rosa", given_name="Rosa", surname="Seoane")
    other = world.person("Outeiro, Carmen", given_name="Carmen", surname="Outeiro")
    rival = world.person("Lopez, Andres", given_name="Andres", surname="Lopez")
    world.lineage(Lineage(root, (father,), 96, ClaimStatus.PROVEN, event_date="1884-01-03"))
    world.lineage(Lineage(root, (mother,), 88, positions=(LineageRole.MOTHER,)))
    world.lineage(Lineage(root, (other,), 90, positions=(LineageRole.MOTHER,)))
    world.lineage(Lineage(root, (rival,), 96, ClaimStatus.REJECTED, event_date="1900-01-01"))
    conn.commit()
    conn.close()

    code, output = run(capsys, ["person", root, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "timeline" in output
    assert "conclusions with no date on them" in output
    assert "rejected (not on the timeline" in output
    assert "competing parentage" in output
    assert "mother position" in output
    assert "1900-01-01" in output
    assert "%" not in output


def test_the_cli_refuses_a_depth_the_traversal_cannot_answer(family, capsys) -> None:
    """A bad `--generations` is a usage error, not a traceback from inside the store (SPEC §13).

    The CLI is the researcher's first contact with the tree; refusing at the parser says what was
    wrong and what is allowed, instead of surfacing a database-level exception.
    """
    root, db_path = family

    for bad in ("0", "-1", "26", "twelve"):
        code, output = run(capsys, ["tree", root, "--db", str(db_path), "--generations", bad])
        assert code == EXIT_USAGE_ERROR
        assert "--generations" in output
        assert "Traceback" not in output

    code, output = run(capsys, ["person", root, "--db", str(db_path), "--generations", "25"])
    assert code == EXIT_OK
    assert "25 generations" in output

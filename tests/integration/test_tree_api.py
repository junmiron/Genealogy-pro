"""The tree and person routes (Task 1.13; SPEC §6 rule 1, §9).

The point of these tests is not the JSON shape. It is that the HTTP layer *reads* and decides
nothing: the same `load_tree` the CLI calls, the same rows, and no route that writes. A tree
endpoint that quietly re-band-ed a line, or that dropped a gap the projection reported, would give
the browser a family that the CLI and a report disagree with — which is the failure SPEC §4 exists
to prevent.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.app.tree_view import load_tree
from genealogy_pro.domain.enums import ClaimStatus, ConfidenceBand
from genealogy_pro.evidence.tree_view import MAX_TREE_NODES
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from tests.integration.test_tree_read import EXTRA_PARENTS, Lineage, World, build_family


@pytest.fixture
def client(tmp_path: Path) -> Iterator[tuple[TestClient, Path, str]]:
    db_path = tmp_path / "tree.db"
    init_database(db_path)
    conn = connect(db_path)
    root = build_family(World(conn)).root
    conn.close()
    yield TestClient(create_app(db_path)), db_path, root


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("claim", "claim_support", "claim_role", "evidence", "provenance_log")
    }


def test_the_api_returns_the_tree_the_library_built(client) -> None:
    http, db_path, root = client

    body = http.get(f"/api/tree/{root}").json()
    library = load_tree(connect(db_path), root)

    assert [node["person_id"] for node in body["nodes"]] == [n.person_id for n in library.nodes]
    assert [(link["child_id"], link["parent_id"]) for link in body["links"]] == [
        (link.child_id, link.parent_id) for link in library.links
    ]
    assert body["band_floor"] == ConfidenceBand.HIGHLY_LIKELY.value
    assert body["truncated"] is False
    assert body["discovered_nodes"] == library.discovered_nodes


def test_the_people_directory_lists_live_people_and_filters_them(client) -> None:
    """The workspace picker reads the people directory, never the coverage report."""
    http, db_path, root = client

    body = http.get("/api/persons").json()
    assert any(entry["id"] == root and entry["label"] == "Aurora Outeiro" for entry in body)

    filtered = http.get("/api/persons", params={"q": "aurora"}).json()
    assert [entry["id"] for entry in filtered] == [root]

    by_id = http.get("/api/persons", params={"q": root}).json()
    assert [entry["id"] for entry in by_id] == [root]

    limited = http.get("/api/persons", params={"limit": 1}).json()
    assert len(limited) == 1

    conn = connect(db_path)
    conn.execute(
        "UPDATE person SET tombstoned_at = '2026-01-01T00:00:00+00:00' WHERE id = ?", (root,)
    )
    conn.commit()
    conn.close()
    assert http.get("/api/persons", params={"q": "aurora"}).json() == []


def test_the_person_page_states_the_living_verdict_and_who_made_it(client) -> None:
    """A redaction the screen cannot explain is a redaction nobody can trust (AD-13, SPEC 4).

    The page carries the verdict, its source and its reason. It never carries a bare boolean: the
    reader has to be able to see whether a person decided it or a rule inferred it, and argue with
    the rule.
    """
    http, _, root = client

    living = http.get(f"/api/person/{root}").json()["living"]
    assert living["status"] in {"living", "not living", "undecidable"}
    assert living["source"] in {"the record", "the heuristic"}
    assert living["reason"] != ""
    assert "%" not in str(living)


def test_a_person_flagged_living_is_told_as_living_not_guessed(client) -> None:
    http, db_path, root = client
    conn = connect(db_path)
    conn.execute("UPDATE person SET living = 'yes' WHERE id = ?", (root,))
    conn.commit()
    conn.close()

    living = http.get(f"/api/person/{root}").json()["living"]
    assert living["status"] == "living"
    assert living["source"] == "the record"
    assert "the record says yes" in living["reason"]


def test_a_missing_person_is_refused_before_any_status_is_invented(client) -> None:
    """No row means no verdict, and no page: the route says so rather than defaulting to unknown."""
    http, _, _ = client
    response = http.get("/api/person/PER-00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
    assert "no live person" in response.json()["message"]


def test_a_line_carries_its_band_its_score_and_its_witnesses_never_a_percentage(client) -> None:
    http, _, root = client

    link = http.get(f"/api/tree/{root}").json()["links"][0]

    assert link["band"] == ConfidenceBand.HIGHLY_LIKELY.value
    assert link["score"] == 88
    assert link["evidence_count"] == 1
    assert link["dashed"] is False
    assert "%" not in str(link)


def test_unproven_lines_are_returned_and_only_drawn_when_asked(client) -> None:
    http, _, root = client

    plain = http.get(f"/api/tree/{root}").json()
    with_gaps = http.get(f"/api/tree/{root}?include_unproven=true").json()

    assert plain["unproven"]
    assert not any(link["dashed"] for link in plain["links"])
    assert any(link["dashed"] for link in with_gaps["links"])
    gap = next(gap for gap in plain["unproven"] if gap["reason_code"] == "below_floor")
    assert gap["band"] == ConfidenceBand.PROBABLE.value
    assert "highly_likely" in gap["detail"]  # the page names the floor the line fell under


def test_the_depth_parameter_bounds_the_walk(client) -> None:
    http, _, root = client

    one_hop = http.get(f"/api/tree/{root}?generations=1").json()
    five = http.get(f"/api/tree/{root}").json()

    assert {node["relation"] for node in one_hop["nodes"]} == {"self", "parent"}
    assert "niece/nephew" in {node["relation"] for node in five["nodes"]}


def test_a_person_page_says_who_the_person_is_not_just_their_id(client) -> None:
    """The page a researcher opens must let them tell two people apart (SPEC §9).

    A bare id is what the API keys on, not what a reader reads. The years come from the person row
    and are echoed as null when no record gives them, so the browser cannot invent a lifespan.
    """
    http, _, root = client

    person = http.get(f"/api/person/{root}").json()["person"]

    assert person["label"] == "Aurora Outeiro"
    assert person["birth_year"] == 1884
    # Nothing in the fixture says a death year or a sex, and the page must not supply one.
    assert person["death_year"] is None
    assert person["sex"] is None
    assert "%" not in str(person)


def test_an_out_of_range_depth_is_refused_before_any_walk(client) -> None:
    http, _, root = client

    response = http.get(f"/api/tree/{root}?generations=0")

    assert response.status_code == 422


def test_truncation_is_reported_as_numbers_not_a_quiet_cut(tmp_path: Path) -> None:
    db_path = tmp_path / "big.db"
    init_database(db_path)
    conn = connect(db_path)
    world = World(conn)
    root = world.person("Outeiro, Aurora")
    for index in range(EXTRA_PARENTS):
        world.lineage(Lineage(root, (world.person(f"Candidate parent {index}"),), 88))
    conn.close()

    body = TestClient(create_app(db_path)).get(f"/api/tree/{root}").json()

    assert body["truncated"] is True
    assert len(body["nodes"]) == MAX_TREE_NODES
    assert body["omitted_nodes"] == body["discovered_nodes"] - MAX_TREE_NODES
    assert len(body["links"]) == MAX_TREE_NODES - 1


def test_reading_an_absent_person_is_a_404_with_a_sentence(client) -> None:
    http, _, _ = client

    response = http.get("/api/tree/PER-not-here")

    assert response.status_code == 404
    assert "no live person" in response.json()["message"]


def test_the_person_page_carries_the_timeline_and_keeps_rejections_off_it(client) -> None:
    http, db_path, root = client
    conn = connect(db_path)
    world = World(conn)
    world.lineage(
        Lineage(
            root,
            (world.person("Lopez, Andres"),),
            96,
            ClaimStatus.REJECTED,
            event_date="1900-01-01",
        )
    )
    conn.close()

    body = http.get(f"/api/person/{root}").json()

    years = [entry["anchor_year"] for entry in body["timeline"]["entries"]]
    assert years == sorted(years)
    assert 1900 not in years
    assert body["timeline"]["rejected"][0]["anchor_year"] == 1900
    assert body["timeline"]["witness_count"] >= 1
    assert body["person"]["label"] == "Aurora Outeiro"


def test_reading_a_tree_writes_nothing(tmp_path: Path) -> None:
    """SPEC §6 rule 1: a read path is not a second way to make a conclusion."""
    db_path = tmp_path / "read.db"
    init_database(db_path)
    conn = connect(db_path)
    root = build_family(World(conn)).root
    conn.commit()
    before = counts(conn)
    conn.close()

    http = TestClient(create_app(db_path))
    http.get(f"/api/tree/{root}")
    http.get(f"/api/person/{root}")
    http.get(f"/api/tree/{root}?include_unproven=true&generations=6")

    conn = connect(db_path)
    after = counts(conn)
    conn.close()

    assert after == before


def test_the_tree_router_is_not_a_place_to_decide(client) -> None:
    """Every write verb the tree surface offers is refused, not silently accepted."""
    http, _, root = client

    for method in ("post", "put", "patch", "delete"):
        response = http.request(method, f"/api/tree/{root}")
        assert response.status_code in (405, 404), f"{method} was accepted by a read-only route"

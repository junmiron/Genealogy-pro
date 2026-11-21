"""Unit tests for direct tree authoring service."""

from pathlib import Path

from genealogy_pro.app.tree_authoring import (
    create_person_canvas,
    link_parent_child,
    link_spouses,
)
from genealogy_pro.domain.graph import LineageRole
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.graph_store_sqlite import SqliteGraphStore
from genealogy_pro.storage.migrator import init_database


def test_create_person_and_parent_child_link(tmp_path: Path) -> None:
    db_path = tmp_path / "tree.db"
    init_database(db_path)
    conn = connect(db_path)

    # 1. Create father
    father = create_person_canvas(
        conn,
        given_name="Manuel",
        surname="Miron",
        sex="M",
        birth_year=1910,
        death_year=1980,
    )
    assert father.normalized_name == "Miron, Manuel"

    # 2. Create child
    child = create_person_canvas(
        conn,
        given_name="Arnoldo",
        surname="Miron",
        sex="M",
        birth_year=1945,
    )
    assert child.normalized_name == "Miron, Arnoldo"

    # 3. Link father -> child
    claim = link_parent_child(conn, child_id=child.id, parent_id=father.id)
    assert claim.subject_person_id == child.id

    # 4. Verify graph traversal finds the parent!
    graph_store = SqliteGraphStore(conn)
    parents = graph_store.parents_of(child.id, statuses=("HYPOTHESIS", "PROVEN"))
    assert len(parents) == 1
    assert parents[0].parent_id == father.id
    assert parents[0].role is LineageRole.FATHER

    # 5. Create mother and link
    mother = create_person_canvas(
        conn,
        given_name="Rosa",
        surname="Garcia",
        sex="F",
        birth_year=1915,
    )
    link_parent_child(conn, child_id=child.id, parent_id=mother.id)
    link_spouses(conn, person_a_id=father.id, person_b_id=mother.id, marriage_year=1938)

    parents_both = graph_store.parents_of(child.id, statuses=("HYPOTHESIS", "PROVEN"))
    assert len(parents_both) == 2
    parent_ids = {p.parent_id for p in parents_both}
    assert father.id in parent_ids
    assert mother.id in parent_ids

    conn.close()

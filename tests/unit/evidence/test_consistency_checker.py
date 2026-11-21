"""Unit tests for TreeConsistencyChecker."""

from pathlib import Path

from genealogy_pro.app.tree_authoring import (
    create_person_canvas,
    link_parent_child,
)
from genealogy_pro.evidence.consistency_checker import TreeConsistencyChecker
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


def test_consistency_checker_flags_anomalies(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_database(db_path)
    conn = connect(db_path)

    # 1. Person died before birth
    create_person_canvas(
        conn,
        given_name="Anomalous",
        surname="Person",
        birth_year=1900,
        death_year=1880,
    )

    # 2. Mother too young (born 1900, child born 1908)
    mother = create_person_canvas(
        conn,
        given_name="Young",
        surname="Mother",
        sex="F",
        birth_year=1900,
    )
    child = create_person_canvas(
        conn,
        given_name="Early",
        surname="Child",
        birth_year=1908,
    )
    link_parent_child(conn, child_id=child.id, parent_id=mother.id)

    # 3. Mother died before child was born (mother died 1910, child born 1915)
    mother_deceased = create_person_canvas(
        conn,
        given_name="Deceased",
        surname="Mother",
        sex="F",
        birth_year=1880,
        death_year=1910,
    )
    child_late = create_person_canvas(
        conn,
        given_name="Late",
        surname="Child",
        birth_year=1915,
    )
    link_parent_child(conn, child_id=child_late.id, parent_id=mother_deceased.id)

    # Run consistency checker
    checker = TreeConsistencyChecker(conn)
    findings = checker.check_all()

    codes = {f.code for f in findings}
    assert "DEATH_BEFORE_BIRTH" in codes
    assert "PARENT_TOO_YOUNG" in codes
    assert "BORN_AFTER_MOTHER_DEATH" in codes

    conn.close()

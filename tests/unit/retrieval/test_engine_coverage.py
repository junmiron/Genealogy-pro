"""Additional coverage for retrieval/engine.py guard clauses (SPEC §11 floor)."""

from __future__ import annotations

import pytest

from genealogy_pro.retrieval.engine import _rows_with_vectors
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "test.db"
    init_database(path)
    conn = connect(path)
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?,?,?,?)",
        ("strata", "Strata", "manual", "2026-01-01T00:00:00"),
    )
    bad_bytes = bytes([0, 1, 2, 3])
    conn.execute(
        "INSERT INTO source (id, provider_id, title, citation, embedding, retrieved_at, "
        "created_at, tier) VALUES (?,?,?,?,?,?,?,?)",
        (
            "SRC-BAD",
            "strata",
            "Title",
            "Citation",
            bad_bytes,
            "2026-01-01T00:00:00",
            "2026-01-01T00:00:00",
            1,
        ),
    )
    conn.commit()
    conn.close()
    return path


def test_rows_with_vectors_skips_invalid_bytes(db):
    conn = connect(db)
    rows = _rows_with_vectors(conn)
    ids = [r["id"] for r in rows]
    assert "SRC-BAD" not in ids
    conn.close()

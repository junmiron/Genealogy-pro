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
    bad_bytes = bytes([0, 1, 2])  # not a whole float32: not an embedding at any width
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


def test_embed_query_without_a_model_returns_none(monkeypatch):
    from genealogy_pro.retrieval import engine  # noqa: PLC0415

    class Broken:
        def __init__(self):
            raise RuntimeError("no extra")

    monkeypatch.setattr(engine, "EmbeddingStore", Broken)
    assert engine._embed_query("q", enabled=True, has_vectors=True) is None


def test_the_token_budget_falls_back_when_preflight_raises(monkeypatch):
    from genealogy_pro.retrieval import engine  # noqa: PLC0415

    def boom(base_url):
        raise OSError("server down")

    monkeypatch.setattr(engine, "preflight", boom)
    assert engine.get_token_budget("http://stub") == engine.DEFAULT_TOKEN_BUDGET


def test_a_query_with_no_searchable_terms_finds_nothing(db):
    from genealogy_pro.retrieval import engine  # noqa: PLC0415

    conn = connect(db)
    assert engine.lexical_hits(conn, "!!! ???") == []
    conn.close()

"""Additional coverage for migration/__init__.py with data (SPEC §11 floor)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from genealogy_pro.migration import (
    chain_migration_clusters,
    corridor,
    migration_timeline,
)
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


def _seed(db):
    conn = connect(db)
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?,?,?)",
        ("PER-00000001", "Alice", "2026-01-01T00:00:00"),
    )
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?,?,?,?)",
        ("strata", "Strata", "manual", "2026-01-01T00:00:00"),
    )
    # A passenger manifest source with evidence
    conn.execute(
        "INSERT INTO source (id, provider_id, title, citation, source_type, created_or_published, retrieved_at, created_at, tier) VALUES (?,?,?,?,?,?,?,?,?)",  # noqa: E501
        (
            "SRC-MANIFEST",
            "strata",
            "Manifest",
            "citation",
            "passenger_manifest",
            "1884",
            "2026-01-01T00:00:00",
            "2026-01-01T00:00:00",
            1,
        ),
    )
    conn.execute(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at) VALUES (?,?,?,?,?)",  # noqa: E501
        (
            "EVI-001",
            "SRC-MANIFEST",
            "record",
            "Alice, Galicia -> Buenos Aires, 1884",
            "2026-01-01T00:00:00",
        ),
    )
    # A second passenger for clustering
    conn.execute(
        "INSERT INTO source (id, provider_id, title, citation, source_type, created_or_published, retrieved_at, created_at, tier) VALUES (?,?,?,?,?,?,?,?,?)",  # noqa: E501
        (
            "SRC-MANIFEST2",
            "strata",
            "Manifest2",
            "citation2",
            "passenger_manifest",
            "1884",
            "2026-01-01T00:00:00",
            "2026-01-01T00:00:00",
            1,
        ),
    )
    conn.execute(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at) VALUES (?,?,?,?,?)",  # noqa: E501
        (
            "EVI-002",
            "SRC-MANIFEST2",
            "record",
            "Bob, Galicia -> Buenos Aires, 1884",
            "2026-01-01T00:00:00",
        ),
    )
    conn.commit()
    conn.close()


def test_corridor_with_data():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    _seed(db)
    result = corridor(db)
    assert len(result) >= 1
    assert result[0].origin == "Galicia"
    assert result[0].destination == "Buenos"


def test_chain_migration_clusters_with_data():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    _seed(db)
    result = chain_migration_clusters(db)
    assert len(result) >= 1
    assert result[0].size >= 2


def test_migration_timeline_with_data():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    _seed(db)
    result = migration_timeline(db, "Alice")
    assert result.person_id == "Alice"
    assert len(result.events) >= 1

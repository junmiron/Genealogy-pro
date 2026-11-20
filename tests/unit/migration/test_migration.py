"""Unit tests for migration/__init__.py (M5)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from genealogy_pro.migration import (
    chain_migration_clusters,
    corridor,
    migration_timeline,
)
from genealogy_pro.storage.migrator import init_database


def test_corridor_empty():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    result = corridor(db)
    assert result == []


def test_chain_migration_clusters_empty():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    result = chain_migration_clusters(db)
    assert result == []


def test_migration_timeline_empty():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    result = migration_timeline(db, "PER-00000001")
    assert result.person_id == "PER-00000001"
    assert result.events == ()

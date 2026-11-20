"""Unit tests for fan/__init__.py (M5)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from genealogy_pro.fan import (
    Community,
    EgoNetwork,
    band_for_score,
    communities,
    ego_network,
    extract_associates,
)
from genealogy_pro.storage.migrator import init_database


def test_band_for_score():
    assert band_for_score(95) == "proven"
    assert band_for_score(90) == "proven"
    assert band_for_score(85) == "highly_likely"
    assert band_for_score(70) == "probable"
    assert band_for_score(50) == "possible"
    assert band_for_score(0) == "speculative"
    assert band_for_score(49) == "speculative"


def test_extract_associates_empty_db():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    result = extract_associates(db)
    assert result == []


def test_ego_network_empty():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    net = ego_network(db, "PER-00000001", depth=2)
    assert net.root_person_id == "PER-00000001"
    assert net.depth == 2
    assert net.associates == ()


def test_communities_empty():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    result = communities(db)
    assert result == []

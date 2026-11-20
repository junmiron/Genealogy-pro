"""Additional coverage for fan/__init__.py with data (SPEC §11 floor)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from genealogy_pro.fan import communities, ego_network, extract_associates
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


def _seed(db):
    conn = connect(db)
    # Insert two persons
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?,?,?)",
        ("PER-00000001", "Alice", "2026-01-01T00:00:00"),
    )
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?,?,?)",
        ("PER-00000002", "Bob", "2026-01-01T00:00:00"),
    )
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?,?,?)",
        ("PER-00000003", "Carol", "2026-01-01T00:00:00"),
    )
    # Insert a claim with witness role
    conn.execute(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, score, created_at) VALUES (?,?,?,?,?,?)",  # noqa: E501
        ("CLM-001", "baptism", "PER-00000001", "HYPOTHESIS", 80, "2026-01-01T00:00:00"),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-001", "PER-00000001", "child"),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-001", "PER-00000002", "witness"),
    )
    # Second claim sharing the same witness (repetition)
    conn.execute(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, score, created_at) VALUES (?,?,?,?,?,?)",  # noqa: E501
        ("CLM-002", "baptism", "PER-00000001", "HYPOTHESIS", 80, "2026-01-01T00:00:00"),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-002", "PER-00000001", "child"),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-002", "PER-00000002", "witness"),
    )
    # Claim where the associate is the subject person (should be skipped)
    conn.execute(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, score, created_at) VALUES (?,?,?,?,?,?)",  # noqa: E501
        ("CLM-003", "baptism", "PER-00000003", "HYPOTHESIS", 80, "2026-01-01T00:00:00"),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-003", "PER-00000003", "witness"),
    )
    # Tombstoned claim (subject_rows empty -> skip)
    conn.execute(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, score, created_at, tombstoned_at) VALUES (?,?,?,?,?,?,?)",  # noqa: E501
        (
            "CLM-004",
            "baptism",
            "PER-00000001",
            "HYPOTHESIS",
            80,
            "2026-01-01T00:00:00",
            "2026-01-02T00:00:00",
        ),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-004", "PER-00000002", "witness"),
    )
    # Triangle for community detection: A-B, B-C, C-A
    conn.execute(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, score, created_at) VALUES (?,?,?,?,?,?)",  # noqa: E501
        ("CLM-005", "baptism", "PER-00000002", "HYPOTHESIS", 80, "2026-01-01T00:00:00"),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-005", "PER-00000002", "child"),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-005", "PER-00000003", "witness"),
    )
    conn.execute(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, score, created_at) VALUES (?,?,?,?,?,?)",  # noqa: E501
        ("CLM-006", "baptism", "PER-00000003", "HYPOTHESIS", 80, "2026-01-01T00:00:00"),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-006", "PER-00000003", "child"),
    )
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?,?,?)",
        ("CLM-006", "PER-00000001", "witness"),
    )
    conn.commit()
    conn.close()


def test_extract_associates_with_data():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    _seed(db)
    result = extract_associates(db)
    assert len(result) >= 1
    assert result[0].person_a_id == "PER-00000001"
    assert result[0].person_b_id == "PER-00000002"
    assert result[0].score == 100  # 2 of 2 sources


def test_ego_network_with_data():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    _seed(db)
    net = ego_network(db, "PER-00000001", depth=1)
    assert len(net.associates) >= 1
    assert net.root_person_id == "PER-00000001"


def test_communities_with_data():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "test.db"
    init_database(db)
    _seed(db)
    result = communities(db)
    assert len(result) >= 1
    assert result[0].size >= 2

"""`GET /api/coverage` (Task 1.17; SPEC §9, §14 acceptance 1a).

Thin on purpose: the route serialises what `app.coverage_view` computed and adds nothing. SPEC §1
says no surface decides what "proven" means, and a dashboard that re-derived coverage in JSON would
be a second opinion on the same number.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.coverage_view import render_coverage
from genealogy_pro.app.main import create_app
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, ProviderKind, SourceTier
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

MOMENT = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def corpus(tmp_path: Path) -> Iterator[tuple[TestClient, sqlite3.Connection]]:
    """One person cited only to somebody else's tree -- the shape a MyHeritage import gives."""
    database = tmp_path / "coverage.db"
    init_database(database)
    conn = connect(database)
    conn.execute("BEGIN")
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        ("PRV-1", "ARCHIP", str(ProviderKind.RECORDS), MOMENT.isoformat()),
    )
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at, updated_at) VALUES (?, ?, ?, ?)",
        ("PER-1", "unplaced, person", MOMENT.isoformat(), MOMENT.isoformat()),
    )
    conn.execute(
        "INSERT INTO source (id, title, citation, source_type, tier, provider_id, retrieved_at,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "SRC-1",
            "A tree",
            "A tree",
            "GEDCOM",
            SourceTier.USER_GENERATED_TREE.value,
            "PRV-1",
            MOMENT.isoformat(),
            MOMENT.isoformat(),
        ),
    )
    conn.execute(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        ("EVI-1", "SRC-1", "birth_date", "tree entry", MOMENT.isoformat()),
    )
    conn.execute(
        "INSERT INTO claim (id, subject_person_id, claim_type, status, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            "CLM-1",
            "PER-1",
            ClaimType.BIRTH.value,
            ClaimStatus.HYPOTHESIS.value,
            MOMENT.isoformat(),
            MOMENT.isoformat(),
        ),
    )
    conn.execute(
        "INSERT INTO claim_support (claim_id, evidence_id, quality, created_at) "
        "VALUES (?, ?, ?, ?)",
        ("CLM-1", "EVI-1", 2, MOMENT.isoformat()),
    )
    conn.commit()
    try:
        yield TestClient(create_app(database)), conn
    finally:
        conn.close()


def test_coverage_json_reports_the_headline_and_the_gaps(corpus) -> None:
    client, _ = corpus
    response = client.get("/api/coverage")
    assert response.status_code == 200
    payload = response.json()
    assert payload["headline"] == (
        "source coverage: 0 of 1 people have a conclusion backed by a source "
        "this tool can treat as proof; 1 do not"
    )
    assert payload["people_with_any_source"] == 1
    assert payload["people_with_authority_source"] == 0
    assert payload["people_with_gaps"] == 1
    gap = payload["gaps"][0]
    assert gap["person_id"] == "PER-1"
    assert gap["gaps"] == ["no_source", "no_birth_date", "no_death_record", "no_place"]
    assert all(step for step in gap["advice"])


def test_the_gap_limit_bounds_the_list_not_the_count(corpus) -> None:
    client, _ = corpus
    assert len(client.get("/api/coverage?limit=0").json()["gaps"]) == 1
    assert client.get("/api/coverage?limit=1").json()["people_with_gaps"] == 1
    assert client.get("/api/coverage?limit=-1").status_code == 422


def test_the_headline_recomputes_when_a_real_source_is_entered(corpus) -> None:
    """The report reads live rows, so the dashboard is never frozen at import time."""
    client, conn = corpus
    assert client.get("/api/coverage").json()["people_with_authority_source"] == 0

    conn.execute("BEGIN")
    conn.execute("UPDATE source SET tier = ? WHERE id = 'SRC-1'", (SourceTier.PRIMARY.value,))
    conn.commit()

    payload = client.get("/api/coverage").json()
    assert payload["people_with_authority_source"] == 1
    assert payload["unsourced_people"] == 0
    assert "no_source" not in payload["gaps"][0]["gaps"]


def test_the_api_and_the_terminal_print_the_same_headline(corpus) -> None:
    """One loader, two surfaces (SPEC §1: no surface decides anything on its own)."""
    client, conn = corpus
    assert client.get("/api/coverage").json()["headline"] == render_coverage(conn).splitlines()[0]


def test_health_and_coverage_answer_without_the_ai_bridge(corpus) -> None:
    """SPEC §14 acceptance 7: with LM Studio off, the rest of the app still answers."""
    client, _ = corpus
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/coverage").status_code == 200

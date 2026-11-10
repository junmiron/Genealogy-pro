"""`gpro coverage` (Task 1.17; SPEC §14 acceptance 1a; SPEC §8: every capability from a terminal).

The CLI and the API call the same function on purpose. Two surfaces that compute coverage
separately drift, and a dashboard that says one thing while a terminal says another is a bug a
researcher discovers at the worst possible moment: when they are deciding where to spend a day in
an archive.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, SourceTier
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

NOW = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)


def seeded(db_path: Path) -> sqlite3.Connection:
    init_database(db_path)
    conn = connect(db_path)
    conn.execute("BEGIN")
    for person_id in ("PER-1", "PER-2", "PER-3"):
        conn.execute(
            "INSERT INTO person (id, normalized_name, created_at, updated_at) VALUES (?,?,?,?)",
            (person_id, person_id, NOW.isoformat(), NOW.isoformat()),
        )
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?,?,?,?)",
        ("PRV-1", "ARCHIP", 1, NOW.isoformat()),
    )
    conn.execute(
        "INSERT INTO source (id, title, citation, source_type, tier, provider_id, retrieved_at,"
        " created_at) VALUES (?,?,?,?,?,?,?,?)",
        (
            "SRC-1",
            "Someone's tree",
            "Someone's tree",
            "GEDCOM",
            SourceTier.USER_GENERATED_TREE.value,
            "PRV-1",
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )
    conn.execute(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at)"
        " VALUES (?,?,?,?,?)",
        ("EVI-1", "SRC-1", "birth_date", "tree entry", NOW.isoformat()),
    )
    conn.execute(
        "INSERT INTO claim (id, subject_person_id, claim_type, status, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?)",
        (
            "CLM-1",
            "PER-1",
            ClaimType.BIRTH.value,
            ClaimStatus.HYPOTHESIS.value,
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )
    conn.execute(
        "INSERT INTO claim_support (claim_id, evidence_id, quality, created_at) VALUES (?,?,?,?)",
        ("CLM-1", "EVI-1", 2, NOW.isoformat()),
    )
    conn.commit()
    conn.close()
    return conn


def test_coverage_reads_the_headline_and_the_ranked_gaps(tmp_path: Path, capsys) -> None:
    seeded(tmp_path / "c.db")
    code = main(["coverage", "--db", str(tmp_path / "c.db")])
    printed = capsys.readouterr().out
    assert code == EXIT_OK
    assert "source coverage: 0 of 3 people" in printed
    assert "no source, no birth date, no death record, no place" in printed
    assert "next: find one primary source" in printed
    assert "3 person(s) with at least one" in printed


def test_the_gap_list_is_bounded_and_says_it_is(tmp_path: Path, capsys) -> None:
    seeded(tmp_path / "c.db")
    code = main(["coverage", "--db", str(tmp_path / "c.db"), "--limit", "1"])
    printed = capsys.readouterr().out
    assert code == EXIT_OK
    assert "PER-1" in printed
    assert "PER-2" not in printed
    assert "2 more" in printed


def test_json_and_prose_report_the_same_numbers(tmp_path: Path, capsys) -> None:
    seeded(tmp_path / "c.db")
    code = main(["coverage", "--db", str(tmp_path / "c.db"), "--json", "--limit", "2"])
    payload = json.loads(capsys.readouterr().out)
    assert code == EXIT_OK
    assert payload["total_people"] == 3
    assert payload["people_with_authority_source"] == 0
    assert payload["people_with_any_source"] == 1
    assert payload["unsourced_people"] == 3
    assert len(payload["gaps"]) == 2
    assert payload["gaps"][0]["person_id"] == "PER-1"
    assert payload["gaps"][0]["gaps"] == [
        "no_source",
        "no_birth_date",
        "no_death_record",
        "no_place",
    ]
    assert payload["gaps"][0]["advice"]
    assert not any("%" in line for line in payload["headline"])


def test_a_missing_database_exits_with_the_io_code(tmp_path: Path, capsys) -> None:
    code = main(["coverage", "--db", str(tmp_path / "nothing.db")])
    assert code == EXIT_FAILURE
    assert "no database at" in capsys.readouterr().err

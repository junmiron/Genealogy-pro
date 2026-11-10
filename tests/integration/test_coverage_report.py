"""Coverage over live rows: who is sourced, who is not, and what changes when a source arrives.

The report is recomputed on every read (Task 1.17; SPEC §14 acceptance 1a, mapping doc §9). A gap
report frozen at import time would contradict SPEC §6 rule 4 the moment a record is retired: the
dashboard would still claim coverage for a source that no longer exists.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from genealogy_pro.app.coverage_view import load_coverage, render_coverage
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, EvidenceType, SourceTier
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

NOW = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
TREE = SourceTier.USER_GENERATED_TREE.value
# A civil register is a PRIMARY source: issued by an authority, so it can carry the proof gate
# on its own (SPEC §5). The enum carries the tier, not the issuing body.
AUTHORITY = SourceTier.PRIMARY.value


def seeded(db_path: Path) -> sqlite3.Connection:
    init_database(db_path)
    conn = connect(db_path)
    conn.execute("BEGIN")
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at, updated_at) VALUES (?,?,?,?)",
        ("PER-1", "sanchez, manuel", NOW.isoformat(), NOW.isoformat()),
    )
    conn.execute(
        "INSERT INTO person (id, given_name, surname, normalized_name, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?)",
        ("PER-2", "Manuel", "Sanchez", "sanchez, manuel", NOW.isoformat(), NOW.isoformat()),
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
            "MyHeritage tree",
            "MyHeritage tree",
            "GEDCOM",
            TREE,
            "PRV-1",
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )
    conn.execute(
        "INSERT INTO source (id, title, citation, source_type, tier, provider_id, retrieved_at,"
        " created_at) VALUES (?,?,?,?,?,?,?,?)",
        (
            "SRC-2",
            "Birth certificate",
            "Birth certificate, civil register",
            "Civil registration",
            AUTHORITY,
            "PRV-1",
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )
    conn.execute(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at)"
        " VALUES (?,?,?,?,?)",
        ("EVI-1", "SRC-1", EvidenceType.BIRTH_DATE.value, "tree entry", NOW.isoformat()),
    )
    conn.execute(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at)"
        " VALUES (?,?,?,?,?)",
        ("EVI-2", "SRC-2", EvidenceType.BIRTH_DATE.value, "born 11 June 1852", NOW.isoformat()),
    )
    # PER-1: one hypothesis, cited only to somebody else's tree.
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
    # PER-2: born with a date, died with a record, at a named place, from a civil register.
    conn.execute(
        "INSERT INTO place (id, label, label_folded, created_at) VALUES (?,?,?,?)",
        ("PLC-1", "Ourense", "ourense", NOW.isoformat()),
    )
    conn.execute(
        "INSERT INTO claim (id, subject_person_id, claim_type, event_date, place_id, status,"
        " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        (
            "CLM-2",
            "PER-2",
            ClaimType.BIRTH.value,
            "1852-06-11",
            "PLC-1",
            ClaimStatus.HYPOTHESIS.value,
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )
    conn.execute(
        "INSERT INTO claim (id, subject_person_id, claim_type, event_date, status,"
        " created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        (
            "CLM-3",
            "PER-2",
            ClaimType.DEATH.value,
            "1921-02-03",
            ClaimStatus.HYPOTHESIS.value,
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )
    conn.execute(
        "INSERT INTO claim_support (claim_id, evidence_id, quality, created_at) VALUES (?,?,?,?)",
        ("CLM-2", "EVI-2", 3, NOW.isoformat()),
    )
    conn.execute(
        "INSERT INTO claim_support (claim_id, evidence_id, quality, created_at) VALUES (?,?,?,?)",
        ("CLM-3", "EVI-2", 3, NOW.isoformat()),
    )
    conn.commit()
    return conn


def test_a_tree_citation_is_not_coverage_and_a_register_is(tmp_path: Path) -> None:
    conn = seeded(tmp_path / "c.db")
    try:
        report = load_coverage(conn)
        assert report.total_people == 2
        assert report.people_with_authority_source == 1
        assert report.unsourced_people == 1
        assert report.people_with_any_source == 2
        # The unsourced person is listed first, with every gap they have.
        assert report.gaps[0].person_id == "PER-1"
        assert report.gaps[0].gaps == ("no_source", "no_birth_date", "no_death_record", "no_place")
        # PER-2 is covered on every axis, so the report lists only the person who is not.
        assert len(report.gaps) == 1
        assert report.headline.startswith("source coverage:")
        assert "%" not in report.headline
    finally:
        conn.close()


def test_coverage_moves_when_the_source_the_researcher_finds_is_entered(tmp_path: Path) -> None:
    """The report is read from live rows, so a new source changes the headline immediately."""
    conn = seeded(tmp_path / "c.db")
    try:
        assert load_coverage(conn).unsourced_people == 1
        conn.execute(
            "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at)"
            " VALUES (?,?,?,?,?)",
            (
                "EVI-3",
                "SRC-2",
                EvidenceType.DEATH_DATE.value,
                "same certificate, second citation",
                NOW.isoformat(),
            ),
        )
        conn.execute(
            "INSERT INTO claim_support (claim_id, evidence_id, quality, created_at) "
            "VALUES (?,?,?,?)",
            ("CLM-1", "EVI-3", 3, NOW.isoformat()),
        )
        conn.commit()
        assert load_coverage(conn).unsourced_people == 0
        assert load_coverage(conn).gaps[0].person_id == "PER-1"
        assert load_coverage(conn).gaps[0].gaps == ("no_birth_date", "no_death_record", "no_place")
    finally:
        conn.close()


def test_a_retired_source_stops_counting_as_coverage(tmp_path: Path) -> None:
    """SPEC §6 rule 4: nothing live may rest on a retired record, including a headline number."""
    conn = seeded(tmp_path / "c.db")
    try:
        conn.execute("BEGIN")
        conn.execute("UPDATE source SET tombstoned_at = ? WHERE id = 'SRC-2'", (NOW.isoformat(),))
        conn.commit()
        report = load_coverage(conn)
        assert report.people_with_authority_source == 0
        assert report.unsourced_people == 2
        assert "no_source" in report.gaps[1].gaps
    finally:
        conn.close()


def test_a_rejected_claim_does_not_make_somebody_sourced(tmp_path: Path) -> None:
    conn = seeded(tmp_path / "c.db")
    try:
        conn.execute(
            "INSERT INTO claim (id, subject_person_id, claim_type, status, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?)",
            (
                "CLM-4",
                "PER-1",
                ClaimType.DEATH.value,
                ClaimStatus.REJECTED.value,
                NOW.isoformat(),
                NOW.isoformat(),
            ),
        )
        conn.execute(
            "INSERT INTO claim_support (claim_id, evidence_id, quality, created_at) "
            "VALUES (?,?,?,?)",
            ("CLM-4", "EVI-2", 3, NOW.isoformat()),
        )
        conn.commit()
        report = load_coverage(conn)
        assert report.people_with_authority_source == 1  # PER-2 only; PER-1's death is rejected
        assert "no_death_record" in report.gaps[0].gaps
    finally:
        conn.close()


def test_a_person_with_no_conclusions_at_all_is_ranked_as_fully_unsourced(tmp_path: Path) -> None:
    conn = seeded(tmp_path / "c.db")
    try:
        conn.execute(
            "INSERT INTO person (id, normalized_name, created_at, updated_at) VALUES (?,?,?,?)",
            ("PER-3", "unknown, ", NOW.isoformat(), NOW.isoformat()),
        )
        conn.commit()
        report = load_coverage(conn)
        assert report.total_people == 3
        assert report.gaps[0].person_id == "PER-1"  # id order among equally unsourced people
        gaps = {gap.person_id: gap.gaps for gap in report.gaps}
        assert gaps["PER-3"] == ("no_source", "no_birth_date", "no_death_record", "no_place")
        # The label falls back to something printable for a person with no recorded name.
        assert any(gap.label for gap in report.gaps)
    finally:
        conn.close()


def test_an_empty_database_says_so_rather_than_crash(tmp_path: Path) -> None:
    init_database(tmp_path / "empty.db")
    conn = connect(tmp_path / "empty.db")
    try:
        report = load_coverage(conn)
        assert report.total_people == 0
        assert report.gaps == ()
        assert "nothing imported yet" in render_coverage(conn)
    finally:
        conn.close()

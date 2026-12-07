from __future__ import annotations

import sqlite3
from pathlib import Path

from genealogy_pro.app.bulk_import import run_bulk_import
from genealogy_pro.storage.migrator import default_migrations, migrate


def _make_db(tmp_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(tmp_path / "test.db")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, default_migrations())
    return conn


def _seed_person(
    conn: sqlite3.Connection, person_id: str, name: str, birth_year: int | None = None
) -> None:
    conn.execute(
        "INSERT INTO person (id, given_name, surname, birth_year, normalized_name, created_at, updated_at) "  # noqa: E501
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            person_id,
            name,
            "",
            birth_year,
            name.lower(),
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()


def test_bulk_import_selected_person_creates_proposals_and_skips_duplicate(
    tmp_path: Path, monkeypatch
) -> None:
    conn = _make_db(tmp_path)
    _seed_person(conn, "person-1", "John Smith", 1901)
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.jpg").write_bytes(b"fake-jpg-1")
    (folder / "nested").mkdir()
    (folder / "nested" / "b.png").write_bytes(b"fake-png-1")
    (folder / "note.txt").write_text("ignore me", encoding="utf-8")

    from genealogy_pro.app import document_intake as intake_mod  # noqa: PLC0415

    calls = {"n": 0}

    def fake_ingest_document(self, file_path, **kwargs):
        calls["n"] += 1
        media_id = f"media-{calls['n']}"
        source_id = f"source-{calls['n']}"
        pid = f"prop-{calls['n']}"
        conn.execute(
            "INSERT OR IGNORE INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
            ("manual", "manual", "manual", "2026-01-01T00:00:00+00:00"),
        )
        conn.execute(
            "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",  # noqa: E501
            (
                source_id,
                "manual",
                "s",
                "citation",
                "2026-01-01T00:00:00+00:00",
                2,
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.execute(
            "INSERT INTO media_object (id, path, sha256, mime_type, created_at) VALUES (?, ?, ?, ?, ?)",  # noqa: E501
            (
                media_id,
                str(file_path),
                ("a" * 63) + str(calls["n"]),
                "image/jpeg",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.execute(
            "INSERT INTO proposed_evidence (id, source_id, subject_person_id, claim_type, extracted_text, model_id, prompt_hash, status, media_id, created_at, updated_at) "  # noqa: E501
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)",
            (
                pid,
                source_id,
                kwargs.get("subject_person_id"),
                "BIRTH",
                "Nacimiento 1901 Juan",
                "m",
                "0" * 64,
                media_id,
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.commit()
        return type(
            "R",
            (),
            {
                "media_id": media_id,
                "source_id": source_id,
                "transcription": "Nacimiento 1901 Juan",
                "proposal_ids": [pid],
            },
        )()

    monkeypatch.setattr(intake_mod.LocalDocumentIntake, "ingest_document", fake_ingest_document)

    res = run_bulk_import(
        conn, folder_path=folder, mode="selected_person", subject_person_id="person-1"
    )
    assert res.files_discovered == 2
    assert res.files_processed == 2
    assert res.proposals_created == 2
    assert res.duplicates_skipped == 0
    assert res.failed == 0

    # rerun skips duplicates
    res2 = run_bulk_import(
        conn, folder_path=folder, mode="selected_person", subject_person_id="person-1"
    )
    assert res2.files_discovered == 2
    assert res2.duplicates_skipped == 2
    assert res2.proposals_created == 0

    # manifest rows exist
    runs = conn.execute("SELECT COUNT(*) FROM bulk_import_run").fetchone()[0]
    items = conn.execute("SELECT COUNT(*) FROM bulk_import_item").fetchone()[0]
    proposals = conn.execute(
        "SELECT COUNT(*) FROM proposed_evidence WHERE batch_run_id IS NOT NULL"
    ).fetchone()[0]
    assert runs == 2
    assert items == 4
    assert proposals == 2
    conn.close()


def test_bulk_import_match_existing_creates_uncertain_pair(tmp_path: Path, monkeypatch) -> None:
    conn = _make_db(tmp_path)
    _seed_person(conn, "person-1", "John Smith", 1901)
    _seed_person(conn, "person-2", "John Smith", 1901)
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.jpg").write_bytes(b"fake-jpg-2")

    from genealogy_pro.app import document_intake as intake_mod  # noqa: PLC0415

    def fake_ingest_document(self, file_path, **kwargs):
        conn.execute(
            "INSERT OR IGNORE INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
            ("manual", "manual", "manual", "2026-01-01T00:00:00+00:00"),
        )
        conn.execute(
            "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",  # noqa: E501
            (
                "s1",
                "manual",
                "s",
                "citation",
                "2026-01-01T00:00:00+00:00",
                2,
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.execute(
            "INSERT INTO media_object (id, path, sha256, mime_type, created_at) VALUES (?, ?, ?, ?, ?)",  # noqa: E501
            ("m1", str(file_path), "b" * 64, "image/jpeg", "2026-01-01T00:00:00+00:00"),
        )
        conn.commit()
        return type(
            "R",
            (),
            {
                "media_id": "m1",
                "source_id": "s1",
                "transcription": "John Smith 1901",
                "proposal_ids": [],
            },
        )()

    monkeypatch.setattr(intake_mod.LocalDocumentIntake, "ingest_document", fake_ingest_document)

    res = run_bulk_import(conn, folder_path=folder, mode="match_existing")
    assert res.proposals_created == 2
    rows = conn.execute("SELECT match_status, match_group_id FROM proposed_evidence").fetchall()
    assert len(rows) == 2
    assert {r["match_status"] for r in rows} == {"uncertain"}
    assert rows[0]["match_group_id"]
    assert rows[0]["match_group_id"] == rows[1]["match_group_id"]
    conn.close()

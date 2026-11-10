"""`capture evidence`: the researcher's keyboard as a source (Task 1.7).

A fact typed from a record page is a document in this schema: it needs a provider (the
researcher), a citation (what they paste or write), an extract (what they quote), and a
conclusion that cites it — which enters as HYPOTHESIS, the review queue's front door.
Nothing hand-entered arrives as proven: SPEC §4 keeps the researcher's own statement under
the same demand as every tree site's — show me the citation.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.capture.evidence import (
    MANUAL_PROVIDER_NAME,
    CaptureError,
    EvidenceOptions,
    add_evidence,
)
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ClaimType, EvidenceType, SourceTier
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository, RepositoryError

STAMP = datetime(2026, 10, 30, 9, 0, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    yield conn
    conn.close()


def insert_person(conn: sqlite3.Connection, name: str = "Aurora Núñez") -> str:
    person = Person(id=new_id(IdPrefix.PERSON), normalized_name=name)
    PersonRepository(conn).create(person, at=STAMP)
    return person.id


def rows(conn: sqlite3.Connection, table: str) -> list[sqlite3.Row]:
    return conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()


def options(person_id: str, **overrides: object) -> EvidenceOptions:
    base: dict[str, object] = {
        "person_id": person_id,
        "claim_type": ClaimType.BIRTH,
        "extracted_text": "Aurora, hija legítima, nació el 3 de enero de 1884",
        "citation": "Acta de bautismo 3-1-1884, parroquia de Cambados",
        "title": "Acta de bautismo, Cambados, 1884",
    }
    base.update(overrides)
    return EvidenceOptions(**base)  # type: ignore[arg-type]


# ---------------------------------------------------------------- the happy path


def test_a_typed_fact_becomes_provider_source_extract_and_conclusion(
    db: sqlite3.Connection,
) -> None:
    person_id = insert_person(db)

    captured = add_evidence(db, options(person_id), at=STAMP)

    provider = rows(db, "provider")[0]
    assert provider["name"] == MANUAL_PROVIDER_NAME
    assert provider["kind"] == "manual"

    source = rows(db, "source")[0]
    assert source["provider_id"] == provider["id"]
    assert source["citation"] == "Acta de bautismo 3-1-1884, parroquia de Cambados"
    assert int(source["tier"]) == int(SourceTier.SECONDARY)

    evidence = rows(db, "evidence")[0]
    assert evidence["source_id"] == source["id"]
    assert evidence["evidence_type"] == EvidenceType.BIRTH_DATE.value
    assert evidence["extracted_text"].startswith("Aurora")

    claim = rows(db, "claim")[0]
    assert claim["id"] == captured.claim_id
    assert claim["claim_type"] == ClaimType.BIRTH.value
    assert claim["subject_person_id"] == person_id
    assert claim["status"] == "HYPOTHESIS"  # the review queue's entry condition
    link = rows(db, "claim_support")[0]
    assert link["claim_id"] == claim["id"] and link["evidence_id"] == evidence["id"]


def test_the_manual_provider_is_created_once_and_reused(db: sqlite3.Connection) -> None:
    person_id = insert_person(db)

    add_evidence(db, options(person_id), at=STAMP)
    second = add_evidence(
        db,
        options(
            person_id,
            extracted_text="falleció el 12 de noviembre de 1951",
            citation="Acta de defunción 12-11-1951, Pontevedra",
            title="Acta de defunción, Pontevedra, 1951",
            claim_type=ClaimType.DEATH,
        ),
        at=STAMP,
    )

    assert len(rows(db, "provider")) == 1
    assert len(rows(db, "source")) == 2
    assert len(rows(db, "claim")) == 2
    assert second.claim_id  # distinct claims, same provider row


def test_citing_the_same_document_again_reuses_the_source_row(db: sqlite3.Connection) -> None:
    person_id = insert_person(db)

    first = add_evidence(db, options(person_id), at=STAMP)
    again = add_evidence(
        db,
        options(
            person_id,
            extracted_text="nació el 3 de enero, y fue bautizada el 5",
            claim_type=ClaimType.BIRTH,
        ),
        at=STAMP,
    )

    assert again.source_id == first.source_id
    assert again.reused_source is True
    assert len(rows(db, "source")) == 1
    assert len(rows(db, "evidence")) == 2


# ---------------------------------------------------------------- refusals


def test_lineage_types_point_at_their_own_entry_point(db: sqlite3.Connection) -> None:
    """parent_child needs role edges; the capture command must not half-write a family."""
    person_id = insert_person(db)
    with pytest.raises(CaptureError, match="role"):
        add_evidence(db, options(person_id, claim_type=ClaimType.PARENT_CHILD), at=STAMP)
    assert len(rows(db, "claim")) == 0
    assert len(rows(db, "provider")) == 0  # refused before anything was written


def test_an_unknown_person_writes_nothing(db: sqlite3.Connection) -> None:
    missing = new_id(IdPrefix.PERSON)
    with pytest.raises(CaptureError, match="no live person"):
        add_evidence(db, options(missing), at=STAMP)
    assert len(rows(db, "provider")) == 0
    assert len(rows(db, "source")) == 0


# ---------------------------------------------------------------- the saved URL


def test_a_saved_record_url_lands_inside_the_citation(db: sqlite3.Connection) -> None:
    """Source has no url column; a citation is where a citation keeps an address."""
    person_id = insert_person(db)
    url = "https://www.familysearch.org/ark:/61903/1:1:ABC123"

    add_evidence(db, options(person_id, url=url), at=STAMP)

    citation = rows(db, "source")[0]["citation"]
    assert url in citation
    assert "2026-10-30" in citation  # the access date travels with the address


def test_a_citation_that_already_carries_the_url_is_not_rewritten(db: sqlite3.Connection) -> None:
    person_id = insert_person(db)
    url = "https://example.test/acta/1"
    citation = f"Acta de bautismo, Cambados. {url}, accedido el 2026-10-29."

    add_evidence(db, options(person_id, url=url, citation=citation), at=STAMP)

    assert rows(db, "source")[0]["citation"] == citation


# ---------------------------------------------------------------- evidence type


def test_the_evidence_type_follows_the_claim_unless_told_otherwise(
    db: sqlite3.Connection,
) -> None:
    person_id = insert_person(db)
    add_evidence(db, options(person_id), at=STAMP)
    add_evidence(
        db,
        options(
            person_id,
            claim_type=ClaimType.MARRIAGE,
            extracted_text="contrajeron matrimonio D. X y Dña. Y",
            citation="Acta de matrimonio 12-2-1905, Cambados",
            title="Acta de matrimonio, Cambados, 1905",
        ),
        at=STAMP,
    )
    add_evidence(
        db,
        options(
            person_id,
            extracted_text="bautizada el 5 de enero de 1884",
            evidence_type=EvidenceType.BIRTH_PLACE,
        ),
        at=STAMP,
    )

    kinds = [row["evidence_type"] for row in rows(db, "evidence")]
    assert kinds == ["birth_date", "marriage_relationship", "birth_place"]


# ---------------------------------------------------------------- the transaction guard


def test_evidence_capture_refuses_a_transaction_it_does_not_own(db: sqlite3.Connection) -> None:
    """`add_evidence` opens its own `BEGIN IMMEDIATE`.

    Inheriting an open transaction would commit a conclusion the caller was still
    deciding, so the guard refuses before a byte of the chain is written.
    """
    person_id = insert_person(db)
    db.execute("BEGIN IMMEDIATE")

    with pytest.raises(RepositoryError, match="its own transaction"):
        add_evidence(db, options(person_id), at=STAMP)

    db.execute("ROLLBACK")
    for table in ("provider", "source", "evidence", "claim"):
        assert rows(db, table) == []
    assert not db.in_transaction


# ---------------------------------------------------------------- CLI


def test_the_cli_writes_the_chain_and_names_the_review_queue(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = tmp_path / "data" / "genealogy.db"
    assert main(["db", "init", "--db", str(db_path)]) == EXIT_OK
    conn = connect(db_path)
    person_id = insert_person(conn)
    conn.close()

    code = main(
        [
            "capture",
            "evidence",
            "--person",
            person_id,
            "--type",
            "birth",
            "--extract",
            "nació el 3 de enero de 1884",
            "--citation",
            "Acta de bautismo, Cambados, 1884",
            "--title",
            "Acta de bautismo, Cambados, 1884",
            "--date",
            "3 Jan 1884",
            "--db",
            str(db_path),
        ]
    )
    assert code == EXIT_OK
    out = capsys.readouterr().out
    assert "CLM-" in out and "HYPOTHESIS" in out and "review" in out

    check = connect(db_path)
    claim = check.execute("SELECT event_date, status FROM claim").fetchone()
    assert claim["event_date"] == "3 Jan 1884"
    assert claim["status"] == "HYPOTHESIS"
    check.close()


def test_the_cli_refuses_a_missing_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "capture",
            "evidence",
            "--person",
            new_id(IdPrefix.PERSON),
            "--type",
            "birth",
            "--extract",
            "x",
            "--citation",
            "y",
            "--title",
            "z",
            "--db",
            str(tmp_path / "absent.db"),
        ]
    )
    assert code == EXIT_FAILURE
    assert "db init" in capsys.readouterr().err

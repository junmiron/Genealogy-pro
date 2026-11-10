"""A media object knows who or what it belongs to (Task 1.7, migration 0007, ADR-015).

The observed export's 30 photos arrived as rows pointing at nothing: no table could say which
person a photograph depicts or which marriage a picture commemorates. This is that table, driven
through the guarded repository: one write, one audit entry, exactly one owner per link, and the
schema itself refusing the shapes a caller must not be able to write even with raw SQL.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import (
    Claim,
    Evidence,
    MediaObject,
    Person,
    Provider,
    Source,
)
from genealogy_pro.domain.enums import ClaimType, EvidenceType, ProviderKind, SourceTier
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage import provenance_log
from genealogy_pro.storage.engine import connect, record_table_names
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    BlockedTombstoneError,
    ClaimRepository,
    EvidenceRepository,
    MediaLinkRepository,
    MediaRepository,
    PersonRepository,
    ProviderRepository,
    RecordNotFoundError,
    SourceRepository,
)

STAMP = datetime(2026, 10, 30, 9, 0, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    yield conn
    conn.close()


# ---------------------------------------------------------------- seeding helpers


def make_person(conn: sqlite3.Connection, name: str = "Aurora Núñez Seoane") -> str:
    person = Person(id=new_id(IdPrefix.PERSON), normalized_name=name)
    PersonRepository(conn).create(person, at=STAMP)
    return person.id


def make_media(conn: sqlite3.Connection, url: str = "https://example.test/a.jpg") -> str:
    media = MediaObject(id=new_id(IdPrefix.MEDIA), mime_type="image/jpeg", url=url)
    MediaRepository(conn).create(media, at=STAMP)
    return media.id


def make_claim(conn: sqlite3.Connection, subject_id: str) -> str:
    """A live marriage claim with one extract behind it — the owner kind FAM photos attach to."""
    provider = Provider(
        id=new_id(IdPrefix.PROVIDER), name="Igrexa de Corme", kind=ProviderKind.RECORDS
    )
    ProviderRepository(conn).create(provider, at=STAMP)
    source = Source(
        id=new_id(IdPrefix.SOURCE),
        provider_id=provider.id,
        title="Rexistro de matrimonios",
        citation="Corme, matrimonios 1888, n.º 41",
        retrieved_at=STAMP,
        tier=SourceTier.PRIMARY,
    )
    SourceRepository(conn).create(source, at=STAMP)
    evidence = Evidence(
        id=new_id(IdPrefix.EVIDENCE),
        source_id=source.id,
        evidence_type=EvidenceType.MARRIAGE_RELATIONSHIP,
        extracted_text="casaron X con Y",
        created_at=STAMP,
    )
    EvidenceRepository(conn).create(evidence, at=STAMP)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.MARRIAGE,
        subject_person_id=subject_id,
    )
    ClaimRepository(conn).create(claim, [evidence.id], at=STAMP)
    return claim.id


def count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def log_count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM provenance_log").fetchone()[0])


# ---------------------------------------------------------------- the table exists


def test_migrated_schema_holds_the_link_table(db: sqlite3.Connection) -> None:
    assert "media_link" in record_table_names(db)


# ---------------------------------------------------------------- happy paths


def test_linking_a_person_writes_once_and_is_audited(db: sqlite3.Connection) -> None:
    links = MediaLinkRepository(db)
    media_id = make_media(db)
    person_id = make_person(db)

    link_id = links.ensure(media_id, person_id=person_id, role="depicts", at=STAMP)
    assert link_id is not None
    assert count(db, "media_link") == 1
    assert log_count(db) == 3  # media + person + link, one entry each

    assert links.ensure(media_id, person_id=person_id, role="depicts", at=STAMP) is None
    assert count(db, "media_link") == 1
    assert log_count(db) == 3  # the duplicate ask wrote nothing, audit included

    row = db.execute("SELECT * FROM media_link").fetchone()
    assert row["id"] == link_id
    assert row["media_id"] == media_id
    assert row["person_id"] == person_id
    assert row["claim_id"] is None
    assert row["role"] == "depicts"


def test_linking_a_claim_carries_the_fam_association(db: sqlite3.Connection) -> None:
    links = MediaLinkRepository(db)
    person_id = make_person(db)
    claim_id = make_claim(db, person_id)
    media_id = make_media(db, url="https://example.test/wedding.jpg")

    link_id = links.ensure(media_id, claim_id=claim_id, role="commemorates", at=STAMP)
    assert link_id is not None
    link = links.get(str(link_id))
    assert link is not None
    assert link.claim_id == claim_id
    assert link.person_id is None
    assert [item.id for item in links.for_claim(claim_id)] == [link_id]


def test_role_dedupes_without_case_so_one_role_stays_one_row(db: sqlite3.Connection) -> None:
    links = MediaLinkRepository(db)
    media_id, person_id = make_media(db), make_person(db)
    assert links.ensure(media_id, person_id=person_id, role="depicts", at=STAMP) is not None
    assert links.ensure(media_id, person_id=person_id, role="Depicts", at=STAMP) is None
    assert count(db, "media_link") == 1


# ---------------------------------------------------------------- refusals


def test_exactly_one_owner_is_enforced_before_any_write(db: sqlite3.Connection) -> None:
    links = MediaLinkRepository(db)
    media_id, person_id = make_media(db), make_person(db)
    with pytest.raises(ValueError, match="exactly one owner"):
        links.ensure(media_id, role="depicts", at=STAMP)
    with pytest.raises(ValueError, match="exactly one owner"):
        links.ensure(
            media_id,
            person_id=person_id,
            claim_id="CLM-00000000-0000-4000-8000-000000000000",
            role="depicts",
            at=STAMP,
        )
    assert count(db, "media_link") == 0


def test_a_link_must_name_how_the_media_relates(db: sqlite3.Connection) -> None:
    links = MediaLinkRepository(db)
    with pytest.raises(ValueError, match="role"):
        links.ensure(make_media(db), person_id=make_person(db), role="   ", at=STAMP)


def test_absent_or_retired_parties_are_refused(db: sqlite3.Connection) -> None:
    links = MediaLinkRepository(db)
    with pytest.raises(RecordNotFoundError, match="media_object"):
        links.ensure(
            "MED-00000000-0000-4000-8000-000000000000",
            person_id=make_person(db),
            role="depicts",
            at=STAMP,
        )
    with pytest.raises(RecordNotFoundError, match="person"):
        links.ensure(
            make_media(db),
            person_id="PER-00000000-0000-4000-8000-000000000000",
            role="depicts",
            at=STAMP,
        )

    media_id = make_media(db)
    db.execute("UPDATE media_object SET tombstoned_at = ?", ("2026-10-30T10:00:00+00:00",))
    with pytest.raises(RecordNotFoundError, match="media_object"):
        links.ensure(media_id, person_id=make_person(db), role="depicts", at=STAMP)


# ---------------------------------------------------------------- reads, retirement, re-link


def test_reads_are_scoped_to_the_owner_and_skip_retired_rows(db: sqlite3.Connection) -> None:
    links = MediaLinkRepository(db)
    media_id = make_media(db)
    first, second = make_person(db, "Aurora"), make_person(db, "Xoán")
    first_link = links.ensure(media_id, person_id=first, role="depicts", at=STAMP)
    assert links.ensure(media_id, person_id=second, role="depicts", at=STAMP) is not None

    assert [link.id for link in links.for_person(first)] == [first_link]
    assert [link.person_id for link in links.for_person(second)] == [second]

    links.tombstone(str(first_link), reason="wrong person", at=STAMP)
    assert links.for_person(first) == ()
    assert links.get(str(first_link)) is None
    assert len(links.for_person(second)) == 1


def test_relinking_after_retirement_mints_a_new_row(db: sqlite3.Connection) -> None:
    links = MediaLinkRepository(db)
    media_id, person_id = make_media(db), make_person(db)
    first = links.ensure(media_id, person_id=person_id, role="depicts", at=STAMP)
    assert first is not None
    links.tombstone(first, reason="detached by mistake", at=STAMP)

    second = links.ensure(media_id, person_id=person_id, role="depicts", at=STAMP)
    assert second is not None and second != first
    assert count(db, "media_link") == 2
    assert len(links.for_person(person_id)) == 1  # one live row, one retired


def test_retiring_a_person_waits_while_links_are_live(db: sqlite3.Connection) -> None:
    links, people = MediaLinkRepository(db), PersonRepository(db)
    person_id = make_person(db)
    links.ensure(make_media(db), person_id=person_id, role="depicts", at=STAMP)

    with pytest.raises(BlockedTombstoneError, match="media link"):
        people.tombstone(person_id, reason="duplicate", at=STAMP)

    link = links.for_person(person_id)[0]
    links.tombstone(link.id, reason="photo detached first", at=STAMP)
    people.tombstone(person_id, reason="duplicate", at=STAMP)
    assert links.for_person(person_id) == ()


def test_every_link_write_lands_in_a_verifiable_chain(db: sqlite3.Connection) -> None:
    links = MediaLinkRepository(db)
    person_id = make_person(db)
    link_id = links.ensure(make_media(db), person_id=person_id, role="depicts", at=STAMP)
    assert link_id is not None
    links.tombstone(link_id, reason="done with it", at=STAMP)

    entries = {
        str(row["entity_id"])
        for row in db.execute(
            "SELECT DISTINCT entity_id FROM provenance_log"
            " WHERE action IN ('created', 'tombstoned')"
        )
    }
    assert link_id in entries
    provenance_log.verify_chain(db)  # raises if any entry broke the hash chain


# ---------------------------------------------------------------- the schema itself refuses


def _raw_link(conn: sqlite3.Connection, **columns: object) -> None:
    names = ", ".join(columns)
    marks = ", ".join("?" for _ in columns)
    conn.execute(f"INSERT INTO media_link ({names}) VALUES ({marks})", tuple(columns.values()))


def _seed_media_pair(db: sqlite3.Connection) -> tuple[str, str]:
    return make_media(db), make_person(db)


def test_raw_sql_cannot_write_a_link_without_one_owner(db: sqlite3.Connection) -> None:
    media_id, person_id = _seed_media_pair(db)
    claim_id = make_claim(db, person_id)
    base = {
        "id": new_id(IdPrefix.MEDIA_LINK),
        "media_id": media_id,
        "role": "depicts",
        "created_at": "x",
    }

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _raw_link(db, **base)  # neither owner
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _raw_link(db, **base, person_id=person_id, claim_id=claim_id)  # both owners at once
    assert count(db, "media_link") == 0


def test_raw_sql_cannot_duplicate_a_live_link_or_blur_its_role(db: sqlite3.Connection) -> None:
    media_id, person_id = _seed_media_pair(db)
    MediaLinkRepository(db).ensure(media_id, person_id=person_id, role="depicts", at=STAMP)
    db.execute("UPDATE media_link SET created_at = 'older'")  # bypass the dedupe lookup entirely

    with pytest.raises(sqlite3.IntegrityError):
        _raw_link(
            db,
            id=new_id(IdPrefix.MEDIA_LINK),
            media_id=media_id,
            person_id=person_id,
            role="DEPICTS",
            created_at="x",
        )

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _raw_link(
            db,
            id=new_id(IdPrefix.MEDIA_LINK),
            media_id=media_id,
            person_id=person_id,
            role=" ",
            created_at="x",
        )


@pytest.mark.parametrize("owner", ["media", "person"])
def test_link_parties_cannot_be_erased_underneath_a_link(
    db: sqlite3.Connection, owner: str
) -> None:
    links = MediaLinkRepository(db)
    media_id, person_id = _seed_media_pair(db)
    links.ensure(media_id, person_id=person_id, role="depicts", at=STAMP)

    table, key = ("media_object", media_id) if owner == "media" else ("person", person_id)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(f"DELETE FROM {table} WHERE id = ?", (key,))


def test_tombstone_refuses_to_close_a_link_that_never_existed(
    db: sqlite3.Connection,
) -> None:
    """A typo in a link id must be a refusal, not a silent success. Retiring what was never there
    would make the audit chain claim an action that never happened (SPEC §6 rule 4)."""
    repo = MediaLinkRepository(db)

    with pytest.raises(RecordNotFoundError, match="media link"):
        repo.tombstone("ML-00000000-0000-0000-0000-000000000000", reason="typo in the id")

    assert db.execute("SELECT count(*) FROM media_link").fetchone()[0] == 0

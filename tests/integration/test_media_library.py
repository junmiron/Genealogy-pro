"""The media library under `data/media/` (Task 1.7, ADR-014/015).

Capture stores bytes the researcher already has, addressed by content: the same scan added
twice is one object, one file, whatever it is named. A URL row from the GEDCOM import can
receive its bytes later — that is the "explicit user action" SPEC §4 promises, and ADR-014
said the real hash lands in place at capture time, never before.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.capture.media import (
    AddedMedia,
    CaptureError,
    CaptureOptions,
    add_file,
    guess_mime,
)
from genealogy_pro.domain.entities import MediaObject, Person
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    MediaLinkRepository,
    MediaRepository,
    PersonRepository,
    RecordNotFoundError,
    RepositoryError,
)

STAMP = datetime(2026, 10, 30, 9, 0, tzinfo=UTC)
JPEG = b"\xff\xd8\xff\xe0 fake jpeg bytes"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    yield conn
    conn.close()


@pytest.fixture
def library(tmp_path: Path) -> Path:
    return tmp_path / "library"


def source_file(tmp_path: Path, name: str = "scan.jpg", data: bytes = JPEG) -> Path:
    source = tmp_path / name
    source.write_bytes(data)
    return source


def media_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM media_object ORDER BY created_at, id").fetchall()


# ---------------------------------------------------------------- storing by content


def test_a_captured_file_lands_in_the_library_addressed_by_its_bytes(
    db: sqlite3.Connection, library: Path, tmp_path: Path
) -> None:
    added = add_file(db, source_file(tmp_path), library, at=STAMP)

    assert isinstance(added, AddedMedia)
    assert added.created is True
    assert added.path.parent.name == added.sha256[:2]
    assert added.path.read_bytes() == JPEG
    assert added.path.exists()

    row = media_rows(db)[0]
    assert row["id"] == added.media_id
    assert row["sha256"] == added.sha256
    assert row["path"] == str(added.path)
    assert row["url"] is None
    assert row["mime_type"] == "image/jpeg"


def test_the_same_bytes_are_one_object_and_one_file_whatever_they_are_named(
    db: sqlite3.Connection, library: Path, tmp_path: Path
) -> None:
    first = add_file(db, source_file(tmp_path, "photo.jpg"), library, at=STAMP)
    second = add_file(db, source_file(tmp_path, "copy.jpg", JPEG), library, at=STAMP)

    assert second.media_id == first.media_id
    assert second.created is False
    assert len(media_rows(db)) == 1
    assert list(library.rglob("*.jpg")) == [first.path]


def test_nothing_is_fetched_and_nothing_is_invented(
    db: sqlite3.Connection, library: Path, tmp_path: Path
) -> None:
    """Capture stores local bytes; a URL is provenance the caller supplies, never a request."""
    with pytest.raises(CaptureError, match="no file"):
        add_file(db, tmp_path / "missing.jpg", library, at=STAMP)

    empty = source_file(tmp_path, "empty.jpg", b"")
    with pytest.raises(CaptureError, match="empty"):
        add_file(db, empty, library, at=STAMP)


# ---------------------------------------------------------------- the URL row gets its bytes


def test_a_url_row_captures_its_bytes_in_place(
    db: sqlite3.Connection, library: Path, tmp_path: Path
) -> None:
    """ADR-014: capture writes the real hash into the honest NULL; the row stays one row."""
    url = "https://example.test/photo.jpg"
    remote = MediaObject(id=new_id(IdPrefix.MEDIA), mime_type="image/jpeg", url=url)
    MediaRepository(db).create(remote, at=STAMP)

    added = add_file(db, source_file(tmp_path), library, CaptureOptions(url=url), at=STAMP)

    assert added.media_id == remote.id
    assert added.created is False
    row = media_rows(db)[0]
    assert row["id"] == remote.id
    assert row["sha256"] == added.sha256
    assert row["path"] == str(added.path)
    assert row["url"] == url  # the address survives local caching (SPEC §4)
    assert len(media_rows(db)) == 1


def test_content_beats_the_url_when_another_row_already_holds_those_bytes(
    db: sqlite3.Connection, library: Path, tmp_path: Path
) -> None:
    """One image is one object even when two addresses serve it; the hash decides."""
    holder = add_file(db, source_file(tmp_path), library, at=STAMP)
    again = add_file(
        db,
        source_file(tmp_path, "again.jpg"),
        library,
        CaptureOptions(url="https://other.test/x.jpg"),
        at=STAMP,
    )

    assert again.media_id == holder.media_id
    assert again.created is False
    assert len(media_rows(db)) == 1


# ---------------------------------------------------------------- linking on capture


def test_capture_can_link_on_the_way_in_and_dedupes_the_link(
    db: sqlite3.Connection, library: Path, tmp_path: Path
) -> None:
    person_id = insert_person(db)
    added = add_file(
        db, source_file(tmp_path), library, CaptureOptions(person_id=person_id), at=STAMP
    )

    assert added.link_id is not None
    assert [link.id for link in MediaLinkRepository(db).for_person(person_id)] == [added.link_id]

    again = add_file(
        db, source_file(tmp_path), library, CaptureOptions(person_id=person_id), at=STAMP
    )
    assert again.created is False and again.link_id is None  # both rows already existed


# ---------------------------------------------------------------- repository pieces


def insert_person(conn: sqlite3.Connection) -> str:
    person = Person(id=new_id(IdPrefix.PERSON), normalized_name="Aurora")
    PersonRepository(conn).create(person, at=STAMP)
    return person.id


def test_find_by_sha256_finds_the_live_row_only(
    db: sqlite3.Connection, library: Path, tmp_path: Path
) -> None:
    added = add_file(db, source_file(tmp_path), library, at=STAMP)
    media = MediaRepository(db)
    assert media.find_by_sha256(added.sha256) == added.media_id
    assert media.find_by_sha256("f" * 64) is None
    db.execute("UPDATE media_object SET tombstoned_at = ?", ("2026-10-30T10:00:00+00:00",))
    assert media.find_by_sha256(added.sha256) is None


def test_attaching_bytes_refuses_to_overwrite_a_hash_or_a_missing_row(
    db: sqlite3.Connection,
) -> None:
    media = MediaRepository(db)
    remote = MediaObject(id=new_id(IdPrefix.MEDIA), mime_type="image/jpeg", url="https://x.test/a")
    media.create(remote, at=STAMP)

    with pytest.raises(RepositoryError, match="64"):
        media.attach_local(remote.id, path="data/media/a.jpg", sha256="abc", at=STAMP)

    with pytest.raises(RecordNotFoundError):
        media.attach_local(
            "MED-00000000-0000-4000-8000-000000000000", path="x", sha256="a" * 64, at=STAMP
        )

    media.attach_local(remote.id, path="data/media/a.jpg", sha256="a" * 64, at=STAMP)
    with pytest.raises(RepositoryError, match="already"):
        media.attach_local(remote.id, path="data/media/b.jpg", sha256="b" * 64, at=STAMP)


def test_attaching_a_hash_another_row_holds_is_refused(db: sqlite3.Connection) -> None:
    media = MediaRepository(db)
    first = MediaObject(
        id=new_id(IdPrefix.MEDIA), mime_type="image/jpeg", path="p", sha256="c" * 64
    )
    media.create(first, at=STAMP)
    second = MediaObject(id=new_id(IdPrefix.MEDIA), mime_type="image/jpeg", url="https://x.test/b")
    media.create(second, at=STAMP)

    with pytest.raises(RepositoryError, match="another media row"):
        media.attach_local(second.id, path="q", sha256="c" * 64, at=STAMP)


def test_a_brand_new_file_captured_with_a_url_keeps_that_url(
    db: sqlite3.Connection, library: Path, tmp_path: Path
) -> None:
    """A file nobody imported yet still carries where it came from.

    The URL row path above covers the row that already existed; this is the other half:
    bytes arrive for the first time and the address the researcher named rides with them.
    """
    url = "https://www.familysearch.org/ark:/61903/1:1:NEW123"
    added = add_file(db, source_file(tmp_path), library, CaptureOptions(url=url), at=STAMP)

    assert added.created is True
    row = media_rows(db)[0]
    assert row["url"] == url
    assert row["sha256"] == added.sha256
    assert len(media_rows(db)) == 1


# ---------------------------------------------------------------- the transaction guard


def test_capture_refuses_a_transaction_it_does_not_own(
    db: sqlite3.Connection, library: Path, tmp_path: Path
) -> None:
    """Capture opens its own `BEGIN IMMEDIATE`; inheriting someone else's would commit
    a media row out from under the caller who opened it, so it declines instead.

    The bytes are already in the library when the guard fires — files are not
    transactional, research rows are — and the same capture succeeds after the rollback.
    """
    db.execute("BEGIN IMMEDIATE")
    with pytest.raises(RepositoryError, match="its own transaction"):
        add_file(db, source_file(tmp_path), library, at=STAMP)
    db.execute("ROLLBACK")

    assert media_rows(db) == []
    assert not db.in_transaction

    added = add_file(db, source_file(tmp_path), library, at=STAMP)
    assert len(media_rows(db)) == 1
    assert added.created is True


# ---------------------------------------------------------------- mime guesses


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Foto.JPG", "image/jpeg"),
        ("notes.pdf", "application/pdf"),
        ("scan.png", "image/png"),
        ("family.letter", "application/octet-stream"),
    ],
)
def test_mime_comes_from_the_suffix_or_says_it_guesses(name: str, expected: str) -> None:
    assert guess_mime(name) == expected

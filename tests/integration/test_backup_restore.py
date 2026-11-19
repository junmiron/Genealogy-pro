"""Backup and restore must be lossless, or they are a false promise (Task 0.9).

Three failure modes matter here, and all three are silent by nature:

**The archive is not what the database was.** A column dropped because JSON cannot carry it,
rows ordered differently between runs, a float arriving back as a string on a STRICT table. The
identity test therefore compares *every* record table row-for-row rather than spot-checking
people, and does so order-independently: a restore that renumbered implicit rowids would still
be correct, while a lost transcript segment never is.

**The archive is damaged and the tool pretends otherwise.** Truncation, a hand-edited row, an
archive from another tool, a manifest whose counts no longer match its files -- each must be
refused *before* anything is written, so a failed restore leaves the researcher exactly where
they started.

**A partial restore.** Every load runs in one transaction behind a foreign-key and audit-chain
check, so the only states are "restored" and "untouched". Each refusal test therefore counts
rows afterwards.

Byte-identity of two archives of unchanged data is checked directly: it is what lets a checksum
answer "did anything change?" without needing a diff.
"""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import tarfile
import tempfile
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from genealogy_pro.app.cli import main
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.domain.entities import Claim, Evidence, Person, Source
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    EvidenceType,
    ProviderKind,
    SourceTier,
    TriState,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage import backup, fts
from genealogy_pro.storage.backup import (
    ARCHIVE_FORMAT,
    MANIFEST_NAME,
    MEMBER_SUFFIX,
    ArchiveFormatError,
    BackupResult,
    ChecksumMismatchError,
    Manifest,
    SchemaMismatchError,
    TargetNotEmptyError,
    _json_line,
)
from genealogy_pro.storage.codec import canonical_json
from genealogy_pro.storage.engine import connect, foreign_keys_enabled, record_table_names
from genealogy_pro.storage.migrator import default_migrations, init_database, migrate
from genealogy_pro.storage.provenance_log import verify_chain
from genealogy_pro.storage.repositories import (
    CitationAssertion,
    ClaimRepository,
    EvidenceRepository,
    PersonRepository,
    SourceRepository,
)

MOMENT = datetime(2026, 10, 24, 9, 30, tzinfo=UTC)


# ------------------------------------------------------------------ seeding a real-shaped corpus


class Corpus:
    """Writes a small connected database through the paths production uses.

    Tables that have no repository yet (`place`, `external_ref`, `meta`) are filled with explicit
    raw inserts because their key shapes matter to an archiver: `jurisdiction_assertion` carries an
    INTEGER primary key and `external_ref` a composite one, and those are exactly where row-ordered
    output can go wrong. Every NOT NULL column is named so an insert cannot fail for a reason nobody
    meant to test.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.provider_id = new_id(IdPrefix.PROVIDER)
        conn.execute(
            "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
            (self.provider_id, "MyHeritage", str(ProviderKind.TREES), MOMENT.isoformat()),
        )

    def person(
        self, normalized_name: str, *, given: str | None = None, surname: str | None = None
    ) -> str:
        person_id = new_id(IdPrefix.PERSON)
        PersonRepository(self.conn).create(
            Person(
                id=person_id,
                normalized_name=normalized_name,
                given_name=given,
                surname=surname,
                living=TriState.UNKNOWN,
            ),
            reason="fixture",
        )
        return person_id

    def source(self, title: str, citation: str) -> str:
        source_id = new_id(IdPrefix.SOURCE)
        SourceRepository(self.conn).create(
            Source(
                id=source_id,
                provider_id=self.provider_id,
                title=title,
                citation=citation,
                retrieved_at=MOMENT,
                tier=SourceTier.PRIMARY,
            ),
            reason="fixture",
        )
        return source_id

    def evidence(self, source_id: str, text: str) -> str:
        evidence_id = new_id(IdPrefix.EVIDENCE)
        EvidenceRepository(self.conn).create(
            Evidence(
                id=evidence_id,
                source_id=source_id,
                evidence_type=EvidenceType.BIRTH_DATE,
                extracted_text=text,
                created_at=MOMENT,
            ),
            reason="fixture",
        )
        return evidence_id

    def claim(
        self, subject_person_id: str, evidence_ids: Sequence[str], place_id: str | None
    ) -> str:
        claim_id = new_id(IdPrefix.CLAIM)
        ClaimRepository(self.conn).create(
            Claim(
                id=claim_id,
                claim_type=ClaimType.BIRTH,
                subject_person_id=subject_person_id,
                status=ClaimStatus.HYPOTHESIS,
                value="Aurora",
                event_date="ABT 1884",
                place_id=place_id,
            ),
            evidence_ids,
            reason="fixture",
        )
        return claim_id

    def support(self, claim_id: str, evidence_id: str) -> None:
        """A second link carrying a citation assertion -- quality and note live on the edge."""
        ClaimRepository(self.conn).add_support(
            claim_id,
            evidence_id,
            citation=CitationAssertion(quality=3, note="Baptismal entry states the date."),
            reason="fixture",
        )

    def score_components(self, claim_id: str) -> None:
        """Persisted explanation rows: REAL columns, which STRICT tables police by type.

        `component` is one of the five words in `domain.enums.ScoreComponent`, because that is how a
        restored archive has to stay readable -- an invented word would survive the byte round-trip
        and only fail later, when something tries to explain the score.
        """
        self.conn.execute(
            "INSERT INTO claim_score_component (claim_id, component, value, weight, policy_version)"
            " VALUES (?, 'source_quality', 0.75, 30.0, 1)",
            (claim_id,),
        )

    def place(self, label: str) -> str:
        place_id = new_id(IdPrefix.PLACE)
        self.conn.execute(
            "INSERT INTO place (id, label, label_folded, country, latitude, longitude, created_at)"
            " VALUES (?, ?, ?, 'ES', 42.2300, -8.7200, ?)",
            (place_id, label, label.casefold(), MOMENT.isoformat()),
        )
        return place_id

    def jurisdiction(self, place_id: str) -> None:
        """INTEGER primary key: rowid-aliased, restored by value rather than by counter."""
        self.conn.execute(
            "INSERT INTO jurisdiction_assertion (place_id, level, parent_label, from_year, to_year)"
            " VALUES (?, 'parish', 'Pontevedra', 1800, NULL)",
            (place_id,),
        )

    def external_ref(self, tag: str, value: str, entity_id: str) -> None:
        """Composite primary key -- the ordering case a single-column sort would get wrong."""
        self.conn.execute(
            "INSERT INTO external_ref (provider_id, tag, value, entity_id) VALUES (?, ?, ?, ?)",
            (self.provider_id, tag, value, entity_id),
        )

    def meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value, updated_at) VALUES (?, ?, ?)",
            (key, value, MOMENT.isoformat()),
        )


def seed(conn: sqlite3.Connection) -> Corpus:
    """Shapes that break archives: accents, an apostrophe, a tombstone, every PK kind."""
    corpus = Corpus(conn)
    aurora = corpus.person("Núñez Seoane, Aurora", given="Aurora", surname="Núñez")
    uxia = corpus.person("O'Brien López, Uxía")
    retired = corpus.person("Outeiro Vilar, Belén")
    conn.execute("UPDATE person SET tombstoned_at = ? WHERE id = ?", (MOMENT.isoformat(), retired))

    source_id = corpus.source(
        title="Bautismos 1878-1882",
        citation="AHCA, Parroquial de San Bartolomeu de Rosais, libro 12, f.47v",
    )
    baptism = corpus.evidence(source_id, "Aurora, filla de Ramón Outeiro e de Rosa Fandiño")
    register = corpus.evidence(source_id, "Nacida en Rosais, hija de Ramón")

    place_id = corpus.place("Rosais, Pontevedra")
    corpus.jurisdiction(place_id)
    claim_id = corpus.claim(aurora, [baptism], place_id)
    corpus.support(claim_id, register)
    corpus.score_components(claim_id)

    corpus.external_ref("_UID", "o3zdwk-0880-415a", aurora)
    corpus.external_ref("_UID", "9fq2xk-1122-77aa", uxia)
    corpus.meta("app_version", "0.1.0")
    return corpus


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "corpus.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def seeded(db: sqlite3.Connection) -> Corpus:
    return seed(db)


@pytest.fixture
def archive(seeded: Corpus, db: sqlite3.Connection, tmp_path: Path) -> BackupResult:
    """A backup of the seeded corpus, ready to restore or to have one byte changed."""
    return backup.create_backup(db, tmp_path / "archive", name="corpus.tar.gz")


# ------------------------------------------------------------------ comparing a round trip


def table_contents(conn: sqlite3.Connection, tables: Sequence[str]) -> dict[str, list[str]]:
    """Each table as sorted canonical row JSON.

    Order-independent on purpose: implicit rowids may legitimately differ after a restore while the
    rows themselves may not. Sorting keeps duplicates visible -- two identical rows stay two entries
    -- so this compares multisets of data rather than sets of them.
    """
    contents: dict[str, list[str]] = {}
    for table in tables:
        columns = [
            str(row["name"])
            for row in conn.execute("SELECT name FROM pragma_table_info(?) ORDER BY cid", (table,))
        ]
        fetched = conn.execute(f'SELECT * FROM "{table}"')
        rendered = [canonical_json(dict(zip(columns, tuple(row), strict=True))) for row in fetched]
        contents[table] = sorted(rendered)
    return contents


def data_rows(conn: sqlite3.Connection) -> int:
    """Rows across every table an archive carries -- the emptiness check after a refusal."""
    return sum(
        int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
        for table in backup.archivable_table_names(conn)
    )


def read_members(archive: Path) -> dict[str, bytes]:
    with tarfile.open(archive, mode="r:gz") as tar:
        members: dict[str, bytes] = {}
        for item in tar.getmembers():
            handle = tar.extractfile(item)
            assert handle is not None  # every member written here is a regular file
            members[item.name] = handle.read()
    return members


def write_members(dest: Path, members: dict[str, bytes], order: Sequence[str]) -> Path:
    """Rebuild an archive from raw bytes, so a test can change one member and keep another."""
    with tarfile.open(dest, mode="w:gz") as tar:
        for name in order:
            info = tarfile.TarInfo(name=name)
            payload = members[name]
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    return dest


def member_order(
    document: dict[str, Any], *, extra: str | None = None, drop: str | None = None
) -> list[str]:
    """Manifest order, plus a member it has never heard of, or minus one it promised."""
    listed = [entry["member"] for entry in document["tables"] if entry["member"] != drop]
    return [MANIFEST_NAME, *listed, *([extra] if extra else [])]


def tamper_member(archive: Path, *, member: str, data: bytes) -> None:
    """Swap one member and fix its digest, so the failure is about shape not damage."""
    members = read_members(archive)
    members[member] = data

    document = json.loads(members[MANIFEST_NAME].decode("utf-8"))
    for entry in document["tables"]:
        if entry["member"] == member:
            entry["sha256"] = hashlib.sha256(data).hexdigest()
            entry["rows"] = data.count(b"\n")
    members[MANIFEST_NAME] = canonical_json(document).encode("utf-8")

    write_members(archive, members, member_order(document))


def edit_manifest(archive: Path, mutate: Callable[[dict[str, Any]], None]) -> None:
    """Rewrite only the manifest, leaving its members untouched -- a lie that must be caught."""
    members = read_members(archive)
    document = json.loads(members[MANIFEST_NAME].decode("utf-8"))
    mutate(document)
    members[MANIFEST_NAME] = canonical_json(document).encode("utf-8")
    # Order comes from the file rather than the mutated document: a test may have just made that
    # unreadable on purpose, and the members themselves are exactly as they were.
    write_members(archive, members, list(members))


def replace_manifest(archive: Path, payload: bytes) -> None:
    """Rewrite ``manifest.json`` with arbitrary bytes -- what a foreign tool's file looks like."""
    members = read_members(archive)
    write_members(archive, {**members, MANIFEST_NAME: payload}, list(members))


# ------------------------------------------------------------------ what goes into an archive


def test_every_record_table_is_archived_and_nothing_derived_is(
    archive: BackupResult, db: sqlite3.Connection
) -> None:
    """The archive holds research, not copies of research.

    FTS indexes and their shadow tables would bloat the file and arrive back stale;
    `schema_migration` belongs to whichever file the migrator touches. A new table appearing on
    either side fails here.
    """
    manifest = backup.verify_archive(archive.path)

    assert {entry.name for entry in manifest.tables} == record_table_names(db) - {
        "schema_migration"
    }


def test_manifest_row_counts_match_the_rows_themselves(
    archive: BackupResult, db: sqlite3.Connection
) -> None:
    manifest = backup.verify_archive(archive.path)

    assert manifest.format == ARCHIVE_FORMAT
    assert manifest.total_rows > 0
    assert manifest.total_rows == data_rows(db)


def test_manifest_json_is_canonical_and_self_describing(
    archive: BackupResult, db: sqlite3.Connection
) -> None:
    """Sorted keys and no whitespace, so the same data always produces the same bytes."""
    raw = read_members(archive.path)[MANIFEST_NAME]

    assert raw == canonical_json(json.loads(raw.decode("utf-8"))).encode("utf-8")

    entry = next(e for e in json.loads(raw)["tables"] if e["name"] == "person")
    schema_columns = [
        str(row["name"])
        for row in db.execute("SELECT name FROM pragma_table_info('person') ORDER BY cid")
    ]
    assert entry["columns"] == schema_columns
    assert entry["member"] == "person.jsonl"


# ------------------------------------------------------------------ the round trip is identity


def test_a_round_trip_reproduces_every_row_of_every_table(
    archive: BackupResult, db: sqlite3.Connection, tmp_path: Path
) -> None:
    """The claim of this task, tested against every table rather than a favourite few."""
    before = table_contents(db, sorted(backup.archivable_table_names(db)))

    target = tmp_path / "restored" / "genealogy.db"
    outcome = backup.restore_backup(archive.path, target)

    restored = connect(target)
    try:
        assert table_contents(restored, sorted(backup.archivable_table_names(restored))) == before
        assert outcome.rows == data_rows(db)
        assert outcome.tables == len(before)
    finally:
        restored.close()


def test_two_backups_of_unchanged_data_are_byte_identical(
    seeded: Corpus, db: sqlite3.Connection, tmp_path: Path
) -> None:
    """A checksum only answers "did anything change?" if nothing else moves the bytes."""
    first = backup.create_backup(db, tmp_path / "a", name="same.tar.gz")
    second = backup.create_backup(db, tmp_path / "b", name="same.tar.gz")

    assert first.sha256 == second.sha256
    assert first.path.read_bytes() == second.path.read_bytes()


def test_one_changed_row_changes_the_archive_bytes(
    seeded: Corpus, db: sqlite3.Connection, tmp_path: Path
) -> None:
    """The other half of determinism: equal bytes must not be able to mean "something happened"."""
    first = backup.create_backup(db, tmp_path / "before", name="same.tar.gz")

    db.execute(
        "UPDATE person SET normalized_name = 'Núñez Seoane, Aurora Maria' WHERE given_name = ?",
        ("Aurora",),
    )

    second = backup.create_backup(db, tmp_path / "after", name="same.tar.gz")
    assert first.sha256 != second.sha256


def test_an_empty_database_archives_and_restores(tmp_path: Path) -> None:
    """Zero rows is a state, not an error -- and the table list must still arrive complete."""
    source = tmp_path / "empty.db"
    init_database(source)
    conn = connect(source)
    try:
        result = backup.create_backup(conn, tmp_path / "archive", name="empty.tar.gz")
        expected_tables = set(backup.archivable_table_names(conn))
    finally:
        conn.close()

    assert result.rows == 0

    target = tmp_path / "restored.db"
    outcome = backup.restore_backup(result.path, target)

    restored = connect(target)
    try:
        assert set(backup.archivable_table_names(restored)) == expected_tables
        assert data_rows(restored) == 0
        assert outcome.rows == 0
    finally:
        restored.close()


# ------------------------------------------------------------------ refusing before writing
# anything


def test_restore_refuses_a_target_that_already_holds_records(
    archive: BackupResult, tmp_path: Path
) -> None:
    """Merging two trees is a decision about research; this tool is not allowed to make it."""
    occupied = tmp_path / "occupied.db"
    init_database(occupied)
    other = connect(occupied)
    try:
        Corpus(other).person("Castro Vilar, Xoán")
        rows_before = data_rows(other)
    finally:
        other.close()

    with pytest.raises(TargetNotEmptyError, match="already holds") as excinfo:
        backup.restore_backup(archive.path, occupied)

    assert dict(excinfo.value.populated)["person"] == 1
    check = connect(occupied)
    try:
        assert data_rows(check) == rows_before
    finally:
        check.close()


def test_a_checksum_mismatch_aborts_before_any_database_exists(
    archive: BackupResult, tmp_path: Path
) -> None:
    """Verification happens while there is still nothing to undo."""
    members = read_members(archive.path)
    flipped = bytearray(members["person.jsonl"])
    flipped[0] = ord("z") if flipped[0] != ord("z") else ord("q")

    write_members(
        archive.path,
        {**members, "person.jsonl": bytes(flipped)},
        member_order(json.loads(members[MANIFEST_NAME].decode("utf-8"))),
    )

    target = tmp_path / "never-created.db"
    with pytest.raises(ChecksumMismatchError, match="does not match"):
        backup.restore_backup(archive.path, target)

    assert not target.exists()


@pytest.mark.parametrize(
    "payload",
    [b"not gzip at all\n", b"", b"\x1f\x8b\x08\x00truncated"],
    ids=["plain-text", "empty-file", "gzip-header-only"],
)
def test_a_file_that_is_not_an_archive_is_refused(tmp_path: Path, payload: bytes) -> None:
    bogus = tmp_path / "bogus.tar.gz"
    bogus.write_bytes(payload)

    target = tmp_path / "target.db"
    with pytest.raises(ArchiveFormatError):
        backup.restore_backup(bogus, target)

    assert not target.exists()


def test_an_archive_without_a_manifest_is_refused(archive: BackupResult, tmp_path: Path) -> None:
    members = {
        name: data for name, data in read_members(archive.path).items() if name != MANIFEST_NAME
    }
    write_members(archive.path, members, sorted(members))

    with pytest.raises(ArchiveFormatError, match="not a Genealogy Pro backup"):
        backup.restore_backup(archive.path, tmp_path / "target.db")


def test_an_unrecognised_format_tag_is_refused_rather_than_guessed(
    archive: BackupResult, tmp_path: Path
) -> None:
    """A future format read by an older tool would half-restore, which is worse than refusing."""

    def bump(document: dict[str, Any]) -> None:
        document["format"] = "genealogy-pro-backup/99"

    edit_manifest(archive.path, bump)

    with pytest.raises(ArchiveFormatError, match="refusing to guess"):
        backup.restore_backup(archive.path, tmp_path / "target.db")


def test_a_member_the_manifest_does_not_know_about_is_refused(
    archive: BackupResult, tmp_path: Path
) -> None:
    members = read_members(archive.path)
    document = json.loads(members[MANIFEST_NAME].decode("utf-8"))
    members["surprise.jsonl"] = b'{"id": "PER-1"}\n'
    write_members(archive.path, members, member_order(document, extra="surprise.jsonl"))

    with pytest.raises(ArchiveFormatError, match="unexpected members"):
        backup.restore_backup(archive.path, tmp_path / "target.db")


def test_a_member_the_manifest_promises_but_lacks_is_refused(
    archive: BackupResult, tmp_path: Path
) -> None:
    members = read_members(archive.path)
    document = json.loads(members[MANIFEST_NAME].decode("utf-8"))
    del members["evidence.jsonl"]
    write_members(archive.path, members, member_order(document, drop="evidence.jsonl"))

    with pytest.raises(ArchiveFormatError, match="members the archive does not hold"):
        backup.restore_backup(archive.path, tmp_path / "target.db")


def test_a_row_count_disagreeing_with_its_file_is_refused(
    archive: BackupResult, tmp_path: Path
) -> None:
    """The manifest promises counts as well as digests, and both are checked."""

    def lie(document: dict[str, Any]) -> None:
        for entry in document["tables"]:
            if entry["member"] == "person.jsonl":
                entry["rows"] = 99

    edit_manifest(archive.path, lie)

    with pytest.raises(ArchiveFormatError, match="promises 99"):
        backup.restore_backup(archive.path, tmp_path / "target.db")


def test_an_archive_path_that_is_not_there_says_so(tmp_path: Path) -> None:
    """A typo in ``--in`` must read as a missing file, not as damage inside the tar reader."""
    with pytest.raises(ArchiveFormatError, match="no archive at"):
        backup.verify_archive(tmp_path / "typo.tar.gz")


def _drop_table_list(document: dict[str, Any]) -> None:
    del document["tables"]


def _list_one_table_twice(document: dict[str, Any]) -> None:
    document["tables"].append(document["tables"][0])


def _describe_a_table_as_a_word(document: dict[str, Any]) -> None:
    document["tables"][0] = "person"


def _forget_the_digest(document: dict[str, Any]) -> None:
    del document["tables"][0]["sha256"]


def _claim_rows_are_true(document: dict[str, Any]) -> None:
    document["tables"][0]["rows"] = True


def _claim_negative_rows(document: dict[str, Any]) -> None:
    document["tables"][0]["rows"] = -1


def _describe_columns_as_a_word(document: dict[str, Any]) -> None:
    document["tables"][0]["columns"] = "id"


def _point_at_another_members_file(document: dict[str, Any]) -> None:
    document["tables"][0]["member"] = "source.jsonl"


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (_drop_table_list, "carries no table list"),
        (_list_one_table_twice, "listed more than once"),
        (_describe_a_table_as_a_word, "must be an object"),
        (_forget_the_digest, "must be strings"),
        (_claim_rows_are_true, "non-negative integer"),
        (_claim_negative_rows, "non-negative integer"),
        (_describe_columns_as_a_word, "list of strings"),
        (_point_at_another_members_file, "points at unexpected member"),
    ],
    ids=[
        "no-table-list",
        "duplicate-table",
        "table-as-word",
        "missing-digest",
        "rows-true",
        "rows-negative",
        "columns-as-word",
        "member-mismatch",
    ],
)
def test_a_manifest_that_does_not_describe_its_own_rows_is_refused(
    archive: BackupResult, mutate: Callable[[dict[str, Any]], None], reason: str
) -> None:
    """Every field of the manifest is a claim about bytes, so every field gets checked.

    These are the shapes an archive from another tool -- or one cut short mid-write -- arrives with.
    All are refused by reading alone, which is why none of them needs a target database: there is no
    point at which a half-believed manifest can reach a table. ``true`` where a count belongs is its
    own case, because Python counts ``bool`` an integer and would otherwise load one as 1.
    """
    edit_manifest(archive.path, mutate)

    with pytest.raises(ArchiveFormatError, match=reason):
        backup.verify_archive(archive.path)


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        (b"table,rows\r\nperson.jsonl,3\r\n", "is not JSON"),
        (b'["person.jsonl", "source.jsonl"]', "must be a JSON object"),
    ],
    ids=["csv-header", "json-array"],
)
def test_a_manifest_written_by_something_else_is_refused(
    archive: BackupResult, payload: bytes, reason: str
) -> None:
    replace_manifest(archive.path, payload)

    with pytest.raises(ArchiveFormatError, match=reason):
        backup.verify_archive(archive.path)


def test_a_row_whose_columns_disagree_with_the_manifest_is_refused(
    archive: BackupResult, tmp_path: Path
) -> None:
    """A missing key would become NULL and an extra one would vanish; both invent data.

    The tampered member carries a valid digest, so this is the only way to reach the load itself --
    and the transaction has to leave every table empty behind it.
    """
    lines = read_members(archive.path)["person.jsonl"].decode("utf-8").splitlines()
    widened = json.loads(lines[0]) | {"invented_column": "x"}
    tamper_member(
        archive.path, member="person.jsonl", data=(json.dumps(widened) + "\n").encode("utf-8")
    )

    target = tmp_path / "target.db"
    with pytest.raises(SchemaMismatchError, match="invented_column"):
        backup.restore_backup(archive.path, target)

    check = connect(target)
    try:
        assert data_rows(check) == 0
    finally:
        check.close()


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        (b"Aurora, Ramona, 1884\n", "not JSON"),
        (b'"filla de Ramon"\n', "expected one object per line"),
    ],
    ids=["csv-row", "bare-string"],
)
def test_a_member_holding_something_other_than_rows_is_refused(
    archive: BackupResult, tmp_path: Path, line: bytes, reason: str
) -> None:
    """A digest proves the file is intact; it cannot prove a line is a row.

    The tampered member carries its own correct digest, so verification lets it through and only the
    parse refuses -- which is why the refusal has to leave every table empty behind it.
    """
    tamper_member(archive.path, member="person.jsonl", data=line)

    target = tmp_path / "target.db"
    with pytest.raises(ArchiveFormatError, match=reason):
        backup.restore_backup(archive.path, target)

    check = connect(target)
    try:
        assert data_rows(check) == 0
    finally:
        check.close()


def test_a_trailing_blank_line_is_not_silently_counted_as_a_row(
    archive: BackupResult, tmp_path: Path
) -> None:
    """Editors add one. Skipping it is right; believing the manifest's count afterwards is not.

    The blank line raises the member's line count to what the manifest now says, so the only honest
    answer is "fewer rows arrived than were promised" -- a refusal, not a short restore.
    """
    members = read_members(archive.path)
    tamper_member(archive.path, member="person.jsonl", data=members["person.jsonl"] + b"\n")

    target = tmp_path / "target.db"
    with pytest.raises(backup.BackupError, match="where the manifest promised"):
        backup.restore_backup(archive.path, target)

    check = connect(target)
    try:
        assert data_rows(check) == 0
    finally:
        check.close()


def test_a_manifest_promising_a_column_this_schema_lacks_is_refused(
    archive: BackupResult, tmp_path: Path
) -> None:
    """The row-level case is a stray key; this is the manifest itself promising more than fits.

    Both refuse rather than drop the difference: an archive that quietly loses a column on every
    restore would look healthy while emptying the research it carries.
    """

    def promise(document: dict[str, Any]) -> None:
        document["tables"][0]["columns"].append("invented_column")

    edit_manifest(archive.path, promise)

    target = tmp_path / "target.db"
    with pytest.raises(SchemaMismatchError, match="absent from this schema"):
        backup.restore_backup(archive.path, target)

    check = connect(target)
    try:
        assert data_rows(check) == 0
    finally:
        check.close()


def test_a_manifest_naming_something_that_is_not_a_table_is_refused(
    archive: BackupResult, tmp_path: Path
) -> None:
    """Table names reach SQL as text -- binds carry values, never identifiers.

    So a manifest must not be able to smuggle syntax in. The name is checked before it is placed in
    a statement, and the refusal arrives with nothing loaded.
    """
    members = read_members(archive.path)
    document = json.loads(members[MANIFEST_NAME].decode("utf-8"))
    entry = next(item for item in document["tables"] if item["name"] == "person")
    smuggled = 'person"; DROP TABLE person; --'
    entry["name"] = smuggled
    entry["member"] = f"{smuggled}{MEMBER_SUFFIX}"
    members[entry["member"]] = members.pop("person.jsonl")
    members[MANIFEST_NAME] = canonical_json(document).encode("utf-8")
    write_members(archive.path, members, list(members))

    target = tmp_path / "target.db"
    with pytest.raises(SchemaMismatchError, match="not a table name"):
        backup.restore_backup(archive.path, target)

    check = connect(target)
    try:
        assert data_rows(check) == 0
    finally:
        check.close()


def test_restore_refuses_an_archive_ahead_of_this_schema(
    archive: BackupResult, tmp_path: Path
) -> None:
    """Restoring a newer archive into an older schema must fail, not drop tables silently."""
    target = tmp_path / "old.db"
    before_support = tuple(m for m in default_migrations() if m.version < 2)

    with pytest.raises(SchemaMismatchError, match="newer version"):
        backup.restore_backup(archive.path, target, migrations=before_support)

    check = connect(target)
    try:
        assert data_rows(check) == 0
    finally:
        check.close()


def test_a_column_that_could_hold_bytes_is_refused_before_writing(
    seeded: Corpus, db: sqlite3.Connection, tmp_path: Path
) -> None:
    """JSONL cannot carry bytes; failing here beats restoring a string where a BLOB belonged."""
    db.execute("CREATE TABLE probe (id TEXT PRIMARY KEY, payload BLOB)")

    out = tmp_path / "archive"
    with pytest.raises(backup.BackupError, match="payload is declared BLOB"):
        backup.create_backup(db, out, name="nope.tar.gz")

    assert not (out / "nope.tar.gz").exists()


def test_vectors_are_left_out_of_an_archive_that_carries_the_text_they_came_from(
    seeded: Corpus, db: sqlite3.Connection, tmp_path: Path
) -> None:
    """M4 changed what a backup has to say about itself: a database with vectors is backupable.

    The vectors are bytes, so JSONL cannot carry them, and refusing on sight would have made every
    M4 database unbackupable -- the worst outcome a backup tool can deliver. They are also derived:
    `gpro retrieval index` rebuilds them from the extracts and citations this archive does carry.
    So the honest archive is the records without the vectors, and the honest restore note is that
    the meaning half has to be rebuilt.
    """
    source_id = str(db.execute("SELECT id FROM source LIMIT 1").fetchone()[0])
    db.execute("UPDATE source SET embedding = ? WHERE id = ?", (b"\x00\x01\x02\x03", source_id))
    db.commit()

    outcome = backup.create_backup(db, tmp_path / "archive", name="vectors.tar.gz")

    target = tmp_path / "restored.db"
    outcome_restore = backup.restore_backup(outcome.path, target)
    restored = connect(outcome_restore.database)
    try:
        row = restored.execute(
            "SELECT id, embedding FROM source WHERE id = ?", (source_id,)
        ).fetchone()
        assert row is not None, "the record survives; only its derived vector is absent"
        assert row["embedding"] is None
    finally:
        restored.close()

    # The restore reports the gap rather than leaving it to be discovered by a shorter answer.
    assert outcome_restore.skipped_columns == ("evidence.embedding", "source.embedding")

    # The archive states which columns it holds, so a restore is never blamed for a column it was
    # never given -- and the text the vectors were computed from is what it does carry.
    entry = next(
        e
        for e in json.loads(read_members(outcome.path)[MANIFEST_NAME])["tables"]
        if e["name"] == "source"
    )
    assert "embedding" not in entry["columns"]
    assert "citation" in entry["columns"] and "title" in entry["columns"]


def test_the_restore_command_names_the_verb_that_puts_the_vectors_back(
    seeded: Corpus, db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A quiet restore is a lost afternoon.

    The vectors are absent from every archive this module writes, so every restored database
    answers worse until the index is rebuilt. A researcher who was not told assumes the archive
    lost records, and the recovery from that assumption is re-importing a GEDCOM or starting a
    second file. The command says what is missing and which verb fixes it, in the same breath as
    the row count it already reports.
    """
    source_id = str(db.execute("SELECT id FROM source LIMIT 1").fetchone()[0])
    db.execute("UPDATE source SET embedding = ? WHERE id = ?", (b"\x00\x01\x02\x03", source_id))
    db.commit()

    archive = backup.create_backup(db, tmp_path / "archive", name="say-it.tar.gz").path
    restored_file = tmp_path / "restored.db"
    assert main(["db", "restore", "--in", str(archive), "--db", str(restored_file)]) == EXIT_OK

    printed = capsys.readouterr().out
    assert "rows across" in printed, "the round trip is still reported as working"
    assert "source.embedding" in printed and "evidence.embedding" in printed
    assert "gpro retrieval index" in printed


def test_a_required_bytes_column_is_still_refused(
    seeded: Corpus, db: sqlite3.Connection, tmp_path: Path
) -> None:
    """The exemption is for rebuildable *optional* bytes; a NOT NULL vector would break mid-restore.

    A schema that ever declares `embedding BLOB NOT NULL` would make an archive whose rows the
    target table rejects -- the half-written database this guard exists to prevent. The name being
    recognised is not enough; the column has to be droppable.
    """
    db.execute("CREATE TABLE vectors (id TEXT PRIMARY KEY, embedding BLOB NOT NULL)")
    db.execute("INSERT INTO vectors (id, embedding) VALUES ('VEC-1', x'00ff')")
    db.commit()

    out = tmp_path / "archive"
    with pytest.raises(backup.BackupError, match="embedding is declared BLOB"):
        backup.create_backup(db, out, name="required.tar.gz")

    assert not (out / "required.tar.gz").exists()


def test_a_table_name_that_is_not_an_identifier_stops_the_backup(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    """Identifiers cannot be bound as parameters, so they are checked before reaching SQL text.

    Nothing in this schema is named like that today. The guard exists because an archiver that
    interpolated a stray quote would corrupt a restore invisibly -- and a table made by hand is how
    someone finds out. The refusal arrives before any archive file is written.
    """
    db.execute('CREATE TABLE "oddly named" (id TEXT PRIMARY KEY)')

    out = tmp_path / "archive"
    with pytest.raises(backup.BackupError, match="not an identifier"):
        backup.create_backup(db, out, name="odd.tar.gz")

    assert not (out / "odd.tar.gz").exists()


# ------------------------------------------------------------------ integrity gates the commit


def rewrite_rows(archive: Path, member: str, mutate: Callable[[dict[str, Any]], None]) -> None:
    """Edit every row of a member and re-record its digest -- damage verification cannot see.

    The point is to get past :func:`verify_archive` with content that is internally inconsistent,
    because that is the state a bad write or a hand-edited export leaves behind.
    """
    lines = read_members(archive)[member].decode("utf-8").splitlines()
    records: list[dict[str, Any]] = []
    for line in lines:
        record = json.loads(line)
        mutate(record)
        records.append(record)
    data = "".join(f"{json.dumps(record)}\n" for record in records).encode("utf-8")
    tamper_member(archive, member=member, data=data)


def test_a_broken_audit_chain_is_refused_at_the_commit_not_after_it(
    archive: BackupResult, tmp_path: Path
) -> None:
    """A restored history that does not link up is worse than a target still empty.

    The tampered rows carry their own correct digest, so the archive passes verification: a checksum
    proves the file is intact, only re-hashing proves the entries still follow one another. That is
    why the chain check runs inside the load transaction -- after the commit there is nothing left
    to undo, and the researcher would be choosing between two files neither of which can be trusted.
    """

    def rewrite(row: dict[str, Any]) -> None:
        row["reason"] = "rewritten after the fact"

    rewrite_rows(archive.path, "provenance_log.jsonl", rewrite)

    target = tmp_path / "target.db"
    with pytest.raises(backup.BackupError, match="does not link up"):
        backup.restore_backup(archive.path, target)

    check = connect(target)
    try:
        assert data_rows(check) == 0
    finally:
        check.close()


def test_rows_that_do_not_fit_together_are_refused_as_a_whole(
    archive: BackupResult, tmp_path: Path
) -> None:
    """Foreign keys are off while loading, so the check has to come before the commit.

    Evidence pointing at a source that never arrives restores cleanly table by table and then breaks
    every join from evidence to provider -- the provenance path this application is built on. The
    refusal has to take the other tables with it: half a family is not a restore.
    """

    def orphan(row: dict[str, Any]) -> None:
        row["source_id"] = "SRC-never-recorded"

    rewrite_rows(archive.path, "evidence.jsonl", orphan)

    target = tmp_path / "target.db"
    with pytest.raises(backup.BackupError, match="foreign key"):
        backup.restore_backup(archive.path, target)

    check = connect(target)
    try:
        assert data_rows(check) == 0
    finally:
        check.close()


# ------------------------------------------------------------------ what a restore leaves behind


def test_the_audit_chain_verifies_after_a_restore_and_continues_from_the_right_number(
    archive: BackupResult, tmp_path: Path
) -> None:
    """A restored log has to be continuable, not merely readable.

    `seq` is AUTOINCREMENT and deliberately not archived: inserting the stored values moves SQLite's
    counter to the highest one, so the next entry gets a fresh number instead of reusing a row that
    already exists -- which would splice two histories into one chain.
    """
    target = tmp_path / "restored.db"
    backup.restore_backup(archive.path, target)

    conn = connect(target)
    try:
        report = verify_chain(conn)
        assert report.ok
        assert report.entries > 0
        highest = int(conn.execute("SELECT MAX(seq) FROM provenance_log").fetchone()[0])

        PersonRepository(conn).create(
            Person(
                id=new_id(IdPrefix.PERSON),
                normalized_name="Castro Vilar, Xoán",
                living=TriState.UNKNOWN,
            ),
            reason="written after restore",
        )

        assert int(conn.execute("SELECT MAX(seq) FROM provenance_log").fetchone()[0]) == highest + 1
        assert verify_chain(conn).ok
    finally:
        conn.close()


def test_search_works_against_a_restored_database(archive: BackupResult, tmp_path: Path) -> None:
    """The index is derived: it arrives from the rows, so a restored tree searches at once."""
    target = tmp_path / "restored.db"
    backup.restore_backup(archive.path, target)

    conn = connect(target)
    try:
        assert [hit.normalized_name for hit in fts.search_people(conn, "nunez")] == [
            "Núñez Seoane, Aurora"
        ]
        assert len(fts.search_evidence(conn, "filla")) == 1
    finally:
        conn.close()


def test_foreign_keys_are_enforced_again_after_a_restore(tmp_path: Path) -> None:
    """FK checks come off to load rows out of order; leaving them off disables integrity."""
    source = tmp_path / "seed.db"
    init_database(source)
    writer = connect(source)
    try:
        Corpus(writer).person("Outeiro Seoane, Aurora")
        result = backup.create_backup(writer, tmp_path / "archive", name="one.tar.gz")
    finally:
        writer.close()

    target = tmp_path / "restored.db"
    backup.restore_backup(result.path, target)

    conn = connect(target)
    try:
        assert foreign_keys_enabled(conn)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at)"
                " VALUES ('EVI-orphan', 'SRC-missing', 'birth_date', 'text', ?)",
                (MOMENT.isoformat(),),
            )
    finally:
        conn.close()


# ------------------------------------------------------------------ losslessness holds generally


@st.composite
def name_corpus(draw: st.DrawFn) -> list[tuple[str, str | None]]:
    """People with the characters and shapes a Galician archive actually contains."""
    surnames = ["Seoane", "Núñez", "O'Brien", "Fandiño", "Outeiro", "López", "Castro", "Vilar"]
    given_names = ["Aurora", "Uxía", "Xoán", "Belén"]
    people: list[tuple[str, str | None]] = []
    for _ in range(draw(st.integers(min_value=0, max_value=6))):
        surname = draw(st.sampled_from(surnames))
        given = draw(st.one_of(st.none(), st.sampled_from(given_names)))
        people.append((f"{surname}, {given}" if given else surname, surname))
    return people


@given(people=name_corpus())
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_round_trip_is_lossless_for_generated_corpora(people: list[tuple[str, str | None]]) -> None:
    """No hand-picked fixture proves that *any* content survives; this comes close.

    Each example builds a database, archives it, restores it into a second file and compares every
    record table -- including the audit log, whose hash chain must still verify afterwards.
    """
    with tempfile.TemporaryDirectory() as workdir:
        root = Path(workdir)
        source_path = root / "source.db"
        init_database(source_path)

        writer = connect(source_path)
        try:
            corpus = Corpus(writer)
            for label, surname in people:
                corpus.person(label, given=None if surname is None else "Aurora", surname=surname)
            source_id = corpus.source("Bautismos", "AHCA libro 12")
            corpus.evidence(source_id, "filla de Ramón")
            before = table_contents(writer, sorted(backup.archivable_table_names(writer)))
            result = backup.create_backup(writer, root / "archive", name="prop.tar.gz")
        finally:
            writer.close()

        target_path = root / "restored.db"
        outcome = backup.restore_backup(result.path, target_path)

        reader = connect(target_path)
        try:
            assert table_contents(reader, sorted(backup.archivable_table_names(reader))) == before
            assert outcome.rows == result.rows
            assert verify_chain(reader).ok
        finally:
            reader.close()


def test_verify_archive_proves_a_good_file_without_touching_a_database(
    archive: BackupResult, tmp_path: Path
) -> None:
    """The check a `gpro db backup` operator can run on the file alone."""
    manifest: Manifest = backup.verify_archive(archive.path)

    raw = read_members(archive.path)
    assert [entry.rows for entry in manifest.tables] == [
        len(raw[entry.member].splitlines()) for entry in manifest.tables
    ]
    assert not (tmp_path / "target.db").exists()


# ------------------------------------------------------------------ the command surface


def test_cli_backup_then_restore_round_trips_a_real_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """M0's checkpoint, run the way a researcher runs it: init, back up, restore elsewhere."""
    database = tmp_path / "data" / "genealogy.db"
    assert main(["db", "init", "--db", str(database)]) == EXIT_OK

    writer = connect(database)
    try:
        seed(writer)
    finally:
        writer.close()

    out_dir = tmp_path / "backups"
    assert main(["db", "backup", "--db", str(database), "--out", str(out_dir)]) == EXIT_OK
    printed = capsys.readouterr().out
    assert "tables," in printed and "sha256" in printed

    archives = sorted(out_dir.glob("*.tar.gz"))
    assert len(archives) == 1

    restored_file = tmp_path / "restored.db"
    assert main(["db", "restore", "--in", str(archives[0]), "--db", str(restored_file)]) == EXIT_OK

    original = connect(database)
    copy = connect(restored_file)
    try:
        tables = sorted(backup.archivable_table_names(original))
        assert table_contents(copy, tables) == table_contents(original, tables)
    finally:
        original.close()
        copy.close()


def test_cli_backup_refuses_a_database_that_is_not_there(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A typo in `--db` must not produce an empty archive that looks like a successful backup."""
    missing = tmp_path / "nope.db"

    assert main(["db", "backup", "--db", str(missing), "--out", str(tmp_path)]) == EXIT_FAILURE

    err = capsys.readouterr().err
    assert "gpro db backup" in err and "gpro db init" in err
    assert list(tmp_path.glob("*.tar.gz")) == []


def test_cli_restore_reports_a_populated_target(
    archive: BackupResult, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    occupied = tmp_path / "occupied.db"
    init_database(occupied)
    conn = connect(occupied)
    try:
        Corpus(conn).person("Castro Vilar, Xoán")
    finally:
        conn.close()

    code = main(["db", "restore", "--in", str(archive.path), "--db", str(occupied)])

    assert code == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "gpro db restore" in err and "already holds" in err


def test_a_directory_named_manifest_json_is_not_a_manifest(tmp_path: Path) -> None:
    """tar lets a directory wear the name of a member. The reader must say "not a backup", not try
    to read a directory as JSON — the failure is reported as the missing manifest, which is the
    only honest description of what the archive actually contains."""
    archive = tmp_path / "directory-member.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo(name=MANIFEST_NAME)
        info.type = tarfile.DIRTYPE
        tar.addfile(info)

    with pytest.raises(backup.ArchiveFormatError, match="not a Genealogy Pro backup"):
        backup.verify_archive(archive)


def test_a_directory_wearing_a_table_member_name_is_refused_as_missing(tmp_path: Path) -> None:
    """A member that is a directory holds no rows, so it is not in the archive in the sense the
    manifest claims. Verification says the member is absent rather than restoring an empty table:
    a conclusion backed by zero rows is worse than a refusal to restore at all (SPEC §12)."""
    archive = tmp_path / "dirmember.tar.gz"
    payload = canonical_json(
        {
            "format": ARCHIVE_FORMAT,
            "tables": [
                {
                    "name": "person",
                    "member": "person.jsonl",
                    "sha256": "0" * 64,
                    "rows": 1,
                    "columns": ["id"],
                }
            ],
        }
    ).encode("utf-8")

    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo(MANIFEST_NAME)
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
        directory = tarfile.TarInfo("person.jsonl")
        directory.type = tarfile.DIRTYPE
        tar.addfile(directory)

    with pytest.raises(ArchiveFormatError, match="members the archive does not hold"):
        backup.verify_archive(archive)


def test_db_init_on_an_older_database_announces_the_pre_migration_copy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """SPEC §12: "Take a `gpro db backup` before every migration." A researcher who runs
    `gpro db init` on a database two migrations behind gets a copy in the backup directory, and
    the printed line names it, because a snapshot nobody mentioned is a snapshot nobody trusts."""
    database = tmp_path / "old.db"
    conn = connect(database)
    try:
        first = default_migrations()[0]
        migrate(conn, (first,), backup_dir=tmp_path / "backups")
        Corpus(conn).person("Old, Person")
        conn.commit()
    finally:
        conn.close()

    assert main(["db", "init", "--db", str(database)]) == EXIT_OK

    printed = capsys.readouterr().out
    assert "pre-migration copy at" in printed

    copies = sorted((tmp_path / "backups").glob("pre-migration-*.db"))
    assert len(copies) == 1, "the CLI promised a copy and left none on disk"

    # The copy is the database as it was: version 1, with the person in it. Reading it back is
    # what makes the promise checkable rather than a line of text.
    witness = sqlite3.connect(copies[0])
    try:
        assert witness.execute("PRAGMA table_info(person)").fetchall()
        assert witness.execute("SELECT count(*) FROM person").fetchone()[0] == 1
        assert witness.execute("SELECT version FROM schema_migration").fetchone()[0] == 1
    finally:
        witness.close()


def test_a_restore_rolls_back_only_a_transaction_it_still_holds(
    archive: BackupResult, tmp_path: Path
) -> None:
    """SPEC §6 rule 5: a failed restore leaves the target exactly as it was, and never issues a
    rollback for a transaction sqlite already ended.

    A trigger on the target refuses the archived rows with `RAISE(ROLLBACK)`, which closes the
    restore's transaction from inside the statement. The guard in `_load` must not then try to
    roll back a transaction that no longer exists -- the researcher gets the trigger's message,
    not `'no transaction is active'`, and the target stays empty.
    """
    target = tmp_path / "trigger.db"
    init_database(target)
    holder = connect(target)
    holder.execute(
        "CREATE TRIGGER t_refuses BEFORE INSERT ON person "
        "BEGIN SELECT RAISE(ROLLBACK, 'injected rollback mid-restore'); END"
    )
    holder.commit()
    holder.close()

    with pytest.raises(sqlite3.Error, match="injected rollback mid-restore"):
        backup.restore_backup(archive.path, target)

    check = connect(target)
    try:
        assert data_rows(check) == 0
        assert not check.in_transaction
    finally:
        check.close()


def test_a_directory_shadowing_a_table_member_is_refused_as_not_rows(tmp_path: Path) -> None:
    """tar names members, and two members may share a name. When a directory is added under the
    name a table's rows live at, `extractfile` yields nothing rather than the file that is also
    there -- so the reader must say "that member holds no rows" instead of hashing an empty
    stream and declaring the table restored with zero people (SPEC §12)."""
    rows = b'{"id": "p1"}\n{"id": "p2"}\n'
    (tmp_path / "manifest.json").write_text(
        canonical_json(
            {
                "format": ARCHIVE_FORMAT,
                "tables": [
                    {
                        "name": "person",
                        "member": "person.jsonl",
                        "sha256": hashlib.sha256(rows).hexdigest(),
                        "rows": 2,
                        "columns": ["id"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "person.jsonl").write_bytes(rows)
    (tmp_path / "shadowdir").mkdir()

    archive = tmp_path / "shadow.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(tmp_path / "manifest.json", arcname=MANIFEST_NAME)
        tar.add(tmp_path / "person.jsonl", arcname="person.jsonl")
        tar.add(tmp_path / "shadowdir", arcname="person.jsonl")

    with pytest.raises(ArchiveFormatError, match="is a directory or link, not archived rows"):
        backup.verify_archive(archive)


def test_a_row_value_json_cannot_hold_is_named_before_the_archive_is_written() -> None:
    """The belt behind the column check, driven rather than left hypothetical (SPEC 11).

    Every record table today refuses a declared BLOB, so this guard only fires on a value that
    slips past that check. Reaching it in a test is the difference between a guard that works and
    a guard that is wrong: without this, a byte string would surface later as a restored database
    whose rows quietly lost content.
    """
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE payload (value BLOB)")
    conn.execute("INSERT INTO payload VALUES (x'ffd8ff')")
    row = conn.execute("SELECT value FROM payload").fetchone()
    conn.close()

    with pytest.raises(backup.BackupError, match="JSON cannot hold"):
        _json_line(("value",), row)

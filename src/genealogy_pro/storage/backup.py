"""Lossless backup and restore of the whole database (SPEC §9 `storage-sqlite`, Task 0.9).

A backup protects the researcher from this application itself: a wrong migration, an import bug
written next month, a table edited by hand. The bar is therefore not "close enough to reopen"
but *identical*, and three properties follow from that.

**The archive is a pure function of the data.** Rows leave in primary-key order through the same
canonical encoder the provenance log hashes with, and every container field that could vary --
gzip's header time, tar ownership and mode bits -- is pinned to a constant. Two backups of an
unchanged database are byte-identical, so "did anything move?" is answered by a checksum instead
of a diff. Wall-clock time appears in the *filename* and nowhere inside: putting it in the
archive would make every backup differ from its predecessor even when no research changed,
trading that property for a stamp the filesystem already keeps.

**Derived data is not archived.** The FTS indexes are rebuilt on restore (their triggers also
populate them as rows land), and `schema_migration` belongs to the target file because restore
replays migrations itself. Archiving either would let an archive claim a history its database
never ran.

**Nothing is written until the archive has proved itself.** Member names, row counts and sha256
digests are verified by reading the file before any database is opened for writing, so a
truncated or foreign archive fails while there is still nothing to undo. The load then runs in
one transaction: either every table arrives or the target stays as it was.

Restore accepts an empty database only. Merging an archive into a populated tree needs rules
about which record wins -- policy nobody has asked for, and guessing here would silently rewrite
research. The refusal names what it found in the way.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import re
import sqlite3
import tarfile
import tempfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Final

from .codec import canonical_json
from .engine import connect, foreign_key_check, record_table_names, utc_stamp
from .fts import rebuild_search_index
from .migrator import MigrationFile, default_migrations, init_database
from .provenance_log import verify_chain

#: Format tag written to the manifest. Bumped only when older archives stop being readable: a
#: reader that does not recognise the version refuses the file rather than half-reading one it
#: misunderstands.
ARCHIVE_FORMAT: Final[str] = "genealogy-pro-backup/1"

MANIFEST_NAME: Final[str] = "manifest.json"
MEMBER_SUFFIX: Final[str] = ".jsonl"

#: Pinned because they are part of the output, not preferences: change either and every archive
#: ever taken differs byte-wise from the same data archived afterwards.
COMPRESS_LEVEL: Final[int] = 9
_EPOCH: Final[int] = 0
_MEMBER_MODE: Final[int] = 0o644

#: Read size for hashing: large enough to keep big transcript tables quick, small enough to stream.
_CHUNK: Final[int] = 1 << 20

#: `schema_migration` is written by the migrator into whichever file it migrates, so archiving it
#: would either collide on restore or credit a database with migrations it never ran. Derived FTS
#: indexes are already absent from :func:`record_table_names`, for a different reason: rows rebuild
#: them exactly.
EXCLUDED_TABLES: Final[frozenset[str]] = frozenset({"schema_migration"})

#: Columns left out of a member rather than the whole table: derived bytes the archived text can
#: regenerate. The retrieval vectors (ADR-034) are the only ones today -- `gpro retrieval index`
#: refills them from the rows this archive does carry. A column is exempted only while it is
#: nullable, so the archive can never describe a row the schema would reject.
DERIVED_BLOB_COLUMNS: Final[frozenset[str]] = frozenset({"embedding"})

#: Table and column names reach SQL as text because SQLite binds values, never identifiers. They
#: come from `sqlite_master` rather than from a researcher, so this is defence in depth -- but an
#: archiver that interpolated a stray quote would be a bug invisible until the day it corrupts a
#: restore.
_IDENTIFIER: Final[re.Pattern[str]] = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*\Z")


class BackupError(RuntimeError):
    """Backup or restore could not finish without risking the research in the file."""


class ArchiveFormatError(BackupError):
    """The archive is unreadable, incomplete, or written by something other than this module."""


class ChecksumMismatchError(ArchiveFormatError):
    """A member's bytes are not what the manifest recorded for them."""

    def __init__(self, member: str, expected: str, actual: str) -> None:
        super().__init__(f"{member}: sha256 {actual} does not match the manifest's {expected}")
        self.member = member
        self.expected = expected
        self.actual = actual


class SchemaMismatchError(BackupError):
    """The archive describes a table or column this schema does not have."""


class TargetNotEmptyError(BackupError):
    """The restore target already holds records, and merging is not ours to decide silently."""

    def __init__(self, database: Path, populated: tuple[tuple[str, int], ...]) -> None:
        listed = ", ".join(f"{name}={count}" for name, count in populated)
        super().__init__(f"refusing to restore into {database}, which already holds: {listed}")
        self.database = database
        self.populated = populated


@dataclass(frozen=True, slots=True)
class TableArchive:
    """One table's entry in the manifest: where its rows live, how many there are, their digest."""

    name: str
    member: str
    rows: int
    sha256: str
    columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Manifest:
    """The archive's table of contents: all a reader needs to prove the rest is complete."""

    format: str
    tables: tuple[TableArchive, ...]

    @property
    def total_rows(self) -> int:
        return sum(table.rows for table in self.tables)


@dataclass(frozen=True, slots=True)
class BackupResult:
    """What was written. ``sha256`` covers the archive file, so a copy can be checked later."""

    path: Path
    tables: int
    rows: int
    sha256: str


@dataclass(frozen=True, slots=True)
class RestoreResult:
    database: Path
    tables: int
    rows: int
    #: Columns the schema declares and the archive deliberately left out, as `table.column`.
    #: Empty for an archive that carried everything; otherwise the caller has to say out loud
    #: what has to be rebuilt, rather than leaving a restored database quietly shorter.
    skipped_columns: tuple[str, ...] = ()


# ------------------------------------------------------------------ backup


def create_backup(
    conn: sqlite3.Connection,
    out_dir: Path,
    *,
    name: str | None = None,
) -> BackupResult:
    """Write every record table into one ``.tar.gz`` and report what went into it.

    The chain is deliberately *not* verified here. A backup is what someone reaches for when a
    database is already suspected of damage; refusing to write one because the audit trail does not
    link up would destroy the only copy they have left. Restore is where integrity is demanded (see
    :func:`restore_backup`), and a broken chain arriving in an archive says so there.

    Args:
        conn: open connection to the database being archived; used read-only.
        out_dir: directory for the archive, created when missing.
        name: archive filename. Defaults to a UTC-stamped one so backups never overwrite each other.

    Raises:
        BackupError: a column could hold bytes, which JSONL cannot carry losslessly.
        sqlite3.Error, OSError: the read or the write failed.
    """
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="gpro-backup-") as staging_dir:
        staging = Path(staging_dir)
        entries = tuple(
            _write_member(conn, table, staging) for table in archivable_table_names(conn)
        )
        manifest = Manifest(format=ARCHIVE_FORMAT, tables=entries)

        manifest_path = staging / MANIFEST_NAME
        manifest_path.write_text(manifest_payload(manifest), encoding="utf-8")

        archive_path = directory / (name or f"genealogy-{utc_stamp()}.tar.gz")
        files = [(entry.member, staging / entry.member) for entry in entries]
        _write_archive(archive_path, [(MANIFEST_NAME, manifest_path), *files])

    return BackupResult(
        path=archive_path,
        tables=len(entries),
        rows=manifest.total_rows,
        sha256=_sha256_file(archive_path),
    )


def archivable_table_names(conn: sqlite3.Connection) -> tuple[str, ...]:
    """The record tables an archive must carry, sorted so two runs agree on member order."""
    return tuple(sorted(record_table_names(conn) - EXCLUDED_TABLES))


def manifest_payload(manifest: Manifest) -> str:
    """The manifest as canonical JSON -- sorted keys, no spaces, like every stored payload."""
    return canonical_json(
        {
            "format": manifest.format,
            "tables": [
                {
                    "columns": list(entry.columns),
                    "member": entry.member,
                    "name": entry.name,
                    "rows": entry.rows,
                    "sha256": entry.sha256,
                }
                for entry in manifest.tables
            ],
        }
    )


def _write_member(conn: sqlite3.Connection, table: str, staging: Path) -> TableArchive:
    """Stream one table to ``<table>.jsonl``, hashing as it goes so no second pass is needed."""
    columns = _archivable_columns(conn, table)
    selected = ", ".join(_quote(name) for name in columns)
    ordered_by = ", ".join(_quote(name) for name in _primary_key(conn, table))

    member = f"{table}{MEMBER_SUFFIX}"
    digest = hashlib.sha256()
    rows = 0
    with (staging / member).open("wb") as handle:
        query = f"SELECT {selected} FROM {_quote(table)} ORDER BY {ordered_by}"
        for row in conn.execute(query):
            line = (_json_line(columns, row) + "\n").encode("utf-8")
            digest.update(line)
            handle.write(line)
            rows += 1

    return TableArchive(
        name=table, member=member, rows=rows, sha256=digest.hexdigest(), columns=columns
    )


def _archivable_columns(conn: sqlite3.Connection, table: str) -> tuple[str, ...]:
    """Declared columns in schema order, refusing any that could hold bytes.

    JSONL carries text and numbers. A BLOB would come back as a string of the wrong type -- or, on a
    STRICT table, fail to insert at all halfway through a restore. Refusing before writing anything
    turns that into one clear sentence. ``ANY`` is refused for the same reason: it permits bytes.

    The one exception is a nullable column the system derives from text it is already archiving --
    the retrieval vectors (ADR-034). ``gpro retrieval index`` rebuilds those from the rows in the
    archive, so leaving them out costs a re-index and nothing else. Refusing outright would make
    every M4 database unbackupable, which would leave a researcher's records with no copy at all in
    exchange for vectors the app can regenerate. A derived column that is NOT NULL is not exempt:
    omitting a required column is the mid-restore failure this guard exists to prevent.
    """
    columns: list[str] = []
    for row in conn.execute(
        'SELECT name, type, "notnull" FROM pragma_table_info(?) ORDER BY cid', (table,)
    ):
        declared = str(row["type"]).upper()
        name = str(row["name"])
        if declared in {"BLOB", "ANY"}:
            if name in DERIVED_BLOB_COLUMNS and not row["notnull"]:
                continue
            raise BackupError(
                f"{table}.{name} is declared {declared}: bytes cannot round-trip through JSONL"
            )
        columns.append(name)
    return tuple(columns)


def _primary_key(conn: sqlite3.Connection, table: str) -> tuple[str, ...]:
    """Row order for the archive: the primary key, so unchanged data always produces the same bytes.

    Falls back to ``rowid`` where a table declares no key. None exist today; any future one still
    has SQLite's implicit rowid, which keeps the ordering total rather than leaving it to the query
    planner.
    """
    rows = conn.execute("SELECT name FROM pragma_table_info(?) WHERE pk > 0 ORDER BY pk", (table,))
    return tuple(str(row["name"]) for row in rows) or ("rowid",)


def _json_line(columns: Sequence[str], row: sqlite3.Row) -> str:
    """One row as canonical JSON: sorted keys, so the bytes depend on the data and nothing else.

    The column check in :func:`_archivable_columns` refuses BLOB and ANY, and every record table is
    STRICT, so a byte string cannot reach here. The guard stays because the cost of being wrong is
    an archive whose rows silently lose a value: `canonical_json` would raise, and a caller that
    only knew the table name could not tell which row broke.
    """
    values = dict(zip(columns, tuple(row), strict=True))
    try:
        return canonical_json(values)
    except TypeError as exc:  # a byte string that slipped past the column check
        raise BackupError(f"cannot archive a value JSON cannot hold: {exc}") from exc


def _write_archive(destination: Path, files: Sequence[tuple[str, Path]]) -> None:
    """Pack ``files`` into one gzip+tar with every varying field pinned.

    ``mtime=0`` in the gzip header and fixed ownership in each tar member are not cosmetics: without
    them two backups of identical data differ byte-wise and the checksum stops answering "did
    anything change?". GNU_FORMAT rather than tarfile's PAX default because PAX headers carry access
    and creation times that would each need pinning -- and forgetting one is invisible until someone
    diffs archives.
    """
    with (
        destination.open("wb") as raw,
        gzip.GzipFile(
            filename="", mode="wb", compresslevel=COMPRESS_LEVEL, fileobj=raw, mtime=_EPOCH
        ) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar,
    ):
        for name, source in files:
            info = tarfile.TarInfo(name=name)
            info.size = source.stat().st_size
            info.mode = _MEMBER_MODE
            info.mtime = _EPOCH
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            with source.open("rb") as handle:
                tar.addfile(info, handle)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ------------------------------------------------------------------ restore


def restore_backup(
    archive: Path,
    database: Path,
    *,
    migrations: Sequence[MigrationFile] | None = None,
) -> RestoreResult:
    """Rebuild an empty database from an archive, proving the archive first.

    Args:
        archive: a file written by :func:`create_backup`.
        database: target file; created and migrated when missing, refused when it holds records.
        migrations: migration set to bring the target to current schema; defaults to the built-ins.

    Tables the archive does not mention are left empty on purpose: an archive made before a table
    existed carries no data for it, and inventing rows would be worse than none. The reverse -- an
    archive naming a table or column this schema lacks -- is refused, because that data has nowhere
    to go and dropping it quietly would turn a restore into a loss.

    Raises:
        ArchiveFormatError: unreadable, incomplete, or not written by this module.
        ChecksumMismatchError: a member's bytes differ from its recorded digest.
        SchemaMismatchError: the archive names a table or column this schema does not have.
        TargetNotEmptyError: the target already holds records; nothing is written.
        BackupError: restored rows break a foreign key, or the audit chain does not link up.
    """
    source = Path(archive)
    manifest = verify_archive(source)

    target = Path(database)
    init_database(target, migrations=default_migrations() if migrations is None else migrations)

    conn = connect(target)
    try:
        _refuse_populated(conn, target)
        rows = _load(conn, manifest, source)
        # Derived data last, and outside the transaction: the triggers indexed these rows as
        # they loaded, so a rebuild is belt-and-braces -- and never a reason to undo research.
        rebuild_search_index(conn)
        skipped = _columns_the_archive_left_out(conn, manifest)
    finally:
        conn.close()

    return RestoreResult(
        database=target, tables=len(manifest.tables), rows=rows, skipped_columns=skipped
    )


def _columns_the_archive_left_out(conn: sqlite3.Connection, manifest: Manifest) -> tuple[str, ...]:
    """Schema columns the archive does not carry, as ``table.column``.

    A restore may not lose research quietly. This module drops one kind of column on purpose --
    the retrieval vectors, which are bytes and which ``gpro retrieval index`` regenerates from the
    text this archive does carry -- and the only way the caller can tell a researcher about it is
    for the gap to arrive as data rather than as a comment in a source file.
    """
    missing: list[str] = []
    for entry in manifest.tables:
        declared = [
            str(row["name"])
            for row in conn.execute(
                "SELECT name FROM pragma_table_info(?) ORDER BY cid", (entry.name,)
            )
        ]
        carried = set(entry.columns)
        missing.extend(f"{entry.name}.{name}" for name in declared if name not in carried)
    return tuple(sorted(missing))


def verify_archive(archive: Path) -> Manifest:
    """Read an archive end to end and prove it complete, touching no database.

    Every member is hashed and its line count compared with the manifest, so a truncated file, a
    hand-edited row or an archive from another tool all fail here -- before there is anything to
    undo.

    Raises:
        ArchiveFormatError: the containers cannot be read, members are missing or unexpected, or a
            digest or row count disagrees with the manifest.
    """
    path = Path(archive)
    if not path.is_file():
        raise ArchiveFormatError(f"no archive at {path}")

    with _open_archive(path) as tar:
        present = {item.name for item in tar.getmembers() if item.isfile()}
        manifest = _read_manifest(tar, path)

        listed = {entry.member for entry in manifest.tables}
        missing = sorted(listed - present)
        if missing:
            raise ArchiveFormatError(
                f"{path.name}: manifest lists members the archive does not hold: "
                f"{', '.join(missing)}"
            )
        extra = sorted(present - listed - {MANIFEST_NAME})
        if extra:
            raise ArchiveFormatError(
                f"{path.name}: unexpected members, so this file is not as its manifest describes: "
                f"{', '.join(extra)}"
            )

        for entry in manifest.tables:
            _verify_member(tar, entry)

    return manifest


@contextlib.contextmanager
def _open_archive(path: Path) -> Iterator[tarfile.TarFile]:
    """Open the archive for random access, refusing anything that is not one.

    The file is opened by name rather than handed over as a stream because members must be readable
    in any order -- `manifest.json` comes first and has to be believed before its members are
    hashed, and a stream-only reader cannot rewind a gzip body to re-read the ones it has already
    passed.
    """
    try:
        with tarfile.open(path, mode="r:gz") as tar:
            yield tar
    except (OSError, EOFError, tarfile.TarError) as exc:
        raise ArchiveFormatError(f"{path.name}: not a readable backup archive ({exc})") from exc


def _member_bytes(tar: tarfile.TarFile, name: str) -> bytes:
    """Read one member whole.

    ``extractfile`` raises ``KeyError`` for a name the archive does not hold -- an exception type
    that means nothing to a researcher -- so it is translated here rather than allowed to escape the
    module.
    """
    try:
        handle = tar.extractfile(name)
    except KeyError as exc:
        raise ArchiveFormatError(f"{name} is not in the archive") from exc
    if handle is None:
        raise ArchiveFormatError(f"{name} is a directory or link, not archived rows")
    return handle.read()


def _read_manifest(tar: tarfile.TarFile, archive: Path) -> Manifest:
    try:
        text = _member_bytes(tar, MANIFEST_NAME).decode("utf-8")
    except ArchiveFormatError as exc:
        raise ArchiveFormatError(
            f"{archive.name}: no {MANIFEST_NAME}, so this is not a Genealogy Pro backup"
        ) from exc
    try:
        document = json.loads(text)
    except ValueError as exc:
        raise ArchiveFormatError(f"{archive.name}: {MANIFEST_NAME} is not JSON ({exc})") from exc
    return _parse_manifest(document, archive)


def _parse_manifest(document: object, archive: Path) -> Manifest:
    if not isinstance(document, dict):
        raise ArchiveFormatError(f"{archive.name}: manifest must be a JSON object")

    version = document.get("format")
    if version != ARCHIVE_FORMAT:
        raise ArchiveFormatError(
            f"{archive.name}: format {version!r} is not {ARCHIVE_FORMAT!r}; refusing to guess at it"
        )

    raw_tables = document.get("tables")
    if not isinstance(raw_tables, list):
        raise ArchiveFormatError(f"{archive.name}: manifest carries no table list")

    entries = tuple(_parse_entry(item, archive) for item in raw_tables)
    names = [entry.name for entry in entries]
    duplicated = sorted({name for name in names if names.count(name) > 1})
    if duplicated:
        raise ArchiveFormatError(
            f"{archive.name}: table listed more than once: {', '.join(duplicated)}"
        )
    return Manifest(format=ARCHIVE_FORMAT, tables=entries)


def _parse_entry(item: object, archive: Path) -> TableArchive:
    def refuse(detail: str) -> ArchiveFormatError:
        return ArchiveFormatError(f"{archive.name}: bad manifest entry ({detail})")

    if not isinstance(item, dict):
        raise refuse("each table must be an object")

    name = item.get("name")
    member = item.get("member")
    digest = item.get("sha256")
    rows = item.get("rows")
    columns = item.get("columns")

    if not (isinstance(name, str) and isinstance(member, str) and isinstance(digest, str)):
        raise refuse("name, member and sha256 must be strings")
    # bool is an int subclass, and `true` where a count belongs is exactly the sloppiness to catch.
    if not isinstance(rows, int) or isinstance(rows, bool) or rows < 0:
        raise refuse(f"{name}: row count must be a non-negative integer, got {rows!r}")
    if not isinstance(columns, list) or not all(isinstance(c, str) for c in columns):
        raise refuse(f"{name}: columns must be a list of strings")
    if member != f"{name}{MEMBER_SUFFIX}":
        raise refuse(f"{name} points at unexpected member {member!r}")

    return TableArchive(name=name, member=member, rows=rows, sha256=digest, columns=tuple(columns))


def _member_handle(tar: tarfile.TarFile, entry: TableArchive) -> IO[bytes]:
    """Return a member's stream, refusing anything that is not archived rows.

    One guard, used by both passes over the archive. A directory or link wearing a table member's
    name yields no bytes from `extractfile`; hashing it would produce the digest of an empty file
    and report a table with zero rows, so the refusal happens here rather than in the reader that
    would otherwise count nothing and call that a restore (SPEC §12). Membership itself is not
    checked here: every caller runs after `verify_archive`'s listed-vs-present comparison, which
    already refuses a manifest naming a member the archive does not hold.
    """
    handle = tar.extractfile(entry.member)
    if handle is None:
        raise ArchiveFormatError(f"{entry.member} is a directory or link, not archived rows")
    return handle


def _verify_member(tar: tarfile.TarFile, entry: TableArchive) -> None:
    """Hash a member in chunks: a table of transcripts should not have to fit in memory twice."""
    handle = _member_handle(tar, entry)

    digest = hashlib.sha256()
    lines = 0
    for chunk in iter(lambda: handle.read(_CHUNK), b""):
        digest.update(chunk)
        lines += chunk.count(b"\n")

    actual = digest.hexdigest()
    if actual != entry.sha256:
        raise ChecksumMismatchError(entry.member, entry.sha256, actual)
    if lines != entry.rows:
        raise ArchiveFormatError(
            f"{entry.member}: holds {lines} rows where the manifest promises {entry.rows}"
        )


def _refuse_populated(conn: sqlite3.Connection, database: Path) -> None:
    """Stop when the target already holds research."""
    populated: list[tuple[str, int]] = []
    for table in archivable_table_names(conn):
        count = int(conn.execute(f"SELECT COUNT(*) FROM {_quote(table)}").fetchone()[0])
        if count:
            populated.append((table, count))
    if populated:
        raise TargetNotEmptyError(database, tuple(populated))


def _load(conn: sqlite3.Connection, manifest: Manifest, archive: Path) -> int:
    """Insert every archived row in one transaction; the target is untouched if anything fails.

    Foreign keys are switched off for the load because a table-at-a-time file cannot respect
    referential order -- `person` rows arrive long before the `event_participant` rows pointing at
    them. Enforcement is deferred, not skipped: :func:`foreign_key_check` runs inside the
    transaction and rolls everything back if it finds a dangling reference. The audit chain is
    verified in the same window, so a log that does not link up cannot be committed either -- which
    is what makes "restore is safe" true rather than aspirational.

    ``sqlite_sequence`` needs no archiving: inserting explicit ``provenance_log.seq`` values moves
    the counter to the highest restored one, and since the log refuses UPDATE and DELETE its
    high-water mark can never sit above that. The next entry continues the chain from the right
    number.
    """
    conn.execute("PRAGMA foreign_keys=OFF")  # only takes effect outside a transaction
    try:
        conn.execute("BEGIN")
        with _open_archive(archive) as tar:
            rows = sum(_insert_table(conn, tar, entry) for entry in manifest.tables)

        _check_restored_integrity(conn)
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")

    return rows


def _check_restored_integrity(conn: sqlite3.Connection) -> None:
    """Refuse to commit rows that do not fit together, or an audit log that does not link.

    Both checks run inside the transaction on purpose. After the commit there is nothing
    left to undo, and a database holding restored research whose chain is broken is worse
    than one still empty: the researcher would have to guess which file to trust.
    """
    violations = foreign_key_check(conn)
    if violations:
        raise BackupError(
            f"restored data violates {len(violations)} foreign key(s); "
            f"first offender: {violations[0]}"
        )

    report = verify_chain(conn)
    if not report.ok:
        first = report.problems[0]
        raise BackupError(
            f"restored audit chain does not link up ({len(report.problems)} problems, "
            f"first at seq {first.seq}: {first.reason})"
        )


def _insert_table(conn: sqlite3.Connection, tar: tarfile.TarFile, entry: TableArchive) -> int:
    available = set(_table_columns(conn, entry))
    unknown = [column for column in entry.columns if column not in available]
    if unknown:
        raise SchemaMismatchError(
            f"{entry.name}: archived columns absent from this schema: {', '.join(unknown)}"
        )

    column_list = ", ".join(_quote(name) for name in entry.columns)
    placeholders = ", ".join("?" * len(entry.columns))
    sql = f"INSERT INTO {_quote(entry.name)} ({column_list}) VALUES ({placeholders})"

    handle = _member_handle(tar, entry)

    inserted = 0

    def rows() -> Iterator[tuple[object, ...]]:
        nonlocal inserted
        for row in _member_rows(handle, entry):
            inserted += 1
            yield row

    conn.executemany(sql, rows())
    if inserted != entry.rows:
        raise BackupError(
            f"{entry.name}: loaded {inserted} rows where the manifest promised {entry.rows}"
        )
    return inserted


def _table_columns(conn: sqlite3.Connection, entry: TableArchive) -> tuple[str, ...]:
    """Columns of the target table; empty means the archive is ahead of this schema."""
    if _IDENTIFIER.match(entry.name) is None:
        raise SchemaMismatchError(f"{entry.name!r} is not a table name this restore will touch")

    rows = conn.execute("SELECT name FROM pragma_table_info(?) ORDER BY cid", (entry.name,))
    columns = tuple(str(row["name"]) for row in rows)
    if not columns:
        raise SchemaMismatchError(
            f"this schema has no table {entry.name!r}; the archive is from a newer version"
        )
    return columns


def _member_rows(handle: IO[bytes], entry: TableArchive) -> Iterator[tuple[object, ...]]:
    """Yield one tuple per JSONL line, in the order the insert expects.

    A line whose keys are not exactly the archived columns is refused rather than coerced: a missing
    key would become NULL and an extra one would vanish, and either way the restored row would
    describe data that was never recorded.
    """
    expected = set(entry.columns)
    for number, raw in enumerate(handle, start=1):
        text = raw.decode("utf-8").strip()
        if not text:
            continue
        try:
            record = json.loads(text)
        except ValueError as exc:
            raise ArchiveFormatError(f"{entry.member} line {number}: not JSON ({exc})") from exc

        if not isinstance(record, dict):
            raise ArchiveFormatError(f"{entry.member} line {number}: expected one object per line")

        keys = set(record)
        if keys != expected:
            missing = ", ".join(sorted(expected - keys)) or "none"
            extra = ", ".join(sorted(keys - expected)) or "none"
            raise SchemaMismatchError(
                f"{entry.member} line {number}: columns disagree with the manifest "
                f"(missing: {missing}; unexpected: {extra})"
            )
        yield tuple(record[name] for name in entry.columns)


def _quote(identifier: str) -> str:
    """Double-quote an identifier after checking that it is one."""
    if _IDENTIFIER.match(identifier) is None:
        raise BackupError(f"refusing to place {identifier!r} in SQL text: not an identifier")
    return f'"{identifier}"'

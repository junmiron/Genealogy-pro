"""Ordered, checksummed migration runner (SPEC.md §12: back up before every migration).

The schema is the one thing in this project that outlives every other artefact: a database created
today has to be readable in ten years, and its contents have to mean what they meant when they were
written. Three properties follow, and each is tested:

**Idempotent.** Applying an already-applied migration is a no-op, so `gpro db init` can run again on
a healthy database without error or side effect.

**Atomic per migration.** Each file runs inside one transaction; if any statement fails the whole
file rolls back and its version is not recorded. Half a schema is worse than an old one because
it looks migrated.

**History is immutable.** Every applied file's checksum is recorded. Editing or deleting a migration
that has already run raises rather than proceeding — otherwise "version 1" would come to mean two
different schemas in two different databases, which no backup could untangle.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.resources import files
from importlib.resources.abc import Traversable
from itertools import pairwise
from pathlib import Path
from typing import Final

from genealogy_pro.storage.engine import connect, snapshot

#: The version table cannot record itself, so it is bootstrapped in code and deliberately absent
#: from the SQL migrations. Its shape is frozen: renaming a column would break every existing file.
SCHEMA_TABLE: Final[str] = "schema_migration"

_MIGRATIONS_PACKAGE: Final[str] = "genealogy_pro.storage.migrations"

#: Four-digit zero-padded version plus snake_case name. Unpadded names sort wrong (`10` before `2`)
#: and unversioned `.sql` files would be skipped in silence, so both are rejected on sight.
_FILENAME_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?P<version>\d{4})_(?P<name>[a-z][a-z0-9_]*)\.sql\Z"
)


class MigrationError(RuntimeError):
    """A migration could not be applied."""


class MigrationIntegrityError(MigrationError):
    """Recorded history no longer matches the files that produced it.

    This is the loud version of silent divergence: two databases both claiming "version 1" while
    holding different schemas. Nothing downstream can be trusted until it is resolved by hand.
    """


@dataclass(frozen=True, slots=True)
class MigrationFile:
    """One migration as discovered on disk."""

    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return migration_checksum(self.sql)


@dataclass(frozen=True, slots=True)
class AppliedMigration:
    """A migration this run took from pending to applied."""

    version: int
    name: str


@dataclass(frozen=True, slots=True)
class MigrationReport:
    """What a :func:`migrate` call did — enough for the CLI line and nothing more."""

    applied: tuple[AppliedMigration, ...] = ()
    snapshot_path: Path | None = None
    from_version: int | None = None
    to_version: int | None = None

    @property
    def up_to_date(self) -> bool:
        return not self.applied


def normalize_sql(text: str) -> str:
    """Fold line endings so one file has one checksum on every checkout.

    The repository is checked out CRLF on Windows and LF elsewhere (`core.autocrlf=true`). Hashing
    raw bytes would report a different checksum for an untouched file, so the runner would refuse to
    start on a perfectly good clone.
    """
    return text.replace("\r\n", "\n").replace("\r", "\n")


def migration_checksum(sql: str) -> str:
    """SHA-256 of the normalized SQL — identity for "is this still the file that ran?"."""
    return hashlib.sha256(normalize_sql(sql).encode("utf-8")).hexdigest()


def discover_migrations(source: Traversable) -> tuple[MigrationFile, ...]:
    """Read and order every migration in ``source`` (a directory or package resource).

    Raises:
        ValueError: a `.sql` file does not follow `NNNN_name.sql`, or two files claim one version.
    """
    found: list[MigrationFile] = []
    for entry in source.iterdir():
        if not entry.is_file() or not entry.name.endswith(".sql"):
            continue
        match = _FILENAME_PATTERN.match(entry.name)
        if match is None:
            raise ValueError(
                f"{entry.name} does not follow the NNNN_name.sql convention; an unversioned "
                "migration would be skipped silently and its schema never applied"
            )
        found.append(
            MigrationFile(
                version=int(match.group("version")),
                name=match.group("name"),
                sql=normalize_sql(entry.read_text(encoding="utf-8")),
            )
        )

    ordered = tuple(sorted(found, key=lambda item: item.version))
    for earlier, later in pairwise(ordered):
        if earlier.version == later.version:
            raise ValueError(
                f"duplicate migration version {earlier.version}: {earlier.name} and {later.name} "
                "cannot both claim it"
            )
    return ordered


def default_migrations() -> tuple[MigrationFile, ...]:
    """The migrations shipped inside the package."""
    return discover_migrations(files(_MIGRATIONS_PACKAGE))


def ensure_schema_table(conn: sqlite3.Connection) -> None:
    """Create the version table if absent. Idempotent — every entry point calls it first."""
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA_TABLE} (
            version     INTEGER NOT NULL PRIMARY KEY,
            name        TEXT    NOT NULL UNIQUE,
            checksum    TEXT    NOT NULL,
            applied_at  TEXT    NOT NULL
        ) STRICT
        """
    )


def applied_versions(conn: sqlite3.Connection) -> dict[int, str]:
    """Applied version number to the checksum recorded when it ran."""
    ensure_schema_table(conn)
    rows = conn.execute(f"SELECT version, checksum FROM {SCHEMA_TABLE} ORDER BY version")
    return {int(row["version"]): str(row["checksum"]) for row in rows}


def migrate(
    conn: sqlite3.Connection,
    migrations: Sequence[MigrationFile],
    *,
    backup_dir: Path | None = None,
) -> MigrationReport:
    """Apply every pending migration in version order; verify what was already applied.

    Args:
        conn: an open connection with foreign keys enabled (see :mod:`engine`).
        migrations: the full known set — applied ones too, so history can be checked.
        backup_dir: where to copy the database before touching it. A snapshot is taken only when the
            file already has schema and something is pending; there is nothing to recover from in a
            brand-new empty file.

    Raises:
        MigrationIntegrityError: an applied migration was edited or its file removed.
        sqlite3.Error: a statement failed — that migration rolled back and recorded nothing.
    """
    ensure_schema_table(conn)
    ordered = tuple(sorted(migrations, key=lambda item: item.version))
    recorded = applied_versions(conn)
    _verify_history(recorded, ordered)

    before = max(recorded) if recorded else None
    pending = tuple(item for item in ordered if item.version not in recorded)
    if not pending:
        return MigrationReport(from_version=before, to_version=before)

    snapshot_path: Path | None = None
    if backup_dir is not None and _holds_schema(conn):
        snapshot_path = snapshot(
            conn, Path(backup_dir), name=f"pre-migration-{pending[0].version:04d}.db"
        )

    applied = tuple(_apply_one(conn, item) for item in pending)
    return MigrationReport(
        applied=applied,
        snapshot_path=snapshot_path,
        from_version=before,
        to_version=pending[-1].version,
    )


def init_database(
    path: str | Path,
    *,
    migrations: Sequence[MigrationFile] | None = None,
    backup_dir: Path | None = None,
) -> MigrationReport:
    """Create the database at ``path`` if needed and bring it to the latest schema."""
    selected = default_migrations() if migrations is None else migrations
    conn = connect(path)
    try:
        return migrate(conn, selected, backup_dir=backup_dir)
    finally:
        conn.close()


def _verify_history(recorded: dict[int, str], ordered: Sequence[MigrationFile]) -> None:
    """Refuse to continue when applied history no longer matches its files."""
    by_version = {item.version: item for item in ordered}
    for version, checksum in sorted(recorded.items()):
        migration = by_version.get(version)
        if migration is None:
            raise MigrationIntegrityError(
                f"migration {version} is recorded as applied, but its file is missing; history "
                "would silently stop being reproducible"
            )
        if migration.checksum != checksum:
            raise MigrationIntegrityError(
                f"migration {version} ({migration.name}) changed since it was applied; write a new "
                "migration instead of editing one that has already run"
            )


def _holds_schema(conn: sqlite3.Connection) -> bool:
    """Whether the file contains anything besides the version table."""
    rows = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        f" AND name != '{SCHEMA_TABLE}'"
    )
    return int(rows.fetchone()[0]) > 0


def _apply_one(conn: sqlite3.Connection, migration: MigrationFile) -> AppliedMigration:
    """Run one migration atomically and record it."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in _iter_statements(migration.sql):
            conn.execute(statement)
        conn.execute(
            f"INSERT INTO {SCHEMA_TABLE} (version, name, checksum, applied_at) VALUES (?, ?, ?, ?)",
            (migration.version, migration.name, migration.checksum, _utc_iso()),
        )
    except sqlite3.Error:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return AppliedMigration(version=migration.version, name=migration.name)


def _iter_statements(sql: str) -> Iterator[str]:
    """Split a migration into statements without breaking literals or trigger bodies.

    Naive splitting on ';' would cut `VALUES ('a;b')` and every `BEGIN ... END` trigger in half.
    :func:`sqlite3.complete_statement` tracks quotes, comments and trigger bodies, so it is asked
    only where a statement could end — at each semicolon.
    """
    pending: list[str] = []
    for char in sql:
        pending.append(char)
        if char != ";":
            continue
        candidate = "".join(pending)
        if sqlite3.complete_statement(candidate):
            statement = candidate.strip()
            if not _is_comment_only(statement):
                yield statement
            pending.clear()

    remainder = "".join(pending).strip()
    if remainder and not _is_comment_only(remainder):
        raise MigrationError(f"migration ends with an incomplete statement: {remainder[:60]!r}")


def _is_comment_only(text: str) -> bool:
    """True when nothing but comments remains — trailing prose must not look like a statement.

    Both comment styles are stripped: SQLite's own `complete_statement` counts a block comment
    ending in `;` as a finished statement, so a migration whose last line is `/* see ADR-021 */;`
    would otherwise be handed to `execute()` as a statement that does nothing. The check never
    looks inside a string literal, so a value containing `--` is still a statement.
    """
    without_blocks = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return all(
        line.split("--", 1)[0].strip(";").strip() == "" for line in without_blocks.splitlines()
    )


def _utc_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")

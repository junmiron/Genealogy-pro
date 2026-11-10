"""Migration runner: ordering, checksums, atomicity and idempotence (Task 0.6).

The runner is where a schema change becomes permanent, so what matters are the properties that
protect a researcher's existing database: an applied migration must never be edited afterwards, a
half-applied migration must leave nothing behind, and running the same set twice must be a no-op.

Migrations here are written into a temporary directory rather than taken from the package, so the
runner can be tested against files that would be destructive if they were real.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.storage.engine import connect, table_names
from genealogy_pro.storage.migrator import (
    AppliedMigration,
    MigrationError,
    MigrationFile,
    MigrationIntegrityError,
    applied_versions,
    discover_migrations,
    ensure_schema_table,
    migrate,
    migration_checksum,
    normalize_sql,
)

CREATE_T = "CREATE TABLE t (id TEXT PRIMARY KEY);\n"


@pytest.fixture
def migrations_dir(tmp_path: Path) -> Iterator[Path]:
    directory = tmp_path / "migrations"
    directory.mkdir()
    yield directory


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "runner.db")
    try:
        yield connection
    finally:
        connection.close()


def write_migration(directory: Path, filename: str, sql: str) -> None:
    (directory / filename).write_text(sql, encoding="utf-8", newline="\n")


# ------------------------------------------------------------------ checksums


def test_normalize_sql_folds_windows_line_endings() -> None:
    assert normalize_sql("a\r\nb\r\n") == "a\nb\n"


def test_checksum_is_stable_across_checkout_line_ending_style() -> None:
    """The repo is checked out CRLF on Windows and LF elsewhere; one file must be one checksum."""
    lf = "CREATE TABLE t (id TEXT);\nINSERT INTO t VALUES ('x');\n"
    crlf = lf.replace("\n", "\r\n")
    assert migration_checksum(lf) == migration_checksum(crlf)


def test_checksum_changes_when_the_sql_changes() -> None:
    first = migration_checksum("CREATE TABLE t (id TEXT);\n")
    second = migration_checksum("CREATE TABLE t (id TEXT, extra TEXT);\n")
    assert first != second


# ------------------------------------------------------------------ discovery


def test_discovery_reads_only_versioned_sql_files(migrations_dir: Path) -> None:
    write_migration(migrations_dir, "0001_create_t.sql", CREATE_T)
    (migrations_dir / "notes.md").write_text("scratch", encoding="utf-8")
    found = discover_migrations(migrations_dir)
    assert [item.version for item in found] == [1]
    assert found[0].name == "create_t"


def test_discovery_orders_by_version_number_not_by_creation_order(migrations_dir: Path) -> None:
    write_migration(migrations_dir, "0003_c.sql", CREATE_T)
    write_migration(migrations_dir, "0001_a.sql", CREATE_T)
    write_migration(migrations_dir, "0002_b.sql", CREATE_T)
    assert [item.version for item in discover_migrations(migrations_dir)] == [1, 2, 3]


@pytest.mark.parametrize("filename", ["notes.sql", "1_create.sql", "abc_x.sql", "0001nospaces.sql"])
def test_discovery_rejects_unversioned_filenames(migrations_dir: Path, filename: str) -> None:
    """An unversioned `.sql` would be silently skipped forever — that must be loud instead."""
    write_migration(migrations_dir, filename, CREATE_T)
    with pytest.raises(ValueError, match=r"NNNN_name\.sql"):
        discover_migrations(migrations_dir)


def test_discovery_rejects_duplicate_version_numbers(migrations_dir: Path) -> None:
    """Two files claiming version 1 would make "applied" mean two different things."""
    write_migration(migrations_dir, "0001_a.sql", CREATE_T)
    write_migration(migrations_dir, "0001_b.sql", "CREATE TABLE u (id TEXT PRIMARY KEY);\n")
    with pytest.raises(ValueError, match="duplicate migration version"):
        discover_migrations(migrations_dir)


def test_discovery_reads_sql_verbatim(migrations_dir: Path) -> None:
    write_migration(migrations_dir, "0001_create_t.sql", CREATE_T)
    assert discover_migrations(migrations_dir)[0].sql == normalize_sql(CREATE_T)


# ------------------------------------------------------------------ applying


def test_fresh_database_records_the_version_it_applied(conn: sqlite3.Connection) -> None:
    report = migrate(conn, [MigrationFile(version=1, name="create_t", sql=CREATE_T)])
    assert [item.version for item in report.applied] == [1]
    assert table_names(conn) >= {"t", "schema_migration"}


def test_applied_version_records_checksum_and_timestamp(conn: sqlite3.Connection) -> None:
    migration = MigrationFile(version=1, name="create_t", sql=CREATE_T)
    migrate(conn, [migration])
    row = conn.execute("SELECT name, checksum, applied_at FROM schema_migration").fetchone()
    assert row["name"] == "create_t"
    assert row["checksum"] == migration_checksum(CREATE_T)
    parsed = datetime.fromisoformat(str(row["applied_at"]))
    assert parsed.tzinfo is not None and parsed.utcoffset() == UTC.utcoffset(None)


def test_second_run_applies_nothing(conn: sqlite3.Connection) -> None:
    """Idempotence: `CREATE TABLE t` has no IF NOT EXISTS, so re-running it would raise."""
    migration = MigrationFile(version=1, name="create_t", sql=CREATE_T)
    migrate(conn, [migration])
    report = migrate(conn, [migration])
    assert report.applied == ()
    assert report.up_to_date is True


def test_only_pending_versions_run(conn: sqlite3.Connection) -> None:
    first = MigrationFile(version=1, name="create_t", sql=CREATE_T)
    second = MigrationFile(
        version=2, name="create_u", sql="CREATE TABLE u (id TEXT PRIMARY KEY);\n"
    )
    migrate(conn, [first])
    report = migrate(conn, [first, second])
    assert [item.version for item in report.applied] == [2]


def test_migrations_apply_in_version_order(conn: sqlite3.Connection) -> None:
    """A later file may depend on an earlier one; directory order must not decide the outcome."""
    drop_late = MigrationFile(
        version=2, name="add_column", sql="ALTER TABLE t ADD COLUMN note TEXT;\n"
    )
    create_first = MigrationFile(version=1, name="create_t", sql=CREATE_T)
    report = migrate(conn, [drop_late, create_first])  # deliberately reversed input
    assert [item.version for item in report.applied] == [1, 2]
    columns = [row["name"] for row in conn.execute("PRAGMA table_info(t)")]
    assert "note" in columns


def test_semicolon_inside_a_literal_does_not_split_the_statement(conn: sqlite3.Connection) -> None:
    sql = "CREATE TABLE t (id TEXT PRIMARY KEY, note TEXT);\nINSERT INTO t VALUES ('a;b', 'x');\n"
    migrate(conn, [MigrationFile(version=1, name="create_t", sql=sql)])
    # Both columns landed: the INSERT ran whole, and ';' inside the literal was not a boundary.
    assert tuple(conn.execute("SELECT id, note FROM t").fetchone()) == ("a;b", "x")


# ------------------------------------------------------------------ failure handling


def test_failed_migration_leaves_no_partial_schema(conn: sqlite3.Connection) -> None:
    """Atomicity: a migration is applied fully or not at all, and its version is not recorded."""
    broken = (
        "CREATE TABLE half_built (id TEXT PRIMARY KEY);\nINSERT INTO no_such_table VALUES (1);\n"
    )
    with pytest.raises(sqlite3.OperationalError):
        migrate(conn, [MigrationFile(version=1, name="broken", sql=broken)])

    assert "half_built" not in table_names(conn)
    assert applied_versions(conn) == {}


def test_earlier_applied_versions_survive_a_later_failure(conn: sqlite3.Connection) -> None:
    good = MigrationFile(version=1, name="create_t", sql=CREATE_T)
    broken = MigrationFile(
        version=2, name="broken", sql="CREATE TABLE u (id TEXT);\nINSERT INTO nope VALUES (1);\n"
    )
    with pytest.raises(sqlite3.OperationalError):
        migrate(conn, [good, broken])

    assert list(applied_versions(conn)) == [1]
    assert "u" not in table_names(conn)


def test_editing_an_applied_migration_is_refused(conn: sqlite3.Connection) -> None:
    """Silent divergence is the failure worth guarding: history must stay what was applied."""
    original = MigrationFile(version=1, name="create_t", sql=CREATE_T)
    migrate(conn, [original])
    edited = MigrationFile(
        version=1,
        name="create_t",
        sql="CREATE TABLE t (id TEXT PRIMARY KEY, sneaky TEXT);\n",
    )
    with pytest.raises(MigrationIntegrityError, match="changed since it was applied"):
        migrate(conn, [edited])


def test_deleting_an_applied_migration_is_refused(conn: sqlite3.Connection) -> None:
    """A removed file would let version 1 be re-used for something else entirely."""
    original = MigrationFile(version=1, name="create_t", sql=CREATE_T)
    migrate(conn, [original])
    with pytest.raises(MigrationIntegrityError, match="missing"):
        migrate(conn, [])


def test_schema_table_exists_before_any_migration_runs(conn: sqlite3.Connection) -> None:
    """The version table cannot record itself, so it is bootstrapped separately."""
    ensure_schema_table(conn)
    assert applied_versions(conn) == {}
    ensure_schema_table(conn)  # idempotent bootstrap


def test_migrate_bootstraps_the_version_table_itself(conn: sqlite3.Connection) -> None:
    migrate(conn, [MigrationFile(version=1, name="create_t", sql=CREATE_T)])
    assert list(applied_versions(conn)) == [1]


# ------------------------------------------------------------------ the pre-migration snapshot
# SPEC §12: "Take a `gpro db backup` before every migration." The runner does it itself, so the
# promise does not depend on the researcher remembering.


def test_a_migration_snapshots_a_database_that_already_has_content(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    """The snapshot is the state *before* the change, readable as a database in its own right."""
    first = MigrationFile(version=1, name="create_t", sql=CREATE_T)
    second = MigrationFile(
        version=2, name="create_u", sql="CREATE TABLE u (id TEXT PRIMARY KEY);\n"
    )
    migrate(conn, [first])
    conn.execute("INSERT INTO t VALUES ('before')")
    conn.commit()

    report = migrate(conn, [first, second], backup_dir=tmp_path / "backups")

    assert report.snapshot_path is not None
    assert report.snapshot_path.name == "pre-migration-0002.db"

    snapshot = sqlite3.connect(report.snapshot_path)
    try:
        tables = {
            row[0]
            for row in snapshot.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        rows = snapshot.execute("SELECT id FROM t").fetchall()
    finally:
        snapshot.close()

    # The copy predates the pending migration: `u` is not in it, and the data it held is.
    assert "u" not in tables
    assert "t" in tables
    assert [row[0] for row in rows] == ["before"]


def test_an_empty_database_has_nothing_to_snapshot(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    """A brand-new file has no researcher data to protect; snapshotting it is noise, not safety."""
    backups = tmp_path / "backups"
    report = migrate(
        conn, [MigrationFile(version=1, name="create_t", sql=CREATE_T)], backup_dir=backups
    )

    assert report.snapshot_path is None
    assert not backups.exists()


def test_a_comment_only_statement_is_skipped_and_not_sent_to_sqlite(
    conn: sqlite3.Connection,
) -> None:
    """A migration whose prose ends in `;` is not a statement, and must not be executed."""
    sql = "-- this migration only renames a thing;\n" + CREATE_T
    report = migrate(conn, [MigrationFile(version=1, name="create_t", sql=sql)])

    assert [item.version for item in report.applied] == [1]
    assert table_names(conn) >= {"t"}


def test_a_migration_ending_without_a_semicolon_is_refused_before_it_runs(
    conn: sqlite3.Connection,
) -> None:
    """Half a statement is a broken file, not a statement SQLite can be asked to guess at."""
    with pytest.raises(MigrationError, match="incomplete statement"):
        migrate(conn, [MigrationFile(version=1, name="torn", sql="CREATE TABLE t (id TEXT)")])

    assert applied_versions(conn) == {}
    assert "t" not in table_names(conn)


def test_a_block_comment_in_a_migration_is_never_sent_to_sqlite(tmp_path: Path) -> None:
    """`sqlite3.complete_statement` calls `/* ... */;` a finished statement. Executing one is a
    no-op, but treating it as a statement makes a migration's statement list lie about what
    changed the schema — and a fragment that is *only* a comment is exactly the kind of thing a
    hand-edited migration file leaves behind."""
    sql = (
        "/* documents a decision, changes nothing */\n"
        "CREATE TABLE notes (id TEXT PRIMARY KEY);\n"
        "/* end of file */;"
    )
    (tmp_path / "0009_block_comment.sql").write_text(sql, encoding="utf-8")

    conn = connect(tmp_path / "blockcomment.db")
    try:
        report = migrate(conn, [MigrationFile(version=9, name="block_comment", sql=sql)])
        assert list(report.applied) == [AppliedMigration(version=9, name="block_comment")]
        assert conn.execute("PRAGMA table_info(notes)").fetchall()
        assert conn.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0] == 1
    finally:
        conn.close()


def test_a_comment_only_migration_is_not_recorded_as_a_statement(tmp_path: Path) -> None:
    """A block comment ending in `;` is not a statement.

    SQLite's own completeness check says `/* nothing */;` is complete, and executing it is a no-op
    that would still be recorded as an applied migration. The splitter drops it, so
    `applied_versions` lists only the statements that changed something.
    """
    path = tmp_path / "0001_comment_then_work.sql"
    path.write_text("/* nothing here; */\nCREATE TABLE t(x INTEGER);\n", encoding="utf-8")

    conn = sqlite3.connect(tmp_path / "comment.db")
    try:
        migrate(
            conn,
            (MigrationFile(version=1, name="comment_then_work", sql=path.read_text()),),
            backup_dir=tmp_path / "backups",
        )

        applied = conn.execute("SELECT version, checksum FROM schema_migration").fetchall()
        assert [row[0] for row in applied] == [1], "the version row is recorded once"
        assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 0
    finally:
        conn.close()


def test_a_migration_that_rolls_itself_back_is_not_recorded(conn: sqlite3.Connection) -> None:
    """SQLite can end a transaction from inside a statement, and the runner must not then try to
    roll back one that is already closed — that would turn a clean refusal into an error about the
    rollback itself.

    `RAISE(ROLLBACK)` is exactly that shape: the trigger aborts and closes the transaction before
    the exception reaches the runner.
    """
    migrate(conn, [MigrationFile(version=1, name="create_t", sql=CREATE_T)])
    conn.execute(
        "CREATE TRIGGER t_refuses BEFORE INSERT ON t "
        "BEGIN SELECT RAISE(ROLLBACK, 'injected rollback in the migration'); END"
    )

    with pytest.raises(sqlite3.Error, match="injected rollback"):
        migrate(
            conn,
            [
                MigrationFile(version=1, name="create_t", sql=CREATE_T),
                MigrationFile(version=2, name="fill_t", sql="INSERT INTO t VALUES ('x');"),
            ],
        )

    assert list(applied_versions(conn)) == [1]
    assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 0

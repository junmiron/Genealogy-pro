"""Migration 0004 — when the document itself was created or published (SPEC §5 `event_proximity`).

Why this column exists is arithmetic, not taste. SPEC §5 scores how contemporary a record is with
the event it records and gives "unknown" 0.40. While no source could carry its own date, *every*
source was unknown, so the ceiling for any claim in any database was::

    30·1 + 25·1 + 20·1 + 15·1 + 10·0.4 = 94  -> band `highly_likely`

and `PROVEN` (>= 95) was unreachable by construction -- not a weak tree, a dead proof standard, with
`change_status(PROVEN)` refusing every claim forever. These tests pin the column that removes that,
and pin that its absence still means "unknown" rather than a date somebody guessed.

The value is a raw genealogical string ("1884", "ABT 1852"), stored exactly as `claim.event_date`
is: parsing belongs to `normalization/dates.py`, so a record whose date no one can read yet keeps
whatever the document says instead of being rounded into a year that was never written.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import Source
from genealogy_pro.domain.enums import SourceTier
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import (
    applied_versions,
    default_migrations,
    init_database,
    migrate,
)
from genealogy_pro.storage.repositories import SourceRepository

STAMP = "2026-10-25T12:00:00+00:00"
RETRIEVED = datetime(2026, 10, 25, 12, 0, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "record-date.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


def seed_provider(conn: sqlite3.Connection) -> str:
    provider_id = new_id(IdPrefix.PROVIDER)
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, 'records', ?)",
        (provider_id, "Arquivo Histórico Diocesano", STAMP),
    )
    conn.commit()
    return provider_id


def source_columns(conn: sqlite3.Connection) -> dict[str, tuple[str, int]]:
    rows = conn.execute("PRAGMA table_info(source)").fetchall()
    return {str(row["name"]): (str(row["type"]), int(row["notnull"])) for row in rows}


# --- the column exists, and says nothing it was not told ------------------------


def test_the_schema_records_when_the_document_itself_was_created(
    conn: sqlite3.Connection,
) -> None:
    """Nullable on purpose. Most sources in a live tree have no recorded creation date, and a NOT
    NULL here would push whoever entered them to invent one -- which is how fabricated dates enter a
    genealogy."""
    assert "created_or_published" in source_columns(conn)
    assert source_columns(conn)["created_or_published"] == ("TEXT", 0)


def test_an_older_database_upgrades_without_inventing_a_date(tmp_path: Path) -> None:
    """The upgrade path is the one that actually runs against somebody's existing file.

    Every row written before this migration must read back as "nothing stated". Filling it with the
    retrieval date would look helpful and silently claim that every document was created the day it
    was downloaded -- which scores as maximally contemporary, the opposite of true.
    """
    database = tmp_path / "older.db"
    before_0004 = default_migrations()[:3]
    init_database(database, migrations=before_0004)

    connection = connect(database)
    try:
        provider_id = seed_provider(connection)
        connection.execute(
            "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, created_at)"
            " VALUES (?, ?, 'Baptismal register', 'AHDL libro 12 f.47v', ?, 1, ?)",
            ("SRC-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7", provider_id, STAMP, STAMP),
        )
        connection.commit()

        migrate(connection, default_migrations())

        assert 4 in applied_versions(connection)
        row = connection.execute(
            "SELECT created_or_published FROM source WHERE id = ?",
            ("SRC-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",),
        ).fetchone()
        assert row["created_or_published"] is None
    finally:
        connection.close()


# --- the repository carries it both ways ---------------------------------------


def test_a_known_record_date_survives_the_round_trip(conn: sqlite3.Connection) -> None:
    provider_id = seed_provider(conn)
    source = Source(
        id=new_id(IdPrefix.SOURCE),
        provider_id=provider_id,
        title="Rexistro de bautismos",
        citation="AHDL, San Bartolomeu de Socorros, libro 12, f.47v",
        retrieved_at=RETRIEVED,
        tier=SourceTier.PRIMARY,
        created_or_published="1884",
    )

    SourceRepository(conn).create(source, reason="fixture")

    assert SourceRepository(conn).get(source.id).created_or_published == "1884"


def test_a_source_with_nothing_stated_reads_back_as_none(conn: sqlite3.Connection) -> None:
    """NULL is a finding, not a gap to fill: it is what makes `event_proximity` score 0.40 and say
    so, instead of quietly assuming the document witnessed the event."""
    provider_id = seed_provider(conn)
    source = Source(
        id=new_id(IdPrefix.SOURCE),
        provider_id=provider_id,
        title="Cuaderno de familia",
        citation="family notebook, undated",
        retrieved_at=RETRIEVED,
        tier=SourceTier.ORAL_HISTORY,
    )

    SourceRepository(conn).create(source, reason="fixture")

    assert SourceRepository(conn).get(source.id).created_or_published is None


def test_the_audit_snapshot_carries_the_asserted_date(conn: sqlite3.Connection) -> None:
    """The log stores hashes plus a payload; if the new field were left out of the payload, an audit
    could not show *when* a claim's contemporaneity was asserted -- only that something changed."""
    provider_id = seed_provider(conn)
    source = Source(
        id=new_id(IdPrefix.SOURCE),
        provider_id=provider_id,
        title="Acta de defunción",
        citation="Registro Civil de Buenos Aires, tomo 41, f.203",
        retrieved_at=RETRIEVED,
        tier=SourceTier.PRIMARY,
        created_or_published="ABT 1902",
    )

    SourceRepository(conn).create(source, reason="fixture")

    payload = conn.execute(
        "SELECT after_json FROM provenance_log WHERE entity_id = ?", (source.id,)
    ).fetchone()["after_json"]
    assert json.loads(payload)["created_or_published"] == "ABT 1902"

"""GEDCOM import against a real database (Task 1.5 slice 7).

The synthetic profile fixture is the build target in miniature, so importing it pins the whole
chain: provider, tree source, persons with their `_UID` anchors, event and family claims, the
citation quality on a support, the married-name variant, the remote media object, and the place
queue. Running it twice pins mapping doc section 4's re-import rules.

One record in the fixture deliberately states no `_UID`. That case is the documented exception to
the no-op guarantee: the importer cannot match it, so it warns and creates a second person. Both
outcomes are pinned here, and the clean no-op is pinned on the same fixture bytes with a `_UID`
added to that record.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

import pytest

from genealogy_pro.gedcom.importer import (
    COUNT_KINDS,
    ImportCounts,
    ImportRequest,
    ImportResult,
    import_gedcom,
    render_import_summary,
)
from genealogy_pro.gedcom.repair import Finding, FindingCode, FindingSeverity
from genealogy_pro.storage.engine import connect, foreign_key_check, record_table_names
from genealogy_pro.storage.fts import search_name_variants
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    PersonRepository,
    RepositoryError,
    SourceRepository,
)

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)
MOMENT = datetime(2026, 10, 27, 9, 0, tzinfo=UTC)
I3_UID_LINE = b"1 _UID 11111111-2222-4333-8444-555555555555\r\n"
HEADER = "0 HEAD\r\n1 SOUR MyHeritage (GEDCOM 5.5.1)\r\n"
UID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
OTHER_UID = "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff"
SOURCE_UID = "eeeeeeee-ffff-4aaa-8bbb-cccccccccccc"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "import.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


def run(
    db: sqlite3.Connection,
    data: bytes | None = None,
    *,
    file_name: str = "synthetic_profile.ged",
    dry_run: bool = False,
) -> ImportResult:
    return import_gedcom(
        db,
        ImportRequest(
            data=FIXTURE.read_bytes() if data is None else data,
            file_name=file_name,
            retrieved_at=MOMENT,
            dry_run=dry_run,
        ),
    )


def count(db: sqlite3.Connection, table: str) -> int:
    row = db.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
    return 0 if row is None else int(row["n"])


def fully_identified_fixture() -> bytes:
    """The fixture bytes with a `_UID` added to the one record that states none."""
    data = FIXTURE.read_bytes()
    original = b"0 @I3@ INDI\r\n1 RIN 3\r\n"
    assert original in data
    return data.replace(original, b"0 @I3@ INDI\r\n" + I3_UID_LINE + b"1 RIN 3\r\n")


# ------------------------------------------------------------------ the whole file


def test_import_writes_the_synthetic_profile(db: sqlite3.Connection) -> None:
    """Every record the fixture can honestly represent lands in the database."""
    result = run(db)

    assert not result.aborted
    assert result.errors == 0
    assert result.counts["provider"].created == 1
    assert result.counts["source"].created == 2
    assert result.counts["person"].created == 3
    assert result.counts["name_variant"].created == 1
    assert result.counts["claim"].created == 7
    assert result.counts["evidence"].created == 8
    assert result.counts["evidence"].reused == 0
    assert result.counts["media"].created == 1
    assert result.counts["place_candidate"].created == 2
    assert result.counts["place_candidate"].reused == 0

    assert count(db, "person") == 3
    assert count(db, "claim") == 7
    assert count(db, "claim_role") == 7
    assert count(db, "evidence") == 8
    assert count(db, "claim_support") == 9
    assert count(db, "media_object") == 1
    assert count(db, "name_variant") == 1
    assert count(db, "place_candidate") == 2
    assert foreign_key_check(db) == ()

    unsupported = db.execute(
        "SELECT COUNT(*) AS n FROM claim c WHERE NOT EXISTS ("
        " SELECT 1 FROM claim_support cs"
        " WHERE cs.claim_id = c.id AND cs.removed_at IS NULL)"
    ).fetchone()
    assert unsupported["n"] == 0


def test_import_anchors_identity_on_uid_and_export_hash_only(db: sqlite3.Connection) -> None:
    """RIN and _UPD stay in the parse; a producer's record number is not an identity key."""
    run(db)

    tags = {str(row["tag"]) for row in db.execute("SELECT DISTINCT tag FROM external_ref")}
    assert tags == {"_UID", "export_sha256"}

    family = db.execute(
        "SELECT c.claim_type FROM external_ref r JOIN claim c ON c.id = r.entity_id"
        " WHERE r.tag = '_UID' AND r.value = 'cccccccc-dddd-4eee-8fff-aaaaaaaaaaaa'"
    ).fetchone()
    assert family is not None
    assert family["claim_type"] == "marriage"


def test_import_stores_the_married_name_and_the_remote_media_object(
    db: sqlite3.Connection,
) -> None:
    """The two things migration 0006 made possible are written by the ordinary import."""
    run(db)

    hits = search_name_variants(db, "lopez")
    assert [(hit.variant_name, hit.kind) for hit in hits] == [("López", "married")]

    media = db.execute("SELECT url, mime_type, sha256 FROM media_object").fetchone()
    assert media["url"] == "https://www.myheritage.com/photos/00000000.jpg"
    assert media["mime_type"] == "image/jpeg"
    assert media["sha256"] is None


def test_import_keeps_quay_on_the_support_it_qualifies(db: sqlite3.Connection) -> None:
    """QUAY is read from the citation and never inferred; it qualifies one link, not the source."""
    run(db)

    rows = db.execute(
        "SELECT cs.quality, cs.analysis_note FROM claim_support cs"
        " JOIN evidence e ON e.id = cs.evidence_id"
        " JOIN source s ON s.id = e.source_id"
        " WHERE s.title = 'Civil registry of Buenos Aires, Argentina'"
    ).fetchall()
    assert len(rows) == 2
    assert {row["quality"] for row in rows} == {3}
    assert {row["analysis_note"] for row in rows} == {"Civil registry entry for the individual"}


# ------------------------------------------------------------------ re-import


def test_reimport_of_a_fully_identified_file_writes_nothing(db: sqlite3.Connection) -> None:
    """Mapping doc section 4's no-op guarantee, on the fixture with every record identified."""
    data = fully_identified_fixture()
    first = run(db, data)
    assert first.counts["person"].created == 3
    tables = sorted(record_table_names(db))
    before = {table: count(db, table) for table in tables}
    provenance_before = count(db, "provenance_log")
    meta_before = db.execute("SELECT value FROM meta WHERE key = 'gedcom.last_import'").fetchone()[
        "value"
    ]

    second = run(db, data)

    assert all(counts.created == 0 and counts.updated == 0 for counts in second.counts.values())
    assert second.counts["person"].reused == 3
    assert second.counts["claim"].reused == 7
    assert second.counts["evidence"].reused == 8
    assert second.counts["place_candidate"].reused == 2
    assert {table: count(db, table) for table in tables} == before
    assert count(db, "provenance_log") == provenance_before
    assert (
        db.execute("SELECT value FROM meta WHERE key = 'gedcom.last_import'").fetchone()["value"]
        == meta_before
    )


def test_reimport_duplicates_only_the_record_without_a_uid(db: sqlite3.Connection) -> None:
    """The documented exception: no stable key means a fresh person, and a warning names it."""
    run(db)

    second = run(db)

    assert second.counts["person"].created == 1
    assert second.counts["person"].reused == 2
    assert second.counts["claim"].created == 3
    assert second.counts["claim"].reused == 4
    assert second.counts["source"].created == 0
    assert second.counts["evidence"].created == 0
    assert count(db, "person") == 4
    assert any(f.code is FindingCode.RECORD_WITHOUT_UID for f in second.findings)


def test_two_blocks_stating_the_same_claim_count_one_row(db: sqlite3.Connection) -> None:
    """A content-key match inside one file reuses the row it just created, and says so once."""
    data = person_file(
        UID,
        "1 BIRT\r\n2 DATE 8 SEP 1940\r\n1 BIRT\r\n2 DATE 8 SEP 1940\r\n",
    )

    result = run(db, data)

    assert result.counts["claim"].created == 1
    assert result.counts["claim"].reused == 0
    assert count(db, "claim") == 1


def test_dry_run_reports_what_it_would_write_and_writes_nothing(db: sqlite3.Connection) -> None:
    """A dry run is the real import rolled back, so its counts are not an estimate."""
    result = run(db, dry_run=True)

    assert result.dry_run
    assert not result.aborted
    assert result.counts["person"].created == 3
    assert count(db, "person") == 0
    assert count(db, "claim") == 0
    assert count(db, "provenance_log") == 0
    assert count(db, "meta") == 0

    real = run(db)
    assert real.counts["person"].created == 3
    assert count(db, "person") == 3


def test_reimport_updates_a_changed_person_in_place(db: sqlite3.Connection) -> None:
    """A changed NAME moves the existing person; it does not mint a second one."""

    def single(name: str) -> bytes:
        return (
            "0 HEAD\r\n"
            "1 SOUR MyHeritage (GEDCOM 5.5.1)\r\n"
            "0 @I1@ INDI\r\n"
            "1 _UID aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee\r\n"
            f"1 NAME {name}\r\n"
        ).encode()

    run(db, single("José /Fouron Bar/"))
    person = db.execute("SELECT id, surname FROM person").fetchone()

    result = run(db, single("José /Fouron/"))

    assert result.counts["person"].created == 0
    assert result.counts["person"].updated == 1
    stored = db.execute("SELECT id, surname FROM person").fetchall()
    assert len(stored) == 1
    assert stored[0]["id"] == person["id"]
    assert stored[0]["surname"] == "Fouron"
    actions = [
        str(row["action"])
        for row in db.execute(
            "SELECT action FROM provenance_log WHERE entity_id = ?"
            " AND reason IN ('GEDCOM import', 'GEDCOM re-import') ORDER BY seq",
            (person["id"],),
        )
    ]
    assert actions == ["created", "updated"]


def test_undecodable_file_aborts_before_any_write(db: sqlite3.Connection) -> None:
    """Guessing an encoding would corrupt names, so the import refuses the whole file."""
    result = run(db, b"\xff\xfe\x00not utf-8")

    assert result.aborted
    assert any(f.code is FindingCode.ENCODING_ISSUE for f in result.findings)
    assert all(counts.created == 0 for counts in result.counts.values())
    assert count(db, "person") == 0
    assert count(db, "provenance_log") == 0


def test_empty_file_aborts_before_any_write(db: sqlite3.Connection) -> None:
    """Nothing can be imported from nothing; the abort is a finding, not an exception."""
    result = run(db, b"")

    assert result.aborted
    assert any(f.code is FindingCode.EMPTY_FILE for f in result.findings)
    assert all(counts.created == 0 for counts in result.counts.values())
    assert count(db, "provider") == 0


# ------------------------------------------------------------------ guarded writes


def person_file(uid: str, body: str = "") -> bytes:
    """One identified person, so a test can vary a single line and keep everything else fixed."""
    return (f"{HEADER}0 @I1@ INDI\r\n1 _UID {uid}\r\n1 NAME Ana /García/\r\n{body}").encode()


def test_import_refuses_a_connection_that_already_holds_a_transaction(
    db: sqlite3.Connection,
) -> None:
    """A dry run has to roll back its own writes only, so the import owns the boundary."""
    db.execute("BEGIN")
    try:
        with pytest.raises(RepositoryError, match="own transaction"):
            run(db)
    finally:
        db.execute("ROLLBACK")

    assert count(db, "person") == 0


def test_a_retired_person_aborts_the_import_and_rolls_back_earlier_writes(
    db: sqlite3.Connection,
) -> None:
    """Re-importing into a retired identity would resurrect it; the whole run is rolled back."""
    run(db, person_file(OTHER_UID))
    person_id = db.execute("SELECT id FROM person").fetchone()["id"]
    PersonRepository(db).tombstone(person_id, reason="merged into a duplicate", at=MOMENT)
    sources_before = count(db, "source")

    both = (
        f"{HEADER}"
        "0 @I1@ INDI\r\n"
        f"1 _UID {UID}\r\n"
        "1 NAME Ana /García/\r\n"
        "0 @I2@ INDI\r\n"
        f"1 _UID {OTHER_UID}\r\n"
        "1 NAME Luis /García/\r\n"
    ).encode()

    with pytest.raises(RepositoryError, match="retired"):
        run(db, both)

    assert not db.in_transaction
    assert count(db, "person") == 1
    assert count(db, "source") == sources_before


def test_a_retired_source_aborts_the_import(db: sqlite3.Connection) -> None:
    """An identity key that names a retired document does not get a fresh row beside it."""
    data = (
        f"{HEADER}"
        "0 @S1@ SOUR\r\n"
        f"1 _UID {SOURCE_UID}\r\n"
        "1 DATA\r\n"
        "2 TEXT Parish register of A Coruña\r\n"
    ).encode()
    run(db, data)
    source_id = db.execute(
        "SELECT id FROM source WHERE title = 'Parish register of A Coruña'"
    ).fetchone()["id"]
    SourceRepository(db).tombstone(source_id, reason="superseded", at=MOMENT)

    with pytest.raises(RepositoryError, match="retired"):
        run(db, data)

    assert count(db, "source") == 2


def test_reimport_attaches_the_new_exports_tree_extract(db: sqlite3.Connection) -> None:
    """A changed export is a new retrieved document, so its extract joins the reused claim."""
    run(db, person_file(UID, "1 BIRT\r\n2 DATE 8 SEP 1940\r\n"))

    result = run(
        db, person_file(UID, "1 _UPD 2026-10-26T10:00:00Z\r\n1 BIRT\r\n2 DATE 8 SEP 1940\r\n")
    )

    assert result.counts["claim"].created == 0
    assert result.counts["claim"].updated == 1
    assert result.counts["source"].created == 1
    assert result.counts["evidence"].created == 1
    assert count(db, "claim") == 1
    assert count(db, "claim_support") == 2


def test_an_inline_source_is_reused_by_its_text(db: sqlite3.Connection) -> None:
    """`1 SOUR <text>` becomes a real source, found again by its own words, not by an id."""
    data = person_file(
        UID,
        "1 SOUR Parroquia de San Xoán\r\n"
        "2 TEXT Libro 3, folio 12\r\n"
        "1 BIRT\r\n"
        "2 DATE 8 SEP 1940\r\n",
    )
    first = run(db, data)
    assert first.counts["source"].created == 2

    second = run(db, data)

    assert second.counts["source"].reused == 2
    assert second.counts["claim"].reused == 1
    assert second.counts["evidence"].reused == 2
    assert count(db, "source") == 2
    assert count(db, "claim_support") == 2
    row = db.execute(
        "SELECT cs.quality, s.citation, s.tier FROM claim_support cs"
        " JOIN evidence e ON e.id = cs.evidence_id"
        " JOIN source s ON s.id = e.source_id"
        " WHERE s.title = 'Parroquia de San Xoán'"
    ).fetchone()
    assert row["quality"] is None
    assert row["citation"] == "Parroquia de San Xoán"
    assert row["tier"] == 4


def test_a_repeated_citation_line_does_not_duplicate_the_support(db: sqlite3.Connection) -> None:
    """The same extract cited twice in one record is one support, not a constraint violation."""
    data = (
        f"{HEADER}"
        "0 @S1@ SOUR\r\n"
        f"1 _UID {SOURCE_UID}\r\n"
        "1 DATA\r\n"
        "2 TEXT Parish register of A Coruña\r\n"
        "0 @I1@ INDI\r\n"
        f"1 _UID {UID}\r\n"
        "1 NAME Ana /García/\r\n"
        "1 SOUR @S1@\r\n"
        "2 TEXT Libro 3, folio 12\r\n"
        "1 SOUR @S1@\r\n"
        "2 TEXT Libro 3, folio 12\r\n"
        "1 BIRT\r\n"
        "2 DATE 8 SEP 1940\r\n"
    ).encode()

    result = run(db, data)

    assert result.counts["evidence"].created == 2
    assert count(db, "claim_support") == 2


def test_two_records_quoting_one_document_share_one_extract(db: sqlite3.Connection) -> None:
    """The extract index reuses a row created earlier in the same file, not just an old one."""
    data = (
        f"{HEADER}"
        "0 @S1@ SOUR\r\n"
        f"1 _UID {SOURCE_UID}\r\n"
        "1 DATA\r\n"
        "2 TEXT Parish register of A Coruña\r\n"
        "0 @I1@ INDI\r\n"
        f"1 _UID {UID}\r\n"
        "1 NAME Ana /García/\r\n"
        "1 SOUR @S1@\r\n"
        "2 TEXT Libro 3, folio 12\r\n"
        "1 BIRT\r\n"
        "2 DATE 8 SEP 1940\r\n"
        "0 @I2@ INDI\r\n"
        f"1 _UID {OTHER_UID}\r\n"
        "1 NAME Luis /García/\r\n"
        "1 SOUR @S1@\r\n"
        "2 TEXT Libro 3, folio 12\r\n"
        "1 BIRT\r\n"
        "2 DATE 11 MAR 1938\r\n"
    ).encode()

    result = run(db, data)

    assert result.counts["claim"].created == 2
    assert result.counts["evidence"].created == 3
    assert count(db, "claim_support") == 4
    shared = db.execute(
        "SELECT COUNT(*) AS n FROM evidence WHERE extracted_text = 'Libro 3, folio 12'"
    ).fetchone()["n"]
    assert shared == 1


def test_a_media_object_without_a_uid_is_reused_by_its_url(db: sqlite3.Connection) -> None:
    """The URL is the fallback identity a re-import can still match on."""
    data = (
        f"{HEADER}0 @O1@ OBJE\r\n1 FILE https://example.invalid/photo.jpg\r\n2 FORM image/jpeg\r\n"
    ).encode()
    first = run(db, data)
    assert first.counts["media"].created == 1
    assert any(f.code is FindingCode.RECORD_WITHOUT_UID for f in first.findings)

    second = run(db, data)

    assert second.counts["media"].reused == 1
    assert count(db, "media_object") == 1


# ------------------------------------------------------------------ the report


def summary_result(
    *,
    moved: Mapping[str, ImportCounts] | None = None,
    findings: tuple[Finding, ...] = (),
    aborted: bool = False,
    dry_run: bool = False,
) -> ImportResult:
    """An ImportResult for the renderer, with every counted kind present."""
    counts = {kind: ImportCounts() for kind in COUNT_KINDS}
    counts.update(moved or {})
    return ImportResult(
        counts=MappingProxyType(counts),
        findings=findings,
        gaps=(),
        aborted=aborted,
        dry_run=dry_run,
    )


@pytest.mark.parametrize(
    ("aborted", "dry_run", "header"),
    [
        (False, False, "import complete"),
        (False, True, "import dry run: nothing written"),
        (True, False, "import aborted: nothing written"),
    ],
)
def test_summary_header_says_whether_anything_was_written(
    aborted: bool, dry_run: bool, header: str
) -> None:
    text = render_import_summary(summary_result(aborted=aborted, dry_run=dry_run))

    assert text.splitlines() == [
        header,
        "findings: 0 error(s), 0 warning(s); coverage gaps: 0 individual(s)",
    ]


def test_summary_lists_only_the_kinds_that_moved_and_counts_each_severity() -> None:
    text = render_import_summary(
        summary_result(
            moved={"person": ImportCounts(created=3), "claim": ImportCounts(reused=7)},
            findings=(
                Finding(FindingCode.EMPTY_FILE, FindingSeverity.ERROR, "no GEDCOM lines"),
                Finding(FindingCode.RECORD_WITHOUT_UID, FindingSeverity.WARNING, "no _UID"),
            ),
        )
    )

    assert text.splitlines() == [
        "import complete",
        "  person: 3 created, 0 updated, 0 reused",
        "  claim: 0 created, 0 updated, 7 reused",
        "findings: 1 error(s), 1 warning(s); coverage gaps: 0 individual(s)",
    ]


def test_an_import_refuses_to_roll_back_a_transaction_sqlite_already_closed(
    db: sqlite3.Connection,
) -> None:
    """SPEC §6 rule 5: the writer rolls back only a transaction it still owns.

    A trigger that ends the transaction from inside a statement (`RAISE(ROLLBACK)`) leaves the
    importer's `ROLLBACK` nothing to roll back. The guard checks `in_transaction` first, so the
    researcher sees the sqlite error that actually stopped the import rather than a second
    exception about a transaction that is already gone.
    """
    db.execute(
        "CREATE TRIGGER t_refuses BEFORE INSERT ON person "
        "BEGIN SELECT RAISE(ROLLBACK, 'injected rollback mid-import'); END"
    )
    db.commit()

    gedcom = b"0 HEAD\r\n1 CHAR UTF-8\r\n0 @I1@ INDI\r\n1 NAME Rollback, Test\r\n0 TRLR\r\n"

    with pytest.raises(sqlite3.Error, match="injected rollback mid-import"):
        import_gedcom(
            db,
            ImportRequest(data=gedcom, file_name="trigger.ged", retrieved_at=MOMENT),
        )

    assert count(db, "person") == 0
    assert not db.in_transaction

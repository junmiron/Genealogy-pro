"""Schema added by 0002: the SUPPORTS edge, score components, source lineage.

These constraints are asserted through raw SQL rather than through repositories, because putting
them in the database is what makes them hold for *everything* that writes — a hand-edited file, a
future import path, a restore repaired with a SQLite shell. A test that only exercised Python would
prove Python, not the schema.

`source_derivation` earns its place by one query, tested at the bottom of this file: copies of the
same original record held on two websites must count as one witness, not two. Without lineage that
distinction is invisible to the database, and a duplicate would satisfy `PROVEN`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

STAMP = "2026-10-24T12:00:00+00:00"


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "support.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


# ------------------------------------------------------------------ seeding
# Every NOT NULL column is named explicitly. A helper that omitted one would make constraint tests
# pass for the wrong reason: the INSERT would fail on the missing value instead of on the rule under
# test, and a green suite would be reporting nothing.


def insert(conn: sqlite3.Connection, table: str, **columns: object) -> None:
    names = ", ".join(columns)
    marks = ", ".join("?" for _ in columns)
    conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(columns.values()))
    conn.commit()


def seed_provider(conn: sqlite3.Connection, name: str = "MyHeritage") -> str:
    provider_id = new_id(IdPrefix.PROVIDER)
    insert(conn, "provider", id=provider_id, name=name, kind="trees", created_at=STAMP)
    return provider_id


def seed_source(
    conn: sqlite3.Connection, provider_name: str = "MyHeritage", title: str = "Rexistro parroquial"
) -> str:
    source_id = new_id(IdPrefix.SOURCE)
    insert(
        conn,
        "source",
        id=source_id,
        provider_id=seed_provider(conn, provider_name),
        title=title,
        citation="Parroquial de San Bartolomeu, libro 12, f.47v",
        retrieved_at=STAMP,
        tier=1,
        created_at=STAMP,
    )
    return source_id


def seed_evidence(conn: sqlite3.Connection, source_id: str) -> str:
    evidence_id = new_id(IdPrefix.EVIDENCE)
    insert(
        conn,
        "evidence",
        id=evidence_id,
        source_id=source_id,
        evidence_type="baptism",
        extracted_text="Xoan, fillo de Xoan e de Maria",
        created_at=STAMP,
    )
    return evidence_id


def seed_person(conn: sqlite3.Connection) -> str:
    person_id = new_id(IdPrefix.PERSON)
    insert(conn, "person", id=person_id, normalized_name="Xoan Munoz Carballa", created_at=STAMP)
    return person_id


def seed_claim(conn: sqlite3.Connection) -> str:
    claim_id = new_id(IdPrefix.CLAIM)
    insert(
        conn,
        "claim",
        id=claim_id,
        claim_type="birth",
        subject_person_id=seed_person(conn),
        created_at=STAMP,
    )
    return claim_id


def seed_support(
    conn: sqlite3.Connection,
    claim_id: str,
    evidence_id: str,
    *,
    quality: int | None = None,
    analysis_note: str = "",
) -> int:
    insert(
        conn,
        "claim_support",
        claim_id=claim_id,
        evidence_id=evidence_id,
        quality=quality,
        analysis_note=analysis_note,
        created_at=STAMP,
    )
    row = conn.execute("SELECT id FROM claim_support ORDER BY id DESC LIMIT 1").fetchone()
    return int(row["id"])


# ------------------------------------------------------------------ the SUPPORTS edge


def test_a_claim_can_be_linked_to_its_evidence(conn: sqlite3.Connection) -> None:
    claim_id = seed_claim(conn)
    evidence_id = seed_evidence(conn, seed_source(conn))

    seed_support(conn, claim_id, evidence_id)

    stored = conn.execute("SELECT * FROM claim_support").fetchone()
    assert (stored["claim_id"], stored["evidence_id"]) == (claim_id, evidence_id)


def test_quality_is_null_until_the_researcher_asserts_one(conn: sqlite3.Connection) -> None:
    """NULL means "inherit the source's tier"; 1 would mean a judgement of no quality given."""
    claim_id = seed_claim(conn)
    seed_support(conn, claim_id, seed_evidence(conn, seed_source(conn)))

    assert conn.execute("SELECT quality FROM claim_support").fetchone()["quality"] is None


@pytest.mark.parametrize("quality", [0, 1, 2, 3])
def test_the_four_gedcom_citation_quality_values_are_accepted(
    conn: sqlite3.Connection, quality: int
) -> None:
    """GEDCOM 5.5.1 QUALITY_OF_DATA is 0..3 on the citation; round-tripping needs all four."""
    claim_id = seed_claim(conn)
    seed_support(conn, claim_id, seed_evidence(conn, seed_source(conn)), quality=quality)

    assert conn.execute("SELECT quality FROM claim_support").fetchone()["quality"] == quality


@pytest.mark.parametrize("quality", [-1, 4, 100])
def test_quality_outside_the_citation_vocabulary_is_rejected(
    conn: sqlite3.Connection, quality: int
) -> None:
    claim_id = seed_claim(conn)
    evidence_id = seed_evidence(conn, seed_source(conn))

    with pytest.raises(sqlite3.IntegrityError):
        seed_support(conn, claim_id, evidence_id, quality=quality)


def test_a_non_numeric_quality_is_rejected_by_the_strict_table(conn: sqlite3.Connection) -> None:
    """STRICT refuses "primary" instead of coercing it to 0 and quietly losing the assertion."""
    claim_id = seed_claim(conn)
    evidence_id = seed_evidence(conn, seed_source(conn))

    with pytest.raises(sqlite3.IntegrityError):
        seed_support(conn, claim_id, evidence_id, quality="primary")  # type: ignore[arg-type]


def test_the_analysis_note_defaults_to_empty_text_not_null(conn: sqlite3.Connection) -> None:
    """An unwritten note is blank; NULL would read as "this column was never populated"."""
    claim_id = seed_claim(conn)
    insert(
        conn,
        "claim_support",
        claim_id=claim_id,
        evidence_id=seed_evidence(conn, seed_source(conn)),
        quality=None,
        created_at=STAMP,
    )

    assert conn.execute("SELECT analysis_note FROM claim_support").fetchone()["analysis_note"] == ""


def test_a_support_link_cannot_be_created_without_saying_when(conn: sqlite3.Connection) -> None:
    """No DEFAULT on created_at: stamping "now" would date a link made during an old import."""
    claim_id = seed_claim(conn)
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            conn,
            "claim_support",
            claim_id=claim_id,
            evidence_id=seed_evidence(conn, seed_source(conn)),
        )


def test_one_live_link_per_pair_is_enforced(conn: sqlite3.Connection) -> None:
    claim_id = seed_claim(conn)
    evidence_id = seed_evidence(conn, seed_source(conn))
    seed_support(conn, claim_id, evidence_id)

    with pytest.raises(sqlite3.IntegrityError):
        seed_support(conn, claim_id, evidence_id, analysis_note="duplicate")


def test_a_removed_link_stays_and_the_pair_can_be_asserted_again(conn: sqlite3.Connection) -> None:
    """Un-linking is a tombstone; re-linking later is a new row, so the sequence survives."""
    claim_id = seed_claim(conn)
    evidence_id = seed_evidence(conn, seed_source(conn))
    first = seed_support(conn, claim_id, evidence_id)

    conn.execute("UPDATE claim_support SET removed_at = ? WHERE id = ?", (STAMP, first))
    conn.commit()
    second = seed_support(conn, claim_id, evidence_id, analysis_note="re-asserted after review")

    live = conn.execute(
        "SELECT COUNT(*) AS n FROM claim_support WHERE removed_at IS NULL"
    ).fetchone()
    assert (live["n"], first != second) == (1, True)
    assert conn.execute("SELECT COUNT(*) AS n FROM claim_support").fetchone()["n"] == 2


@pytest.mark.parametrize(
    ("table", "column"),
    [("claim", "claim_id"), ("evidence", "evidence_id")],
)
def test_a_support_link_refuses_to_be_erased_with_its_endpoints(
    conn: sqlite3.Connection, table: str, column: str
) -> None:
    """RESTRICT both ways: removing a conclusion cannot silently drop what backed it."""
    claim_id = seed_claim(conn)
    evidence_id = seed_evidence(conn, seed_source(conn))
    seed_support(conn, claim_id, evidence_id)

    value = claim_id if table == "claim" else evidence_id
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(f"DELETE FROM {table} WHERE id = ?", (value,))


def test_a_link_to_evidence_that_does_not_exist_is_refused(conn: sqlite3.Connection) -> None:
    """The SUPPORTS edge cannot point at a phantom extract to satisfy "claims need evidence"."""
    claim_id = seed_claim(conn)
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            conn,
            "claim_support",
            claim_id=claim_id,
            evidence_id=new_id(IdPrefix.EVIDENCE),
            quality=None,
            created_at=STAMP,
        )


# ------------------------------------------------------------------ score components


def test_each_component_is_stored_as_its_own_row(conn: sqlite3.Connection) -> None:
    """SPEC §5 requires the values behind a score, not only the total."""
    claim_id = seed_claim(conn)
    for component, value in (
        ("source_quality", 1.0),
        ("independence", 0.8),
        ("corroboration", 0.6),
        ("consistency", 1.0),
        ("event_proximity", 0.4),
    ):
        insert(
            conn,
            "claim_score_component",
            claim_id=claim_id,
            component=component,
            value=value,
            weight=20.0,
            policy_version=1,
        )

    stored = conn.execute("SELECT COUNT(*) AS n FROM claim_score_component").fetchone()
    assert stored["n"] == 5


@pytest.mark.parametrize("value", [-0.001, 1.001, 2.0])
def test_a_component_outside_the_unit_interval_is_rejected(
    conn: sqlite3.Connection, value: float
) -> None:
    claim_id = seed_claim(conn)
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            conn,
            "claim_score_component",
            claim_id=claim_id,
            component="corroboration",
            value=value,
            weight=20.0,
            policy_version=1,
        )


@pytest.mark.parametrize("value", [0.0, 1.0])
def test_the_ends_of_the_component_interval_are_allowed(
    conn: sqlite3.Connection, value: float
) -> None:
    """`consistency` is exactly 0.0 for unresolved major conflict and 1.0 for none."""
    claim_id = seed_claim(conn)
    insert(
        conn,
        "claim_score_component",
        claim_id=claim_id,
        component="consistency",
        value=value,
        weight=15.0,
        policy_version=1,
    )

    assert conn.execute("SELECT value FROM claim_score_component").fetchone()["value"] == value


@pytest.mark.parametrize("weight", [-1.0, 100.5])
def test_a_weight_outside_the_hundred_point_scale_is_rejected(
    conn: sqlite3.Connection, weight: float
) -> None:
    claim_id = seed_claim(conn)
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            conn,
            "claim_score_component",
            claim_id=claim_id,
            component="source_quality",
            value=0.5,
            weight=weight,
            policy_version=1,
        )


def test_a_component_cannot_be_recorded_twice_for_one_claim(conn: sqlite3.Connection) -> None:
    """Two `corroboration` rows for one claim would make the persisted explanation ambiguous."""
    claim_id = seed_claim(conn)
    insert(
        conn,
        "claim_score_component",
        claim_id=claim_id,
        component="corroboration",
        value=0.6,
        weight=20.0,
        policy_version=1,
    )

    with pytest.raises(sqlite3.IntegrityError):
        insert(
            conn,
            "claim_score_component",
            claim_id=claim_id,
            component="corroboration",
            value=0.85,
            weight=20.0,
            policy_version=1,
        )


def test_the_same_component_name_can_be_reused_across_claims(conn: sqlite3.Connection) -> None:
    for _ in range(2):
        insert(
            conn,
            "claim_score_component",
            claim_id=seed_claim(conn),
            component="corroboration",
            value=0.6,
            weight=20.0,
            policy_version=1,
        )

    assert conn.execute("SELECT COUNT(*) AS n FROM claim_score_component").fetchone()["n"] == 2


# ------------------------------------------------------------------ source lineage


def test_a_source_cannot_be_recorded_as_its_own_original(conn: sqlite3.Connection) -> None:
    """A self-loop leaves "root original" undefined and the independence walk non-terminating."""
    source_id = seed_source(conn)
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            conn,
            "source_derivation",
            derivative_source_id=source_id,
            original_source_id=source_id,
            created_at=STAMP,
        )


def test_an_original_cannot_be_deleted_while_a_copy_points_at_it(conn: sqlite3.Connection) -> None:
    """The original is what the copy means; deleting it would orphan the lineage silently."""
    original = seed_source(conn, "Arquivo Diocesano")
    copy = seed_source(conn, "FamilySearch")
    insert(
        conn,
        "source_derivation",
        derivative_source_id=copy,
        original_source_id=original,
        created_at=STAMP,
    )

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM source WHERE id = ?", (original,))


def test_one_live_derivation_per_pair_is_enforced(conn: sqlite3.Connection) -> None:
    original = seed_source(conn, "Arquivo Diocesano")
    copy = seed_source(conn, "MyHeritage")
    insert(
        conn,
        "source_derivation",
        derivative_source_id=copy,
        original_source_id=original,
        created_at=STAMP,
    )

    with pytest.raises(sqlite3.IntegrityError):
        insert(
            conn,
            "source_derivation",
            derivative_source_id=copy,
            original_source_id=original,
            created_at=STAMP,
        )


def test_a_tombstoned_derivation_may_be_corrected_by_a_new_row(conn: sqlite3.Connection) -> None:
    """Wrong lineage is re-asserted against the right original; the mistake stays visible."""
    first_original = seed_source(conn, "Arquivo Diocesano")
    other_original = seed_source(conn, "Diputacion")
    copy = seed_source(conn, "MyHeritage")
    insert(
        conn,
        "source_derivation",
        derivative_source_id=copy,
        original_source_id=first_original,
        created_at=STAMP,
    )

    conn.execute(
        "UPDATE source_derivation SET removed_at = ? WHERE original_source_id = ?",
        (STAMP, first_original),
    )
    conn.commit()
    insert(
        conn,
        "source_derivation",
        derivative_source_id=copy,
        original_source_id=other_original,
        created_at=STAMP,
    )

    live = conn.execute(
        "SELECT COUNT(*) AS n FROM source_derivation WHERE removed_at IS NULL"
    ).fetchone()
    assert live["n"] == 1


def test_a_derivative_may_record_several_originals(conn: sqlite3.Connection) -> None:
    """An index or transcribed summary draws on many registers; one column could not hold that."""
    first = seed_source(conn, "Bautismos 1601-1650")
    second = seed_source(conn, "Matrimonios 1601-1650")
    index = seed_source(conn, "Indexo de Cambados")
    for original in (first, second):
        insert(
            conn,
            "source_derivation",
            derivative_source_id=index,
            original_source_id=original,
            created_at=STAMP,
        )

    assert conn.execute("SELECT COUNT(*) AS n FROM source_derivation").fetchone()["n"] == 2


# ------------------------------------------------------------------ why lineage exists
# The independence rule in professional practice counts *original records*, not websites. These two
# tests are the reason `source_derivation` is in the schema rather than a comment saying be careful.

ROOT_ORIGINALS_SQL = """
WITH RECURSIVE upward(src, node) AS (
    SELECT s.id, s.id
    FROM claim_support cs
    JOIN evidence e ON e.id = cs.evidence_id
    JOIN source   s ON s.id = e.source_id
    WHERE cs.claim_id = :claim AND cs.removed_at IS NULL
    UNION ALL
    SELECT upward.src, sd.original_source_id
    FROM upward
    JOIN source_derivation sd
      ON sd.derivative_source_id = upward.node AND sd.removed_at IS NULL
)
SELECT COUNT(DISTINCT node) AS roots
FROM upward u
WHERE NOT EXISTS (
    SELECT 1 FROM source_derivation sd2
    WHERE sd2.derivative_source_id = u.node AND sd2.removed_at IS NULL
)
"""


def count_roots(conn: sqlite3.Connection, claim_id: str) -> int:
    row = conn.execute(ROOT_ORIGINALS_SQL, {"claim": claim_id}).fetchone()
    return int(row["roots"])


def test_two_websites_holding_the_same_register_page_are_one_witness(
    conn: sqlite3.Connection,
) -> None:
    """The false `PROVEN` this prevents: two providers, one original record, zero corroboration."""
    claim_id = seed_claim(conn)
    original = seed_source(conn, "Arquivo Diocesano de Santiago", title="Bautismos, libro 12")
    for provider in ("MyHeritage", "FamilySearch"):
        copy = seed_source(conn, provider, title="Bautismos, libro 12, f.47v (imagen)")
        insert(
            conn,
            "source_derivation",
            derivative_source_id=copy,
            original_source_id=original,
            created_at=STAMP,
        )
        seed_support(conn, claim_id, seed_evidence(conn, copy))

    providers = conn.execute(
        "SELECT COUNT(DISTINCT s.provider_id) AS n FROM claim_support cs"
        " JOIN evidence e ON e.id = cs.evidence_id"
        " JOIN source s ON s.id = e.source_id"
        " WHERE cs.claim_id = ? AND cs.removed_at IS NULL",
        (claim_id,),
    ).fetchone()

    assert providers["n"] == 2  # what a provider count would have reported
    assert count_roots(conn, claim_id) == 1  # what actually corroborates


def test_a_genuinely_second_record_makes_two_witnesses(conn: sqlite3.Connection) -> None:
    """Parish baptism plus civil birth record: different originals, so the gate can be satisfied."""
    claim_id = seed_claim(conn)
    parish_copy = seed_source(conn, "MyHeritage", title="Bautismos, libro 12")
    insert(
        conn,
        "source_derivation",
        derivative_source_id=parish_copy,
        original_source_id=seed_source(conn, "Arquivo Diocesano", title="Bautismos, libro 12"),
        created_at=STAMP,
    )
    seed_support(conn, claim_id, seed_evidence(conn, parish_copy))
    seed_support(conn, claim_id, seed_evidence(conn, seed_source(conn, "Rexistro Civil")))

    assert count_roots(conn, claim_id) == 2


def test_an_undeclared_source_counts_as_its_own_root(conn: sqlite3.Connection) -> None:
    """Absence of lineage means absence of knowledge, not a hidden duplicate: it counts as one."""
    claim_id = seed_claim(conn)
    seed_support(conn, claim_id, seed_evidence(conn, seed_source(conn)))

    assert count_roots(conn, claim_id) == 1


def test_a_tombstoned_derivation_no_longer_collapses_the_two_records(
    conn: sqlite3.Connection,
) -> None:
    """Removing a wrong attribution restores both records as separate witnesses."""
    claim_id = seed_claim(conn)
    shared_original = seed_source(conn, "Arquivo Diocesano")
    first = seed_source(conn, "MyHeritage")
    second = seed_source(conn, "FamilySearch")
    for copy in (first, second):
        insert(
            conn,
            "source_derivation",
            derivative_source_id=copy,
            original_source_id=shared_original,
            created_at=STAMP,
        )
        seed_support(conn, claim_id, seed_evidence(conn, copy))

    assert count_roots(conn, claim_id) == 1
    conn.execute(
        "UPDATE source_derivation SET removed_at = ? WHERE derivative_source_id = ?",
        (STAMP, second),
    )
    conn.commit()

    assert count_roots(conn, claim_id) == 2

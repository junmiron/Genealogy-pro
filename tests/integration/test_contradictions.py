"""Filing, reading and closing disagreements -- and what they cost a conclusion (Task 1.3).

Every test here runs against a real SQLite file because the point of Task 1.3 is that a
contradiction *exists* somewhere queryable. Nothing could write one before now: SPEC §5's
`consistency` component always read "no conflicting evidence", every claim collected those 15
points for free, and the gate's `unresolved_major_conflicts = 0` passed by counting an empty table.

Three things are pinned at this level rather than in the unit suite:

* **the database itself** refuses what SQL can express -- a severity outside the vocabulary, a
  timestamp with no outcome, a third side -- so a restored archive or a hand-edited file cannot
  smuggle them in past Python;
* **the gate's behaviour splits on severity**: an open major blocks `PROVEN`, an open minor does
  not, and both counts are reported separately so the UI can say which one it is looking at;
* **a row and its audit entry arrive together**, including the two side rows that make a conflict
  re-scorable instead of merely readable.

What the *entity* refuses (`reconciled` naming a winner, a preferred side with nothing behind it)
is pinned in `tests/unit/evidence/test_contradictions.py`. Two of those appear below anyway,
because storage can reach them by another route: a row filed before anyone attributed its sides,
or restored without them.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import (
    Claim,
    Contradiction,
    ContradictionResolution,
    ContradictionSide,
    Evidence,
    Person,
    Source,
)
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ConflictSeverity,
    EvidenceType,
    ProviderKind,
    ResolutionOutcome,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.domain.scoring import ComponentScores
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import default_migrations, init_database, migrate
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    ContradictionRepository,
    DuplicateContradictionError,
    EvidenceRepository,
    PersonRepository,
    RecordNotFoundError,
    RepositoryError,
    SourceRepository,
)

MOMENT = datetime(2026, 10, 25, 12, 0, tzinfo=UTC)

#: Two statements about one birth that cannot both be true of it.
PARISH_DATE = "bautisado a 12 de marzo de 1884"
CIVIL_DATE = "nació el 3 de abril de 1890"


# ------------------------------------------------------------------ fixtures and seeding


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "contradictions.db"
    init_database(path)
    return path


@pytest.fixture
def conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(db_path)
    try:
        yield connection
    finally:
        connection.close()


def add_person(conn: sqlite3.Connection, name: str = "SEOANE OTERO, ENCARNA") -> str:
    person_id = new_id(IdPrefix.PERSON)
    PersonRepository(conn).create(Person(id=person_id, normalized_name=name), reason="fixture")
    return person_id


def add_extract(
    conn: sqlite3.Connection,
    *,
    provider: str = "Arquivo Histórico Diocesano de Lugo",
    citation: str = "AHDL, libro 12, f.47v",
    text: str = PARISH_DATE,
) -> str:
    """One source with one extract, through the repositories; returns the evidence id."""
    provider_id = new_id(IdPrefix.PROVIDER)
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        (provider_id, provider, ProviderKind.RECORDS.value, MOMENT.isoformat()),
    )

    source_id = new_id(IdPrefix.SOURCE)
    SourceRepository(conn).create(
        Source(
            id=source_id,
            provider_id=provider_id,
            title="Rexistro de bautismos",
            citation=citation,
            retrieved_at=MOMENT,
            tier=SourceTier.PRIMARY,
            created_or_published="1884",
        ),
        reason="fixture",
    )

    evidence_id = new_id(IdPrefix.EVIDENCE)
    EvidenceRepository(conn).create(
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


def well_supported_claim(conn: sqlite3.Connection) -> str:
    """A conclusion passing every gate condition except conflicts, so severity is the only variable.

    Two providers, two documents, no derivation between them -- therefore two distinct root
    originals -- and a score in the `proven` band. Anything weaker and a test claiming "the conflict
    blocked proof" would pass for the wrong reason.
    """
    person_id = add_person(conn)
    parish = add_extract(conn)
    civil = add_extract(conn, provider="Rexistro Civil de Lugo", citation="RGC Lugo, f.121")

    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.BIRTH,
        subject_person_id=person_id,
        status=ClaimStatus.HYPOTHESIS,
        value="12 March 1884",
    )
    repo = ClaimRepository(conn)
    repo.create(claim, (parish, civil), reason="fixture")
    repo.set_score(claim.id, ComponentScores.without_explanation(total=97, policy_version=1))
    return claim.id


def two_sides(
    first: str = PARISH_DATE, second: str = CIVIL_DATE
) -> tuple[ContradictionSide, ContradictionSide]:
    """The alternatives of one disagreement, attributed to nothing."""
    return (
        ContradictionSide(side=1, assertion=first),
        ContradictionSide(side=2, assertion=second),
    )


def make_conflict(
    subject_kind: str,
    subject_id: str,
    sides: tuple[ContradictionSide, ContradictionSide] | None = None,
    *,
    field_name: str = "event_date",
    severity: ConflictSeverity = ConflictSeverity.MAJOR,
) -> Contradiction:
    """A disagreement between two statements about one field of one record."""
    return Contradiction(
        id=new_id(IdPrefix.CONTRADICTION),
        subject_kind=subject_kind,
        subject_id=subject_id,
        field_name=field_name,
        explanation="The parish register and the civil record give incompatible birth dates.",
        severity=severity,
        sides=two_sides() if sides is None else sides,
    )


def resolved_in_favour(side: int) -> ContradictionResolution:
    return ContradictionResolution(
        outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=side
    )


def reconciled() -> ContradictionResolution:
    return ContradictionResolution(outcome=ResolutionOutcome.RECONCILED)


def contradiction_count(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) AS n FROM contradiction").fetchone()
    return int(row["n"])


def audit_count(conn: sqlite3.Connection, entity_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM provenance_log WHERE entity_id = ?", (entity_id,)
    ).fetchone()
    return int(row["n"])


def filed_conflict_id(conn: sqlite3.Connection, subject_id: str) -> str:
    """File the default disagreement and hand back its id, for the SQL-refusal tests."""
    event = ContradictionRepository(conn).record(make_conflict("claim", subject_id))
    return str(event.entity_id)


# ------------------------------------------------------------------ filing both sides


def test_filing_keeps_both_alternatives_and_leaves_the_conflict_open(
    conn: sqlite3.Connection,
) -> None:
    claim_id = well_supported_claim(conn)

    filed = ContradictionRepository(conn).record(make_conflict("claim", claim_id))

    stored = ContradictionRepository(conn).get(filed.entity_id)
    assert stored is not None
    assert stored.severity is ConflictSeverity.MAJOR
    assert stored.resolution is None
    assert [side.assertion for side in stored.sides] == [PARISH_DATE, CIVIL_DATE]


def test_filing_writes_the_conflict_its_sides_and_one_audit_entry(
    conn: sqlite3.Connection,
) -> None:
    claim_id = well_supported_claim(conn)

    event = ContradictionRepository(conn).record(make_conflict("claim", claim_id))

    assert contradiction_count(conn) == 1
    sides = conn.execute(
        "SELECT side FROM contradiction_side WHERE contradiction_id = ? ORDER BY side",
        (event.entity_id,),
    ).fetchall()
    assert [str(row["side"]) for row in sides] == ["1", "2"]
    assert audit_count(conn, event.entity_id) == 1


def test_a_conflict_may_be_about_a_person_or_an_extract(conn: sqlite3.Connection) -> None:
    """SPEC §4 lets a disagreement sit on any record kind the gate can reach."""
    person_id = add_person(conn)
    evidence_id = add_extract(conn)

    about_person = ContradictionRepository(conn).record(make_conflict("person", person_id))
    about_evidence = ContradictionRepository(conn).record(
        make_conflict("evidence", evidence_id, field_name="event_place")
    )

    assert ContradictionRepository(conn).get(about_person.entity_id) is not None
    assert ContradictionRepository(conn).get(about_evidence.entity_id) is not None


def test_a_conflict_about_an_unknown_kind_is_refused_and_nothing_is_written(
    conn: sqlite3.Connection,
) -> None:
    """Fail closed on the subject vocabulary: a conflict nothing queries never blocks anything."""
    claim_id = well_supported_claim(conn)

    with pytest.raises(RepositoryError, match="not one of"):
        ContradictionRepository(conn).record(make_conflict("event", claim_id))

    assert contradiction_count(conn) == 0


def test_a_conflict_about_a_missing_record_is_refused(conn: sqlite3.Connection) -> None:
    """A mistyped subject id must not produce a conflict that guards nothing."""
    with pytest.raises(RecordNotFoundError):
        ContradictionRepository(conn).record(make_conflict("claim", new_id(IdPrefix.CLAIM)))

    assert contradiction_count(conn) == 0


def test_a_side_citing_an_absent_extract_or_conclusion_is_refused(
    conn: sqlite3.Connection,
) -> None:
    claim_id = well_supported_claim(conn)
    unattributable = make_conflict(
        "claim",
        claim_id,
        (
            ContradictionSide(side=1, assertion=PARISH_DATE, evidence_id=new_id(IdPrefix.EVIDENCE)),
            ContradictionSide(side=2, assertion=CIVIL_DATE, claim_id=claim_id),
        ),
    )

    with pytest.raises(RecordNotFoundError):
        ContradictionRepository(conn).record(unattributable)

    assert contradiction_count(conn) == 0


# ------------------------------------------------------------------ duplicates


def test_the_same_open_disagreement_cannot_be_filed_twice(conn: sqlite3.Connection) -> None:
    """Detection re-runs on every re-score and re-import; a queue of copies gets ignored."""
    claim_id = well_supported_claim(conn)
    repo = ContradictionRepository(conn)
    repo.record(make_conflict("claim", claim_id))

    with pytest.raises(DuplicateContradictionError, match="resolve it rather than filing it twice"):
        repo.record(make_conflict("claim", claim_id))

    assert contradiction_count(conn) == 1


def test_a_duplicate_is_still_a_duplicate_with_the_sides_swapped(
    conn: sqlite3.Connection,
) -> None:
    """Which side is "first" is an accident of entry order; the disagreement is one pair."""
    claim_id = well_supported_claim(conn)
    ContradictionRepository(conn).record(make_conflict("claim", claim_id))

    mirrored = make_conflict("claim", claim_id, two_sides(CIVIL_DATE, PARISH_DATE))
    with pytest.raises(DuplicateContradictionError):
        ContradictionRepository(conn).record(mirrored)


def test_a_different_disagreement_on_the_same_field_is_kept(conn: sqlite3.Connection) -> None:
    claim_id = well_supported_claim(conn)
    repo = ContradictionRepository(conn)
    repo.record(make_conflict("claim", claim_id))

    repo.record(make_conflict("claim", claim_id, two_sides(PARISH_DATE, "falleció en 1951")))

    assert contradiction_count(conn) == 2


def test_the_same_disagreement_can_be_filed_again_once_resolved(
    conn: sqlite3.Connection,
) -> None:
    """New evidence can re-open what was settled; refusing forever would hide the second finding."""
    claim_id = well_supported_claim(conn)
    repo = ContradictionRepository(conn)
    first = repo.record(make_conflict("claim", claim_id))
    repo.resolve(first.entity_id, reconciled(), reason="old and new style dates for one baptism")

    again = repo.record(make_conflict("claim", claim_id))

    assert again.entity_id != first.entity_id
    assert contradiction_count(conn) == 2


# ------------------------------------------------------------------ reading back


def test_get_returns_none_for_an_absent_id(conn: sqlite3.Connection) -> None:
    assert ContradictionRepository(conn).get(new_id(IdPrefix.CONTRADICTION)) is None


def test_open_for_lists_unresolved_conflicts_in_filing_order(
    conn: sqlite3.Connection,
) -> None:
    claim_id = well_supported_claim(conn)
    repo = ContradictionRepository(conn)
    older = repo.record(make_conflict("claim", claim_id), at=MOMENT)
    newer = repo.record(
        make_conflict("claim", claim_id, two_sides(PARISH_DATE, "falleció en 1951")),
        at=MOMENT + timedelta(days=1),
    )
    settled = repo.record(
        make_conflict("claim", claim_id, two_sides("another account", "a different one")),
        at=MOMENT + timedelta(days=2),
    )
    repo.resolve(settled.entity_id, reconciled(), reason="both readings hold")

    open_ones = ContradictionRepository(conn).open_for(claim_id)

    assert [item.id for item in open_ones] == [older.entity_id, newer.entity_id]


def test_open_for_excludes_a_retired_conflict_and_answers_nothing_for_an_unknown_subject(
    conn: sqlite3.Connection,
) -> None:
    claim_id = well_supported_claim(conn)
    filed = ContradictionRepository(conn).record(make_conflict("claim", claim_id))
    conn.execute(
        "UPDATE contradiction SET tombstoned_at = ? WHERE id = ?",
        (MOMENT.isoformat(), filed.entity_id),
    )
    conn.commit()

    assert ContradictionRepository(conn).open_for(claim_id) == ()
    assert ContradictionRepository(conn).open_for(new_id(IdPrefix.CLAIM)) == ()


# ------------------------------------------------------------------ resolution


def test_resolving_in_favour_records_the_winner_and_keeps_the_row(
    conn: sqlite3.Connection,
) -> None:
    claim_id = well_supported_claim(conn)
    repo = ContradictionRepository(conn)
    filed = repo.record(
        make_conflict(
            "claim",
            claim_id,
            (
                ContradictionSide(side=1, assertion=PARISH_DATE, evidence_id=add_extract(conn)),
                ContradictionSide(side=2, assertion=CIVIL_DATE),
            ),
        )
    )

    repo.resolve(
        filed.entity_id,
        resolved_in_favour(1),
        reason="the register entry is primary information for the baptism it records",
    )

    stored = ContradictionRepository(conn).get(filed.entity_id)
    assert stored is not None and stored.resolution is not None
    assert stored.resolution.outcome is ResolutionOutcome.RESOLVED_IN_FAVOUR
    assert stored.resolution.preferred_side == 1
    row = conn.execute(
        "SELECT resolved_at FROM contradiction WHERE id = ?", (filed.entity_id,)
    ).fetchone()
    assert row["resolved_at"] is not None


def test_resolving_requires_a_stated_basis(conn: sqlite3.Connection) -> None:
    """Blank is not a basis. This write buys 0.7 of the consistency points, so it must explain."""
    claim_id = well_supported_claim(conn)
    repo = ContradictionRepository(conn)
    filed = repo.record(make_conflict("claim", claim_id))

    with pytest.raises(RepositoryError, match="has to state its basis"):
        repo.resolve(filed.entity_id, reconciled(), reason="   ")

    assert ContradictionRepository(conn).get(filed.entity_id) is not None
    assert ContradictionRepository(conn).open_for(claim_id) != ()


def test_resolving_an_absent_conflict_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(RecordNotFoundError):
        ContradictionRepository(conn).resolve(
            new_id(IdPrefix.CONTRADICTION), reconciled(), reason="nothing to resolve"
        )


def test_preferring_a_side_that_is_not_recorded_is_refused(conn: sqlite3.Connection) -> None:
    """Reachable from a hand-edited or half-restored file, where the side rows are gone."""
    claim_id = well_supported_claim(conn)
    repo = ContradictionRepository(conn)
    filed = repo.record(make_conflict("claim", claim_id))
    conn.execute(
        "DELETE FROM contradiction_side WHERE contradiction_id = ? AND side = 2",
        (filed.entity_id,),
    )
    conn.commit()

    with pytest.raises(RepositoryError, match="has no side 2"):
        repo.resolve(filed.entity_id, resolved_in_favour(2), reason="the civil record is later")


def test_preferring_a_side_that_cites_nothing_is_refused(conn: sqlite3.Connection) -> None:
    """A winner with no extract and no conclusion favours nothing, so it cannot be recorded."""
    claim_id = well_supported_claim(conn)
    repo = ContradictionRepository(conn)
    filed = repo.record(make_conflict("claim", claim_id))

    with pytest.raises(RepositoryError, match="cites neither an"):
        repo.resolve(filed.entity_id, resolved_in_favour(1), reason="one of them must be right")


# ------------------------------------------------------------------ what it costs a conclusion


def test_a_conflict_free_claim_that_meets_every_other_condition_is_provable(
    conn: sqlite3.Connection,
) -> None:
    """The control: without this, "the conflict blocked proof" would prove nothing."""
    claim_id = well_supported_claim(conn)

    check = ClaimRepository(conn).proof_check(claim_id)

    assert check.ok is True
    assert check.failures() == ()


def test_an_open_major_conflict_blocks_proof_even_at_97(conn: sqlite3.Connection) -> None:
    claim_id = well_supported_claim(conn)
    ContradictionRepository(conn).record(make_conflict("claim", claim_id))

    check = ClaimRepository(conn).proof_check(claim_id)

    assert check.unresolved_major_conflicts == 1
    assert check.unresolved_minor_conflicts == 0
    assert check.ok is False
    assert any("unresolved major conflict" in reason for reason in check.failures())


def test_an_open_minor_conflict_is_reported_but_does_not_block_proof(
    conn: sqlite3.Connection,
) -> None:
    """SPEC §5 blocks on majors only; a minor costs points, and that is the whole of its power."""
    claim_id = well_supported_claim(conn)
    ContradictionRepository(conn).record(
        make_conflict("claim", claim_id, severity=ConflictSeverity.MINOR)
    )

    check = ClaimRepository(conn).proof_check(claim_id)

    assert check.unresolved_major_conflicts == 0
    assert check.unresolved_minor_conflicts == 1
    assert check.ok is True


def test_reconciling_stops_the_block_and_favours_nobody(conn: sqlite3.Connection) -> None:
    claim_id = well_supported_claim(conn)
    repo = ContradictionRepository(conn)
    filed = repo.record(make_conflict("claim", claim_id))

    repo.resolve(
        filed.entity_id,
        reconciled(),
        reason="the register records the baptism, the civil record the later registration",
    )

    assert ClaimRepository(conn).proof_check(claim_id).ok is True
    counts = ClaimRepository(conn).conflict_counts(claim_id)
    assert counts.unresolved_major == 0
    assert counts.resolved_in_favour is False


def test_a_conflict_about_the_person_reaches_every_claim_about_them(
    conn: sqlite3.Connection,
) -> None:
    """A disputed birth date is not confined to the conclusion somebody happened to file it on."""
    person_id = add_person(conn)
    parish = add_extract(conn)
    civil = add_extract(conn, provider="Rexistro Civil de Lugo", citation="RGC Lugo, f.121")

    claim_ids = []
    for claim_type in (ClaimType.BIRTH, ClaimType.DEATH):
        claim = Claim(
            id=new_id(IdPrefix.CLAIM),
            claim_type=claim_type,
            subject_person_id=person_id,
            status=ClaimStatus.HYPOTHESIS,
            value="12 March 1884",
        )
        ClaimRepository(conn).create(claim, (parish, civil), reason="fixture")
        claim_ids.append(claim.id)

    ContradictionRepository(conn).record(make_conflict("person", person_id))

    counts = [ClaimRepository(conn).conflict_counts(cid) for cid in claim_ids]
    assert [count.unresolved_major for count in counts] == [1, 1]


def test_resolved_in_favour_credits_the_winning_claim_only(conn: sqlite3.Connection) -> None:
    """SPEC §5's 0.7 belongs to the conclusion that won, not to every claim the dispute touched."""
    person_id = add_person(conn)
    parish_evidence = add_extract(conn)
    civil_evidence = add_extract(conn, provider="Rexistro Civil de Lugo", citation="RGC f.121")

    winner = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.BIRTH,
        subject_person_id=person_id,
        status=ClaimStatus.HYPOTHESIS,
        value="12 March 1884",
    )
    loser = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.BIRTH,
        subject_person_id=person_id,
        status=ClaimStatus.HYPOTHESIS,
        value="3 April 1890",
    )
    ClaimRepository(conn).create(winner, (parish_evidence,), reason="fixture")
    ClaimRepository(conn).create(loser, (civil_evidence,), reason="fixture")

    repo = ContradictionRepository(conn)
    filed = repo.record(
        make_conflict(
            "person",
            person_id,
            (
                ContradictionSide(side=1, assertion=PARISH_DATE, claim_id=winner.id),
                ContradictionSide(side=2, assertion=CIVIL_DATE, claim_id=loser.id),
            ),
        )
    )

    repo.resolve(
        filed.entity_id,
        resolved_in_favour(1),
        reason="the parish entry is contemporaneous primary evidence",
    )

    claim_repo = ClaimRepository(conn)
    assert claim_repo.conflict_counts(winner.id).resolved_in_favour is True
    assert claim_repo.conflict_counts(loser.id).resolved_in_favour is False


def test_conflict_counts_refuses_an_absent_claim(conn: sqlite3.Connection) -> None:
    with pytest.raises(RecordNotFoundError):
        ClaimRepository(conn).conflict_counts(new_id(IdPrefix.CLAIM))


# ------------------------------------------------------------------ what SQL itself refuses


@pytest.mark.parametrize(
    ("column", "value"),
    [("severity", "catastrophic"), ("resolution_outcome", "gave_up")],
)
def test_a_word_the_policy_does_not_define_is_refused_by_the_database(
    conn: sqlite3.Connection, column: str, value: str
) -> None:
    claim_id = well_supported_claim(conn)

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            f"INSERT INTO contradiction (id, subject_kind, subject_id, field_name, explanation,"
            f" {column}, created_at) VALUES (?, 'claim', ?, 'event_date', ?, ?, ?)",
            (new_id(IdPrefix.CONTRADICTION), claim_id, "fixture", value, MOMENT.isoformat()),
        )


def test_a_timestamp_with_no_outcome_is_refused_by_the_database(conn: sqlite3.Connection) -> None:
    """ "Closed" without a basis is the ambiguity scoring cannot resolve into one of four states."""
    conflict_id = filed_conflict_id(conn, well_supported_claim(conn))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "UPDATE contradiction SET resolved_at = ? WHERE id = ?",
            (MOMENT.isoformat(), conflict_id),
        )


@pytest.mark.parametrize(
    ("outcome", "preferred_side"),
    [("resolved_in_favour", None), ("reconciled", 1)],
)
def test_an_outcome_that_contradicts_its_own_winner_is_refused_by_the_database(
    conn: sqlite3.Connection, outcome: str, preferred_side: int | None
) -> None:
    conflict_id = filed_conflict_id(conn, well_supported_claim(conn))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "UPDATE contradiction SET resolution_outcome = ?, preferred_side = ?,"
            " resolved_at = ? WHERE id = ?",
            (outcome, preferred_side, MOMENT.isoformat(), conflict_id),
        )


def test_a_third_side_is_refused_by_the_database(conn: sqlite3.Connection) -> None:
    conflict_id = filed_conflict_id(conn, well_supported_claim(conn))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO contradiction_side (contradiction_id, side, assertion) VALUES (?, 3, ?)",
            (conflict_id, "a third account of the same baptism"),
        )


def test_a_side_row_cannot_outlive_its_conflict(conn: sqlite3.Connection) -> None:
    """`ON DELETE RESTRICT`: a conflict with alternatives still standing cannot be deleted."""
    conflict_id = filed_conflict_id(conn, well_supported_claim(conn))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM contradiction WHERE id = ?", (conflict_id,))


# ------------------------------------------------------------------ the upgrade path


def test_a_conflict_written_before_severity_existed_upgrades_to_major(tmp_path: Path) -> None:
    """`DEFAULT 'major'` fails closed: an ungraded disagreement blocks proof after upgrading."""
    database = tmp_path / "old.db"
    init_database(database, migrations=[m for m in default_migrations() if m.version < 5])

    conn = connect(database)
    try:
        claim_id = well_supported_claim(conn)
        conn.execute(
            "INSERT INTO contradiction (id, subject_kind, subject_id, field_name, explanation,"
            " created_at) VALUES (?, 'claim', ?, 'event_date', ?, ?)",
            (
                new_id(IdPrefix.CONTRADICTION),
                claim_id,
                "two dates that cannot both hold",
                MOMENT.isoformat(),
            ),
        )
        conn.commit()

        report = migrate(conn, default_migrations())

        # Derived rather than spelled out: this test is about what migration 5 writes onto rows
        # that predate it, not about which later migrations exist.
        pending_from_severity = [m.version for m in default_migrations() if m.version >= 5]
        assert [item.version for item in report.applied] == pending_from_severity
        check = ClaimRepository(conn).proof_check(claim_id)
        assert check.unresolved_major_conflicts == 1
        assert check.ok is False
    finally:
        conn.close()

"""SPEC §4 integrity rules and the SPEC §5 proof gate, enforced by the repository layer (Task 0.7).

These are the writes that must be impossible rather than merely discouraged, because each one
produces a database that looks healthy:

* evidence hanging off a source that is absent or retired;
* a claim with nothing behind it;
* `PROVEN` on evidence that does not reach proof -- including two copies of the same register page
  posing as corroboration, which is the failure this whole design exists to catch;
* history rewritten without an audit entry, or a mutation committed without one.

Each test asserts the refusal *and* the state of the database afterwards: a rejection that quietly
half-applied its write would be worse than one that did nothing at all.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.chain_view import load_chain
from genealogy_pro.domain.entities import Claim, Evidence, Person, Source, utcnow
from genealogy_pro.domain.enums import (
    ActorKind,
    ClaimStatus,
    ClaimType,
    ConfidenceBand,
    EvidenceType,
    ProviderKind,
    SourceTier,
    TriState,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.domain.scoring import ComponentScores
from genealogy_pro.storage import provenance_log
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    BlockedTombstoneError,
    CitationAssertion,
    ClaimRepository,
    CyclicDerivationError,
    EvidenceRepository,
    OrphanEvidenceError,
    PersonRepository,
    ProofGateNotMetError,
    RecordNotFoundError,
    RepositoryError,
    SourceRepository,
    UnsupportedClaimError,
)

MOMENT = datetime(2026, 10, 24, 9, 30, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "invariants.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


# ------------------------------------------------------------------ seeding helpers
# Every NOT NULL column is named explicitly, so a constraint test cannot pass because the INSERT
# failed on something other than the rule under examination.


def raw_insert(conn: sqlite3.Connection, table: str, **columns: object) -> None:
    names = ", ".join(columns)
    marks = ", ".join("?" for _ in columns)
    conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(columns.values()))
    conn.commit()


def add_provider(conn: sqlite3.Connection, name: str = "MyHeritage") -> str:
    provider_id = new_id(IdPrefix.PROVIDER)
    raw_insert(
        conn,
        "provider",
        id=provider_id,
        name=name,
        kind=ProviderKind.TREES.value,
        created_at=MOMENT.isoformat(),
    )
    return provider_id


def add_source(
    conn: sqlite3.Connection,
    provider_id: str,
    title: str = "Bautismos, libro 12",
    tier: SourceTier = SourceTier.PRIMARY,
) -> str:
    source_id = new_id(IdPrefix.SOURCE)
    raw_insert(
        conn,
        "source",
        id=source_id,
        provider_id=provider_id,
        title=title,
        citation="Parroquial de San Bartolomeu, libro 12, f.47v",
        retrieved_at=MOMENT.isoformat(),
        tier=int(tier),
        created_at=MOMENT.isoformat(),
    )
    return source_id


def add_evidence(conn: sqlite3.Connection, source_id: str) -> str:
    evidence_id = new_id(IdPrefix.EVIDENCE)
    raw_insert(
        conn,
        "evidence",
        id=evidence_id,
        source_id=source_id,
        evidence_type=EvidenceType.BIRTH_DATE.value,
        extracted_text="Xoan, fillo de Xoan e de Maria",
        created_at=MOMENT.isoformat(),
    )
    return evidence_id


def add_person(conn: sqlite3.Connection) -> str:
    person_id = new_id(IdPrefix.PERSON)
    raw_insert(
        conn,
        "person",
        id=person_id,
        normalized_name="Xoan Munoz Carballa",
        created_at=MOMENT.isoformat(),
    )
    return person_id


def add_support_row(conn: sqlite3.Connection, claim_id: str, evidence_id: str) -> None:
    raw_insert(
        conn,
        "claim_support",
        claim_id=claim_id,
        evidence_id=evidence_id,
        quality=None,
        analysis_note="",
        created_at=MOMENT.isoformat(),
    )


def add_claim(conn: sqlite3.Connection, person_id: str, **extra: object) -> str:
    claim_id = new_id(IdPrefix.CLAIM)
    raw_insert(
        conn,
        "claim",
        id=claim_id,
        claim_type=ClaimType.BIRTH.value,
        subject_person_id=person_id,
        status=ClaimStatus.HYPOTHESIS.value,
        created_at=MOMENT.isoformat(),
        **extra,
    )
    return claim_id


def add_contradiction(
    conn: sqlite3.Connection,
    subject_id: str,
    *,
    severity: str = "major",
    resolved: bool = False,
) -> None:
    """File a disagreement with a raw INSERT, the way a restored archive would.

    `resolved_at` and `resolution_outcome` are set together because migration 0005 refuses one
    without the other; a timestamp that does not say on what basis a conflict closed is exactly
    the ambiguity scoring cannot resolve into SPEC §5's four states.
    """
    raw_insert(
        conn,
        "contradiction",
        id=new_id(IdPrefix.CONTRADICTION),
        subject_kind="claim",
        subject_id=subject_id,
        field_name="event_date",
        explanation="Civil record says 1884, parish says 12 Mar 1883",
        severity=severity,
        created_at=MOMENT.isoformat(),
        resolved_at=MOMENT.isoformat() if resolved else None,
        resolution_outcome="reconciled" if resolved else None,
    )


def one_supported_claim(db: sqlite3.Connection) -> tuple[str, str]:
    """One extract from one source: valid rows, but nowhere near proof."""
    person_id = add_person(db)
    evidence_id = add_evidence(db, add_source(db, add_provider(db)))
    claim_id = add_claim(db, person_id)
    add_support_row(db, claim_id, evidence_id)
    return claim_id, person_id


def two_independent_sources_of_one_page(db: sqlite3.Connection) -> tuple[str, str]:
    """The trap: the same parish page on MyHeritage and FamilySearch, attributed to one original."""
    provider = add_provider(db, "Arquivo Diocesano")
    original = add_source(db, provider, title="Bautismos, libro 12 (orixinal)")

    person_id = add_person(db)
    claim_id = ""
    for site in ("MyHeritage", "FamilySearch"):
        copy = add_source(db, add_provider(db, site), title=f"Bautismos, libro 12 (imagen {site})")
        raw_insert(
            db,
            "source_derivation",
            derivative_source_id=copy,
            original_source_id=original,
            created_at=MOMENT.isoformat(),
        )
        evidence_id = add_evidence(db, copy)
        if not claim_id:
            claim_id = add_claim(db, person_id)
        add_support_row(db, claim_id, evidence_id)
    return claim_id, person_id


def log_rows(db: sqlite3.Connection, entity_id: str | None = None) -> list[sqlite3.Row]:
    if entity_id is None:
        return list(db.execute("SELECT * FROM provenance_log ORDER BY seq"))
    return list(
        db.execute("SELECT * FROM provenance_log WHERE entity_id = ? ORDER BY seq", (entity_id,))
    )


# ------------------------------------------------------------------ evidence without a source


def test_evidence_naming_an_absent_source_is_refused(db: sqlite3.Connection) -> None:
    """SPEC §4 rejects orphan evidence at this layer; the UI is not the only door."""
    repo = EvidenceRepository(db)
    orphan = Evidence(
        id=new_id(IdPrefix.EVIDENCE),
        source_id=new_id(IdPrefix.SOURCE),
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text="Xoan, fillo de Xoan",
        created_at=MOMENT,
    )

    with pytest.raises(OrphanEvidenceError, match="absent or retired"):
        repo.create(orphan)

    assert db.execute("SELECT COUNT(*) AS n FROM evidence").fetchone()["n"] == 0


def test_evidence_naming_a_retired_source_is_refused(db: sqlite3.Connection) -> None:
    """A source taken out of use cannot quietly keep collecting new extracts."""
    source_id = add_source(db, add_provider(db))
    db.execute("UPDATE source SET tombstoned_at = ?", (MOMENT.isoformat(),))
    db.commit()

    repo = EvidenceRepository(db)
    extract = Evidence(
        id=new_id(IdPrefix.EVIDENCE),
        source_id=source_id,
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text="Xoan, fillo de Xoan",
        created_at=MOMENT,
    )
    with pytest.raises(OrphanEvidenceError):
        repo.create(extract)


def test_evidence_on_a_live_source_is_written_with_its_segments(db: sqlite3.Connection) -> None:
    source_id = add_source(db, add_provider(db))
    extract = Evidence(
        id=new_id(IdPrefix.EVIDENCE),
        source_id=source_id,
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text="Xoan, fillo de Xoan e de Maria",
        created_at=MOMENT,
        confidence=88,
        transcript_segment_ids=("TRS-0001", "TRS-0002"),
    )

    EvidenceRepository(db).create(extract)

    assert EvidenceRepository(db).get(extract.id) == extract


# ------------------------------------------------------------------ claims without evidence


def test_a_claim_cannot_be_created_without_any_evidence(db: sqlite3.Connection) -> None:
    person_id = add_person(db)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.BIRTH, subject_person_id=person_id
    )

    with pytest.raises(UnsupportedClaimError, match="at least one extract"):
        ClaimRepository(db).create(claim, [])

    assert db.execute("SELECT COUNT(*) AS n FROM claim").fetchone()["n"] == 0


def test_a_claim_cannot_cite_evidence_that_does_not_exist(db: sqlite3.Connection) -> None:
    person_id = add_person(db)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.BIRTH, subject_person_id=person_id
    )

    with pytest.raises(UnsupportedClaimError, match="does not exist or was retired"):
        ClaimRepository(db).create(claim, [new_id(IdPrefix.EVIDENCE)])

    assert db.execute("SELECT COUNT(*) AS n FROM claim").fetchone()["n"] == 0


def test_a_claim_cannot_cite_retired_evidence(db: sqlite3.Connection) -> None:
    evidence_id = add_evidence(db, add_source(db, add_provider(db)))
    db.execute("UPDATE evidence SET tombstoned_at = ?", (MOMENT.isoformat(),))
    db.commit()

    person_id = add_person(db)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.BIRTH, subject_person_id=person_id
    )
    with pytest.raises(UnsupportedClaimError):
        ClaimRepository(db).create(claim, [evidence_id])


def test_a_claim_is_written_with_one_support_row_per_extract(db: sqlite3.Connection) -> None:
    person_id = add_person(db)
    provider = add_provider(db)
    extracts = [add_evidence(db, add_source(db, provider)) for _ in range(2)]
    claim = Claim(
        id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.BIRTH, subject_person_id=person_id
    )

    ClaimRepository(db).create(claim, [*extracts, extracts[0]])  # repeat is collapsed, not doubled

    stored = db.execute(
        "SELECT COUNT(*) AS n FROM claim_support WHERE claim_id = ?", (claim.id,)
    ).fetchone()
    assert stored["n"] == 2


def test_the_last_support_cannot_be_removed_while_the_claim_is_live(db: sqlite3.Connection) -> None:
    """Otherwise "claims must have evidence" would hold only until the first un-link."""
    claim_id, _ = one_supported_claim(db)
    sole_support = db.execute(
        "SELECT evidence_id FROM claim_support WHERE claim_id = ?", (claim_id,)
    ).fetchone()["evidence_id"]

    with pytest.raises(UnsupportedClaimError, match="retire the claim first"):
        ClaimRepository(db).remove_support(claim_id, str(sole_support), reason="changed my mind")

    assert db.execute("SELECT COUNT(*) AS n FROM claim").fetchone()["n"] == 1


def test_a_support_can_be_removed_while_another_remains(db: sqlite3.Connection) -> None:
    person_id = add_person(db)
    provider = add_provider(db)
    first, second = (add_evidence(db, add_source(db, provider)) for _ in range(2))
    claim = Claim(
        id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.BIRTH, subject_person_id=person_id
    )
    repo = ClaimRepository(db)
    repo.create(claim, [first, second])

    repo.remove_support(claim.id, first, reason="wrong page, this extract is another family")

    live = db.execute(
        "SELECT evidence_id FROM claim_support WHERE claim_id = ? AND removed_at IS NULL",
        (claim.id,),
    ).fetchall()
    assert [row["evidence_id"] for row in live] == [second]
    # The link is kept as history rather than erased.
    total = db.execute("SELECT COUNT(*) AS n FROM claim_support WHERE claim_id = ?", (claim.id,))
    assert total.fetchone()["n"] == 2


# ------------------------------------------------------------------ the PROVEN gate


def test_an_unscored_claim_cannot_be_proven(db: sqlite3.Connection) -> None:
    claim_id, _ = one_supported_claim(db)

    with pytest.raises(ProofGateNotMetError, match="unscored") as excinfo:
        ClaimRepository(db).change_status(claim_id, ClaimStatus.PROVEN, reason="feels right")

    assert "needs proven" in str(excinfo.value)


def test_a_highly_likely_score_is_not_proven(db: sqlite3.Connection) -> None:
    """SPEC §5 raised the bar from 85 to 95; a claim at 90 must not slip through."""
    claim_id, _ = one_supported_claim(db)
    repo = ClaimRepository(db)
    repo.set_score(claim_id, ComponentScores.without_explanation(total=97 - 7, policy_version=1))

    with pytest.raises(ProofGateNotMetError, match="band is highly_likely"):
        repo.change_status(claim_id, ClaimStatus.PROVEN, reason="nearly there")


def test_one_source_cannot_prove_anything(db: sqlite3.Connection) -> None:
    claim_id, _ = one_supported_claim(db)
    repo = ClaimRepository(db)
    repo.set_score(claim_id, ComponentScores.without_explanation(total=97, policy_version=1))

    with pytest.raises(ProofGateNotMetError) as excinfo:
        repo.change_status(claim_id, ClaimStatus.PROVEN, reason="one good document")

    assert "1 supporting source(s)" in excinfo.value.failures[0]


def test_two_copies_of_one_register_page_do_not_prove_anything(db: sqlite3.Connection) -> None:
    """The central failure mode: two providers, one original record, zero corroboration."""
    claim_id, _ = two_independent_sources_of_one_page(db)
    repo = ClaimRepository(db)
    check_before_scoring = repo.proof_check(claim_id)

    assert check_before_scoring.source_count == 2  # what a naive count would have accepted
    assert check_before_scoring.independent_source_count == 1

    repo.set_score(claim_id, ComponentScores.without_explanation(total=99, policy_version=1))
    with pytest.raises(ProofGateNotMetError, match="independent original"):
        repo.change_status(claim_id, ClaimStatus.PROVEN, reason="two websites agree")


def test_two_genuinely_different_records_can_be_proven(db: sqlite3.Connection) -> None:
    person_id = add_person(db)
    parish = add_evidence(db, add_source(db, add_provider(db, "Arquivo Diocesano")))
    civil = add_evidence(
        db, add_source(db, add_provider(db, "Rexistro Civil"), title="Nacemento 1884")
    )
    claim = Claim(
        id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.BIRTH, subject_person_id=person_id
    )
    repo = ClaimRepository(db)
    repo.create(claim, [parish, civil])
    repo.set_score(claim.id, ComponentScores.without_explanation(total=97, policy_version=1))

    event = repo.change_status(
        claim.id, ClaimStatus.PROVEN, reason="parish and civil records agree"
    )

    stored = ClaimRepository(db).get(claim.id)
    assert stored is not None
    assert stored.status is ClaimStatus.PROVEN
    assert [row["action"] for row in log_rows(db, claim.id)][-1] == "status_changed"
    assert event.action.value == "status_changed"


def test_an_unresolved_major_conflict_blocks_proof_even_at_99(db: sqlite3.Connection) -> None:
    """GPS requires conflicts resolved before a conclusion; SPEC §5 makes it a hard gate."""
    claim_id, _ = one_supported_claim(db)
    add_contradiction(db, claim_id)
    repo = ClaimRepository(db)
    repo.set_score(claim_id, ComponentScores.without_explanation(total=99, policy_version=1))

    with pytest.raises(ProofGateNotMetError, match="unresolved major conflict"):
        repo.change_status(claim_id, ClaimStatus.PROVEN, reason="mostly agree")


def test_a_resolved_conflict_no_longer_blocks_proof(db: sqlite3.Connection) -> None:
    claim_id, _ = one_supported_claim(db)
    add_contradiction(db, claim_id, resolved=True)

    check = ClaimRepository(db).proof_check(claim_id)

    assert check.unresolved_major_conflicts == 0
    assert check.unresolved_minor_conflicts == 0


def test_a_broken_provenance_chain_blocks_proof(db: sqlite3.Connection) -> None:
    """Evidence whose provider has been retired cannot carry a conclusion (SPEC §4 chain)."""
    claim_id, _ = one_supported_claim(db)
    db.execute("UPDATE provider SET tombstoned_at = ?", (MOMENT.isoformat(),))
    db.commit()

    check = ClaimRepository(db).proof_check(claim_id)

    assert check.provenance_complete is False
    assert any("provenance chain incomplete" in reason for reason in check.failures())


def test_the_gate_reports_every_failing_condition_at_once(db: sqlite3.Connection) -> None:
    """SPEC §5: the UI must state which condition failed -- all of them, not the first."""
    claim_id, _ = one_supported_claim(db)
    add_contradiction(db, claim_id)

    failures = ClaimRepository(db).proof_check(claim_id).failures()

    assert len(failures) == 4  # band, sources, independent originals, conflicts
    assert any("band" in reason for reason in failures)
    assert any("independent original" in reason for reason in failures)


def _two_source_claim(db: sqlite3.Connection, tiers: tuple[SourceTier, SourceTier]) -> str:
    """A claim with two independent sources of the given tiers and a proven-band score.

    Every gate condition passes except whatever the tiers imply -- which is what isolates the tree
    rule as the only variable under test.
    """
    person_id = add_person(db)
    evidence_ids = [add_evidence(db, add_source(db, add_provider(db), tier=tier)) for tier in tiers]
    claim_id = add_claim(db, person_id)
    for evidence_id in evidence_ids:
        add_support_row(db, claim_id, evidence_id)
    ClaimRepository(db).set_score(
        claim_id, ComponentScores.without_explanation(total=95, policy_version=1)
    )
    return claim_id


def test_an_all_tree_claim_fails_the_authority_condition_even_at_95(db: sqlite3.Connection) -> None:
    """SPEC §5's tree rule at write time: T4/T5 alone can never satisfy PROVEN, whatever they
    score."""
    claim_id = _two_source_claim(db, (SourceTier.USER_GENERATED_TREE, SourceTier.ORAL_HISTORY))

    check = ClaimRepository(db).proof_check(claim_id)

    assert check.authority_backed_source_count == 0
    # Every other condition passes; the authority rule is the only failure.
    assert [reason for reason in check.failures() if "authority" not in reason] == []
    with pytest.raises(ProofGateNotMetError, match="authority-backed"):
        ClaimRepository(db).change_status(claim_id, ClaimStatus.PROVEN, reason="the trees agree")


def test_one_authority_issued_source_clears_the_condition(db: sqlite3.Connection) -> None:
    """The rule forbids trees *by themselves*: one certificate corroborating two trees is
    proof-grade."""
    claim_id = _two_source_claim(db, (SourceTier.USER_GENERATED_TREE, SourceTier.PRIMARY))

    check = ClaimRepository(db).proof_check(claim_id)

    assert check.authority_backed_source_count == 1
    assert all("authority" not in reason for reason in check.failures())
    assert check.ok is True


def test_a_rejected_proof_leaves_the_claim_exactly_as_it_was(db: sqlite3.Connection) -> None:
    """A refusal must not half-apply: status unchanged, and no audit entry invented."""
    claim_id, _ = one_supported_claim(db)
    before = log_rows(db, claim_id)

    with pytest.raises(ProofGateNotMetError):
        ClaimRepository(db).change_status(claim_id, ClaimStatus.PROVEN, reason="try anyway")

    stored = db.execute("SELECT status FROM claim WHERE id = ?", (claim_id,)).fetchone()
    assert stored["status"] == ClaimStatus.HYPOTHESIS.value
    assert log_rows(db, claim_id) == before


def test_rejected_status_needs_no_gate_and_is_recorded(db: sqlite3.Connection) -> None:
    """Retiring a conclusion must stay easy; only proof is hard to reach."""
    claim_id, _ = one_supported_claim(db)

    ClaimRepository(db).change_status(claim_id, ClaimStatus.REJECTED, reason="wrong person")

    stored = db.execute("SELECT status FROM claim WHERE id = ?", (claim_id,)).fetchone()
    assert stored["status"] == ClaimStatus.REJECTED.value


# ------------------------------------------------------------------ scoring


def test_the_band_is_derived_from_the_score_never_supplied(db: sqlite3.Connection) -> None:
    """Stored band disagreeing with stored score is the v3 defect this design removes."""
    claim_id, _ = one_supported_claim(db)

    proven = ComponentScores.without_explanation(total=97, policy_version=1)
    ClaimRepository(db).set_score(claim_id, proven)

    stored = db.execute("SELECT score, band, policy_version FROM claim WHERE id = ?", (claim_id,))
    row = stored.fetchone()
    assert (row["score"], row["band"], row["policy_version"]) == (97, "proven", 1)


def test_a_score_outside_the_policy_range_is_refused(db: sqlite3.Connection) -> None:
    """An impossible number is refused on the way in and leaves the claim unscored.

    The refusal happens while building the score, not inside the repository -- which is the point:
    the range lives in one table (SPEC §5's bands) and nothing has to remember to consult it.
    """
    claim_id, _ = one_supported_claim(db)

    with pytest.raises(ValueError, match="0-100"):
        ClaimRepository(db).set_score(
            claim_id, ComponentScores.without_explanation(total=140, policy_version=1)
        )

    row = db.execute("SELECT score, band FROM claim WHERE id = ?", (claim_id,)).fetchone()
    assert (row["score"], row["band"]) == (None, None)


def test_scoring_an_absent_claim_is_refused(db: sqlite3.Connection) -> None:
    absent = new_id(IdPrefix.CLAIM)
    score = ComponentScores.without_explanation(total=97, policy_version=1)

    with pytest.raises(RecordNotFoundError):
        ClaimRepository(db).set_score(absent, score)


# ------------------------------------------------------------------ tombstones, never deletes


def test_retiring_a_person_with_live_claims_is_refused(db: sqlite3.Connection) -> None:
    claim_id, person_id = one_supported_claim(db)

    with pytest.raises(BlockedTombstoneError, match="live claim"):
        PersonRepository(db).tombstone(person_id, reason="duplicate")

    assert (
        db.execute("SELECT tombstoned_at FROM person WHERE id = ?", (person_id,)).fetchone()[0]
        is None
    )
    assert claim_id  # the blocking conclusion is still there


def test_retiring_a_source_with_live_evidence_is_refused(db: sqlite3.Connection) -> None:
    """That would put orphan evidence behind the door the schema guards."""
    source_id = add_source(db, add_provider(db))
    add_evidence(db, source_id)

    with pytest.raises(BlockedTombstoneError, match="live evidence"):
        SourceRepository(db).tombstone(source_id, reason="wrong archive")


def test_retiring_evidence_that_still_supports_a_claim_is_refused(db: sqlite3.Connection) -> None:
    claim_id, _ = one_supported_claim(db)
    evidence_id = db.execute(
        "SELECT evidence_id FROM claim_support WHERE claim_id = ?", (claim_id,)
    ).fetchone()["evidence_id"]

    with pytest.raises(BlockedTombstoneError, match="supports"):
        EvidenceRepository(db).tombstone(str(evidence_id), reason="suspected forgery")


def test_retirement_keeps_the_row_and_records_why(db: sqlite3.Connection) -> None:
    person_id = add_person(db)

    PersonRepository(db).tombstone(person_id, reason="merged into PER-older record")

    row = db.execute("SELECT tombstoned_at FROM person WHERE id = ?", (person_id,)).fetchone()
    assert row["tombstoned_at"] is not None
    assert PersonRepository(db).get(person_id) is None  # out of use, still on disk


def test_un_linking_evidence_from_an_unknown_claim_is_a_fault(db: sqlite3.Connection) -> None:
    """Otherwise the write would affect no row yet still leave an audit entry claiming it did."""
    evidence_id = add_evidence(db, add_source(db, add_provider(db)))

    with pytest.raises(RecordNotFoundError, match="nothing here to un-link"):
        ClaimRepository(db).remove_support(new_id(IdPrefix.CLAIM), evidence_id, reason="mistake")

    assert log_rows(db) == []


def test_a_tombstoned_claim_can_lose_its_last_support(db: sqlite3.Connection) -> None:
    """The order that keeps the rules satisfiable: retire the conclusion, then its evidence."""
    claim_id, _ = one_supported_claim(db)
    repo = ClaimRepository(db)
    repo.tombstone(claim_id, reason="this is a different Xoan")

    support = db.execute(
        "SELECT evidence_id FROM claim_support WHERE claim_id = ?", (claim_id,)
    ).fetchone()["evidence_id"]
    repo.remove_support(claim_id, str(support), reason="belongs to the other family")

    live = db.execute(
        "SELECT COUNT(*) AS n FROM claim_support WHERE claim_id = ? AND removed_at IS NULL",
        (claim_id,),
    ).fetchone()
    assert live["n"] == 0


def test_retiring_an_unused_source_keeps_the_row_and_says_who(db: sqlite3.Connection) -> None:
    source_id = add_source(db, add_provider(db))

    SourceRepository(db, actor=ActorKind.SYSTEM).tombstone(source_id, reason="wrong archive")

    row = db.execute("SELECT tombstoned_at FROM source WHERE id = ?", (source_id,)).fetchone()
    assert row["tombstoned_at"] is not None
    assert SourceRepository(db).get(source_id) is None
    entry = log_rows(db, source_id)[-1]
    assert (entry["action"], entry["actor_kind"]) == ("tombstoned", "system")


def test_retiring_evidence_that_supports_nothing_keeps_the_row(db: sqlite3.Connection) -> None:
    evidence_id = add_evidence(db, add_source(db, add_provider(db)))

    EvidenceRepository(db).tombstone(evidence_id, reason="unreadable scan, replaced by a new one")

    row = db.execute("SELECT tombstoned_at FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
    assert row["tombstoned_at"] is not None
    assert EvidenceRepository(db).get(evidence_id) is None


def test_retiring_a_claim_keeps_the_row_and_its_support_history(db: sqlite3.Connection) -> None:
    claim_id, _ = one_supported_claim(db)

    ClaimRepository(db).tombstone(claim_id, reason="this Xoan is a different man")

    row = db.execute("SELECT tombstoned_at FROM claim WHERE id = ?", (claim_id,)).fetchone()
    assert row["tombstoned_at"] is not None
    assert ClaimRepository(db).get(claim_id) is None
    assert log_rows(db, claim_id)[-1]["action"] == "tombstoned"


@pytest.mark.parametrize("kind", ["person", "source", "evidence", "claim"])
def test_retiring_something_absent_is_refused_without_an_audit_entry(
    db: sqlite3.Connection, kind: str
) -> None:
    prefix = {
        "person": IdPrefix.PERSON,
        "source": IdPrefix.SOURCE,
        "evidence": IdPrefix.EVIDENCE,
        "claim": IdPrefix.CLAIM,
    }[kind]
    repo = {
        "person": PersonRepository(db),
        "source": SourceRepository(db),
        "evidence": EvidenceRepository(db),
        "claim": ClaimRepository(db),
    }[kind]

    with pytest.raises(RecordNotFoundError, match="to retire"):
        repo.tombstone(new_id(prefix), reason="nothing here")

    assert log_rows(db) == []


@pytest.mark.parametrize("kind", ["source", "evidence", "claim"])
def test_reading_an_absent_record_returns_none_for_every_kind(
    db: sqlite3.Connection, kind: str
) -> None:
    prefix = {
        "source": IdPrefix.SOURCE,
        "evidence": IdPrefix.EVIDENCE,
        "claim": IdPrefix.CLAIM,
    }[kind]
    repo = {
        "source": SourceRepository(db),
        "evidence": EvidenceRepository(db),
        "claim": ClaimRepository(db),
    }[kind]

    assert repo.get(new_id(prefix)) is None


# ------------------------------------------------------------------ audit trail coupling


def test_every_repository_write_appends_exactly_one_chain_entry(db: sqlite3.Connection) -> None:
    person_repo, source_repo = PersonRepository(db), SourceRepository(db)
    evidence_repo, claim_repo = EvidenceRepository(db), ClaimRepository(db)

    person = Person(id=new_id(IdPrefix.PERSON), normalized_name="Maria Xosefa Diaz Outeiral")
    provider_id = add_provider(db)
    source = Source(
        id=new_id(IdPrefix.SOURCE),
        provider_id=provider_id,
        title="Matrimonios 1870-1890",
        citation="San Bartolomeu, libro 14, f.22r",
        retrieved_at=MOMENT,
        tier=SourceTier.PRIMARY,
    )
    person_repo.create(person)
    source_repo.create(source)
    extract = Evidence(
        id=new_id(IdPrefix.EVIDENCE),
        source_id=source.id,
        evidence_type=EvidenceType.MARRIAGE_RELATIONSHIP,
        extracted_text="Xoan e Maria, testemuño de ...",
        created_at=MOMENT,
    )
    evidence_repo.create(extract)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.MARRIAGE, subject_person_id=person.id
    )
    claim_repo.create(claim, [extract.id])

    entries = log_rows(db)
    assert len(entries) == 4
    assert [row["action"] for row in entries] == ["created", "created", "created", "created"]
    assert provenance_log.verify_chain(db).ok is True


def test_the_audit_entry_carries_the_state_before_and_after(db: sqlite3.Connection) -> None:
    person_id = add_person(db)

    PersonRepository(db, actor=ActorKind.SYSTEM).tombstone(person_id, reason="duplicate record")

    entry = log_rows(db, person_id)[-1]
    assert entry["actor_kind"] == "system"
    assert entry["before_json"] and "Xoan Munoz Carballa" in str(entry["before_json"])
    assert entry["after_json"] is None  # retirement leaves no new state


def test_an_ai_suggestion_is_never_recorded_as_a_human_action(db: sqlite3.Connection) -> None:
    """SPEC §12 forbids machine output looking human-approved; the log has to show who acted."""
    person = Person(id=new_id(IdPrefix.PERSON), normalized_name="Xoan Diaz")

    PersonRepository(db, actor=ActorKind.AI_SUGGESTION).create(person)

    entry = log_rows(db, person.id)[-1]
    assert (entry["actor_kind"], entry["action"]) == ("ai_suggestion", "created")


def test_a_write_and_its_audit_entry_share_one_timestamp(db: sqlite3.Connection) -> None:
    """Otherwise an import cannot be replayed to produce the same database."""
    person = Person(id=new_id(IdPrefix.PERSON), normalized_name="Xoan Diaz")

    PersonRepository(db).create(person, at=MOMENT)

    row = db.execute("SELECT created_at FROM person WHERE id = ?", (person.id,)).fetchone()
    entry = log_rows(db, person.id)[-1]
    assert row["created_at"] == MOMENT.isoformat() == entry["at"]


def test_a_write_that_fails_halfway_leaves_no_rows_and_no_entry(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fault between the row and its audit entry must undo both, not leave a silent record."""

    def io_fault(*_args: object, **_kwargs: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(provenance_log, "append", io_fault)

    with pytest.raises(sqlite3.OperationalError):
        PersonRepository(db).create(Person(id=new_id(IdPrefix.PERSON), normalized_name="Xoan Diaz"))

    assert db.execute("SELECT COUNT(*) AS n FROM person").fetchone()["n"] == 0
    assert log_rows(db) == []
    assert db.in_transaction is False


def test_a_rolled_back_repository_write_leaves_no_trace(db: sqlite3.Connection) -> None:
    """Callers wrap several writes; if the batch is abandoned, none of it may survive."""
    person = Person(id=new_id(IdPrefix.PERSON), normalized_name="Xoan Diaz")

    db.execute("BEGIN IMMEDIATE")
    PersonRepository(db).create(person)
    db.execute("ROLLBACK")

    assert db.execute("SELECT COUNT(*) AS n FROM person").fetchone()["n"] == 0
    assert log_rows(db) == []


# ------------------------------------------------------------------ lineage and its cycles


def test_a_source_cannot_be_attributed_to_itself(db: sqlite3.Connection) -> None:
    source_id = add_source(db, add_provider(db))

    with pytest.raises(CyclicDerivationError, match="own original"):
        SourceRepository(db).link_original(source_id, source_id)


def test_lineage_that_would_close_a_loop_is_refused(db: sqlite3.Connection) -> None:
    """A cycle would leave "root original" undefined and the independence walk non-terminating."""
    provider = add_provider(db)
    first = add_source(db, provider)
    second = add_source(db, provider)
    repo = SourceRepository(db)
    repo.link_original(second, first)

    with pytest.raises(CyclicDerivationError, match="close a loop"):
        repo.link_original(first, second)


def test_a_longer_lineage_collapses_to_one_root(db: sqlite3.Connection) -> None:
    """Index of a transcription of the register page is still one witness."""
    provider = add_provider(db)
    original = add_source(db, provider)
    transcription = add_source(db, provider)
    index = add_source(db, provider)
    repo = SourceRepository(db)

    repo.link_original(transcription, original)
    repo.link_original(index, transcription)

    assert repo.root_original(index) == original
    assert repo.root_original(original) == original


def test_an_unattributed_source_is_its_own_root(db: sqlite3.Connection) -> None:
    """Unknown provenance is not a hidden duplicate, so it counts as one witness."""
    source_id = add_source(db, add_provider(db))

    assert SourceRepository(db).root_original(source_id) == source_id


def test_attributing_an_unknown_source_is_refused(db: sqlite3.Connection) -> None:
    known = add_source(db, add_provider(db))
    repo = SourceRepository(db)

    with pytest.raises(RecordNotFoundError):
        repo.link_original(new_id(IdPrefix.SOURCE), known)
    with pytest.raises(RecordNotFoundError):
        repo.link_original(known, new_id(IdPrefix.SOURCE))


# ------------------------------------------------------------------ vocabulary and round-tripping


def test_a_stored_word_outside_the_vocabulary_is_refused_rather_than_guessed(
    db: sqlite3.Connection,
) -> None:
    """Old builds and hand-edited files must not be read as a status we do not have."""
    claim_id, _ = one_supported_claim(db)
    db.execute("UPDATE claim SET status = 'ALMOST_PROVEN' WHERE id = ?", (claim_id,))
    db.commit()

    with pytest.raises(RepositoryError, match="not in the ClaimStatus vocabulary"):
        ClaimRepository(db).get(claim_id)


def test_a_person_round_trips_every_field(db: sqlite3.Connection) -> None:
    person = Person(
        id=new_id(IdPrefix.PERSON),
        normalized_name="Xoan Muñoz Carballa",
        given_name="Xoan",
        surname="Muñoz Carballa",
        sex="M",
        birth_year=1884,
        death_year=None,
        living=TriState.NO,
    )

    PersonRepository(db).create(person)

    assert PersonRepository(db).get(person.id) == person


def test_a_source_round_trips_its_tier_and_citation(db: sqlite3.Connection) -> None:
    provider_id = add_provider(db)
    source = Source(
        id=new_id(IdPrefix.SOURCE),
        provider_id=provider_id,
        title="Bautismos 1880-1900",
        citation="ADS, parroquial de Cambados, libro 12, f.47v",
        retrieved_at=MOMENT,
        tier=SourceTier.SECONDARY,
        language="gl",
    )

    SourceRepository(db).create(source)

    assert SourceRepository(db).get(source.id) == source


def test_a_source_naming_an_unknown_provider_is_refused_with_an_explanation(
    db: sqlite3.Connection,
) -> None:
    source = Source(
        id=new_id(IdPrefix.SOURCE),
        provider_id=new_id(IdPrefix.PROVIDER),
        title="Bautismos",
        citation="libro 12, f.47v",
        retrieved_at=MOMENT,
        tier=SourceTier.PRIMARY,
    )

    with pytest.raises(RecordNotFoundError, match="must come from somewhere"):
        SourceRepository(db).create(source)


def test_support_can_carry_a_citation_quality_and_note(db: sqlite3.Connection) -> None:
    """GEDCOM QUALITY_OF_DATA lives on the citation; NULL means nothing was asserted."""
    person_id = add_person(db)
    first = add_evidence(db, add_source(db, add_provider(db)))
    second = add_evidence(db, add_source(db, add_provider(db)))
    claim = Claim(
        id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.BIRTH, subject_person_id=person_id
    )
    repo = ClaimRepository(db)
    repo.create(claim, [first])

    repo.add_support(
        claim.id,
        second,
        citation=CitationAssertion(quality=3, note="informant was the father"),
        reason="second witness corroborates",
    )

    rows = db.execute(
        "SELECT evidence_id, quality, analysis_note FROM claim_support"
        " WHERE claim_id = ? ORDER BY created_at, rowid",
        (claim.id,),
    ).fetchall()
    assert [(row["quality"], row["analysis_note"]) for row in rows] == [
        (None, ""),
        (3, "informant was the father"),
    ]


def test_a_claim_round_trips_through_the_repository(db: sqlite3.Connection) -> None:
    person_id = add_person(db)
    evidence_id = add_evidence(db, add_source(db, add_provider(db)))
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.MIGRATION,
        subject_person_id=person_id,
        status=ClaimStatus.HYPOTHESIS,
        value="Buenos Aires",
        event_date="ABT 1910",
    )

    ClaimRepository(db).create(claim, [evidence_id])

    assert ClaimRepository(db).get(claim.id) == claim


def test_reading_an_absent_record_returns_none_rather_than_raising(db: sqlite3.Connection) -> None:
    """Lookups are how the UI asks "do we have this?"; absence is an answer, not a fault."""
    missing = new_id(IdPrefix.PERSON)

    assert PersonRepository(db).get(missing) is None


def test_assessing_an_absent_claim_is_a_fault(db: sqlite3.Connection) -> None:
    with pytest.raises(RecordNotFoundError):
        ClaimRepository(db).proof_check(new_id(IdPrefix.CLAIM))


def test_changing_status_of_an_absent_claim_is_a_fault(db: sqlite3.Connection) -> None:
    with pytest.raises(RecordNotFoundError):
        ClaimRepository(db).change_status(
            new_id(IdPrefix.CLAIM), ClaimStatus.REJECTED, reason="nothing there"
        )


# ------------------------------------------------------------------ whole-corpus invariant


def test_a_seeded_corpus_holds_no_prohibited_state(db: sqlite3.Connection) -> None:
    """SPEC §11's invariant suite, run over a small realistic corpus.

    Two people, three sources with lineage, four claims at different stages -- then the checks that
    must never fail on any database this application produces.
    """
    person_repo = PersonRepository(db)
    source_repo = SourceRepository(db)
    evidence_repo = EvidenceRepository(db)
    claim_repo = ClaimRepository(db)

    xoan = Person(
        id=new_id(IdPrefix.PERSON), normalized_name="Xoan Munoz Carballa", birth_year=1884
    )
    maria = Person(
        id=new_id(IdPrefix.PERSON), normalized_name="Maria Diaz Outeiral", birth_year=1890
    )
    person_repo.create(xoan)
    person_repo.create(maria)

    register = add_source(db, add_provider(db, "Arquivo Diocesano"))
    myheritage_copy = add_source(db, add_provider(db, "MyHeritage"))
    source_repo.link_original(myheritage_copy, register)

    parish_extract = Evidence(
        id=new_id(IdPrefix.EVIDENCE),
        source_id=myheritage_copy,
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text="Xoan, nado 12 Mar 1884",
        created_at=utcnow(),
    )
    civil_extract = Evidence(
        id=new_id(IdPrefix.EVIDENCE),
        source_id=add_source(db, add_provider(db, "Rexistro Civil"), title="Nacemento 412"),
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text="Xoan Muñoz, 1884",
        created_at=utcnow(),
    )
    evidence_repo.create(parish_extract)
    evidence_repo.create(civil_extract)

    proven = Claim(id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.BIRTH, subject_person_id=xoan.id)
    claim_repo.create(proven, [parish_extract.id, civil_extract.id])
    claim_repo.set_score(proven.id, ComponentScores.without_explanation(total=96, policy_version=1))
    claim_repo.change_status(proven.id, ClaimStatus.PROVEN, reason="parish and civil agree")

    hypothesis = Claim(
        id=new_id(IdPrefix.CLAIM), claim_type=ClaimType.MARRIAGE, subject_person_id=maria.id
    )
    claim_repo.create(hypothesis, [civil_extract.id])

    # The checks. Every one of these must hold for any database this app produces.
    assert provenance_log.verify_chain(db).ok is True

    orphans = db.execute(
        "SELECT COUNT(*) AS n FROM evidence e"
        " LEFT JOIN source s ON s.id = e.source_id WHERE s.id IS NULL"
    ).fetchone()
    assert orphans["n"] == 0

    unsupported = db.execute(
        "SELECT COUNT(*) AS n FROM claim c WHERE c.tombstoned_at IS NULL AND NOT EXISTS ("
        " SELECT 1 FROM claim_support cs WHERE cs.claim_id = c.id AND cs.removed_at IS NULL)"
    ).fetchone()
    assert unsupported["n"] == 0

    false_proofs = [
        claim_repo.proof_check(str(row["id"]))
        for row in db.execute("SELECT id FROM claim WHERE status = 'PROVEN'")
    ]
    assert len(false_proofs) == 1
    assert all(check.ok for check in false_proofs)

    proven_claims = db.execute("SELECT COUNT(*) AS n FROM claim WHERE status = 'PROVEN'").fetchone()
    assert proven_claims["n"] == 1

    # SPEC §11's other invariant: the chain is retrievable for 100% of conclusions. Not a sample,
    # not the proven ones -- every live claim in the corpus, including the bare hypothesis.
    live = db.execute("SELECT id FROM claim WHERE tombstoned_at IS NULL").fetchall()
    live_ids = [str(row["id"]) for row in live]
    chains = [load_chain(db, claim_id) for claim_id in live_ids]
    assert len(chains) == len(live_ids) == 2
    assert all(chain is not None for chain in chains)
    assert all(chain.witnesses for chain in chains)
    assert all(chain.trail for chain in chains)

    mutations = db.execute("SELECT COUNT(*) AS n FROM provenance_log").fetchone()["n"]
    assert mutations == 9  # 2 people, 1 lineage, 2 extracts, 2 claims, 1 score, 1 status change


def test_no_confidence_band_is_stored_that_disagrees_with_its_score(db: sqlite3.Connection) -> None:
    """The v3 defect, expressed as a corpus-wide check."""
    claim_id, _ = one_supported_claim(db)
    ClaimRepository(db).set_score(
        claim_id, ComponentScores.without_explanation(total=72, policy_version=1)
    )

    rows = db.execute("SELECT score, band FROM claim WHERE band IS NOT NULL").fetchall()
    assert [str(row["band"]) for row in rows] == [ConfidenceBand.PROBABLE.value]

"""A score nobody computes is not a score (SPEC §5, §14 acceptance 3).

`score_claim` (pure arithmetic) and `ClaimRepository.set_score` (the write) have existed since
Task 1.2, and each is tested on its own. Between them there was no seam: no shipped write path
called the arithmetic, so every conclusion an import or a handwritten note created sat on disk
with `score IS NULL`. The tree therefore had no band to draw, the chain had no arithmetic to show,
and `PROVEN` was unreachable in a real database however well documented the person was.

These tests pin the seam: the moment a claim's evidence set changes, the stored number is the
number the evidence produces, and it is the same number tomorrow.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.capture.evidence import EvidenceOptions, add_evidence
from genealogy_pro.domain.entities import (
    Claim,
    Contradiction,
    ContradictionSide,
    Evidence,
    Person,
    ProposedEvidence,
    Provider,
    Source,
)
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ConfidenceBand,
    ConflictSeverity,
    EvidenceType,
    ProviderKind,
    ScoreComponent,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.evidence.policy import DEFAULT_POLICY
from genealogy_pro.evidence.rescoring import rescore_claim, rescore_claims, rescore_live_claims
from genealogy_pro.gedcom.importer import ImportRequest, import_gedcom
from genealogy_pro.review.queue import accept
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    ContradictionRepository,
    EvidenceRepository,
    PersonRepository,
    ProposalRepository,
    ProviderRepository,
    SourceRepository,
)

MOMENT = datetime(2026, 11, 2, 12, 0, tzinfo=UTC)
FIXTURE_DIR = Path("tests/fixtures/gedcom/myheritage_sample")


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "rescoring.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


def stored_claim(conn: sqlite3.Connection, claim_id: str) -> tuple[int | None, str | None]:
    row = conn.execute(
        "SELECT score, band FROM claim WHERE id = :claim", {"claim": claim_id}
    ).fetchone()
    return row["score"], row["band"]


def components(conn: sqlite3.Connection, claim_id: str) -> dict[str, tuple[float, float]]:
    rows = conn.execute(
        "SELECT component, value, weight FROM claim_score_component WHERE claim_id = :claim",
        {"claim": claim_id},
    ).fetchall()
    return {str(row["component"]): (row["value"], row["weight"]) for row in rows}


def unscored_live_claims(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) AS n FROM claim WHERE tombstoned_at IS NULL AND score IS NULL"
    ).fetchone()["n"]


def one_person(conn: sqlite3.Connection, name: str) -> str:
    person_id = new_id(IdPrefix.PERSON)
    PersonRepository(conn).create(Person(id=person_id, normalized_name=name), reason="fixture")
    return person_id


# --- the write paths score what they create ---------------------------------------


def test_a_handwritten_fact_is_scored_as_it_is_written(conn: sqlite3.Connection) -> None:
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    captured = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text="bautisada el 12 de marzo de 1884",
            citation="Parish register, book 12, folio 47v",
            title="Rexistro de bautismos",
            value="12 March 1884",
            date="12 March 1884",
            created_or_published="1884",
        ),
        at=MOMENT,
    )

    score, band = stored_claim(conn, captured.claim_id)
    assert score is not None, "a claim written by capture carries no score"
    assert band is not None, "a score without a band cannot be drawn on a tree"
    assert len(components(conn, captured.claim_id)) == 5


def test_an_accepted_review_proposal_is_scored(conn: sqlite3.Connection) -> None:
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    source = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.OCCUPATION,
            extracted_text="labradora de la tierra",
            citation="Census page transcribed by hand",
            title="Censo de 1900",
            value="farmer",
            created_or_published="1900",
        ),
        at=MOMENT,
    )

    proposal = ProposedEvidence(
        id=new_id(IdPrefix.PROPOSAL),
        source_id=source.source_id,
        subject_person_id=person_id,
        claim_type=ClaimType.RESIDENCE.value,
        extracted_text="vecina de Vigo",
        model_id="test-model",
        prompt_hash="0" * 64,
        value="Vigo",
        event_date="1900",
        confidence=97,
        created_at=MOMENT,
    )
    ProposalRepository(conn).record(proposal, at=MOMENT)
    decision = accept(conn, proposal.id, note="read off the page", at=MOMENT)
    assert decision.claim_id is not None

    score, band = stored_claim(conn, decision.claim_id)
    assert score is not None
    assert band == ConfidenceBand.from_score(score).value, (
        "the band written beside a score has to be the band that score implies"
    )
    assert score < 70, "one uncorroborated extract is a pointer, not a proof"


def test_every_conclusion_the_real_export_creates_is_scored(conn: sqlite3.Connection) -> None:
    fixture = next(FIXTURE_DIR.glob("*.ged"))
    result = import_gedcom(conn, ImportRequest(data=fixture.read_bytes(), file_name=fixture.name))
    assert not result.aborted

    total = conn.execute("SELECT COUNT(*) AS n FROM claim WHERE tombstoned_at IS NULL").fetchone()[
        "n"
    ]
    assert total > 0, "the sample must actually create conclusions"
    unscored = unscored_live_claims(conn)
    assert unscored == 0, f"{unscored} of {total} imported conclusions have no score"


# --- re-scoring is reproducible, and reacts to evidence ---------------------------


def test_scoring_twice_gives_the_identical_number(conn: sqlite3.Connection) -> None:
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    captured = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text="nacida en 1884",
            citation="Parish register, book 12",
            title="Rexistro de bautismos",
            date="1884",
            created_or_published="1884",
        ),
        at=MOMENT,
    )
    first = rescore_claim(conn, captured.claim_id, at=MOMENT)
    second = rescore_claim(conn, captured.claim_id, at=MOMENT)
    assert first is not None and second is not None

    assert first == second
    assert first.total == stored_claim(conn, captured.claim_id)[0]


def test_rescoring_an_unchanged_claim_changes_nothing_on_disk(conn: sqlite3.Connection) -> None:
    """A re-score that produces the same number writes no row and no audit entry.

    Rescoring is the only thing a repeated import does to a conclusion it has already seen, and the
    audit trail is append-only (SPEC §6 rule 3): if recomputing an identical number counted as a
    mutation, every re-import would bury the decisions a researcher actually made under arithmetic
    that decided nothing. The component rows are the other half of the test — a score's explanation
    is five rows, and five rows written twice is ten rows describing one state.
    """
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    captured = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text="baptizada 12 xaneiro 1884",
            citation="Parish register, book 12, folio 47v",
            title="Rexistro de bautismos",
            date="1884",
            created_or_published="1884",
        ),
        at=MOMENT,
    )
    before_events = conn.execute(
        "SELECT COUNT(*) AS n FROM provenance_log WHERE entity_id = :claim",
        {"claim": captured.claim_id},
    ).fetchone()["n"]
    before_components = conn.execute(
        "SELECT COUNT(*) AS n FROM claim_score_component WHERE claim_id = :claim",
        {"claim": captured.claim_id},
    ).fetchone()["n"]

    score = rescore_claim(conn, captured.claim_id, reason="scored again", at=MOMENT)

    after_events = conn.execute(
        "SELECT COUNT(*) AS n FROM provenance_log WHERE entity_id = :claim",
        {"claim": captured.claim_id},
    ).fetchone()["n"]
    after_components = conn.execute(
        "SELECT COUNT(*) AS n FROM claim_score_component WHERE claim_id = :claim",
        {"claim": captured.claim_id},
    ).fetchone()["n"]

    assert score is not None, "the claim is live, so the caller gets its score back"
    assert after_events == before_events, "a score that did not change is not a mutation"
    assert after_components == before_components == 5, "one explanation, not two copies of it"


def _document(conn: sqlite3.Connection, provider: str, title: str, record_type: str) -> str:
    """One custodian's record, returned as the id of its extract."""
    provider_id = new_id(IdPrefix.PROVIDER)
    ProviderRepository(conn).create(
        Provider(id=provider_id, name=provider, kind=ProviderKind.RECORDS), reason="fixture"
    )
    source_id = new_id(IdPrefix.SOURCE)
    SourceRepository(conn).create(
        Source(
            id=source_id,
            provider_id=provider_id,
            title=title,
            citation=f"{title}, folio 47v",
            retrieved_at=MOMENT,
            tier=SourceTier.PRIMARY,
            source_type=record_type,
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
            extracted_text="bautizada en 1884",
            created_at=MOMENT,
        ),
        reason="fixture",
    )
    return evidence_id


def test_a_second_independent_document_raises_the_score(conn: sqlite3.Connection) -> None:
    #: Two custodians, two kinds of document, one conclusion. SPEC §5's `independence` component
    #: counts distinct record types and distinct providers, and both come out of the source rows --
    #: this is the path where the database's own metadata reaches the number.
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    first = _document(conn, "Parish of Santiago", "Rexistro de bautismos", "parish_baptism")
    second = _document(conn, "Registro Civil de Vigo", "Registro civil", "civil_birth")

    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(conn).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.BIRTH,
            subject_person_id=person_id,
            status=ClaimStatus.HYPOTHESIS,
            value="1884",
            event_date="1884",
        ),
        (first,),
        reason="fixture",
    )

    alone = rescore_claim(conn, claim_id, at=MOMENT)
    assert alone is not None

    ClaimRepository(conn).add_support(claim_id, second, reason="fixture", at=MOMENT)
    corroborated = rescore_claim(conn, claim_id, reason="re-scored after a new support", at=MOMENT)
    assert corroborated is not None

    assert corroborated.total > alone.total
    assert components(conn, claim_id)[ScoreComponent.INDEPENDENCE.value][0] > 0.0


def test_an_unresolved_major_conflict_zeroes_consistency(conn: sqlite3.Connection) -> None:
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    first = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text="bautizada el 12 de marzo de 1884",
            citation="Parish register, book 12",
            title="Rexistro de bautismos",
            value="12 March 1884",
            date="12 March 1884",
            created_or_published="1884",
            tier=SourceTier.PRIMARY,
        ),
        at=MOMENT,
    )
    second = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text="nacimiento declarado en 1886",
            citation="Civil registration, Vigo 1886",
            title="Registro civil",
            value="1886",
            date="1886",
            created_or_published="1886",
            tier=SourceTier.SECONDARY,
        ),
        at=MOMENT,
    )

    before = rescore_claim(conn, first.claim_id, at=MOMENT)
    assert before is not None
    repository = ContradictionRepository(conn)
    repository.record(
        Contradiction(
            id=new_id(IdPrefix.CONTRADICTION),
            subject_kind="person",
            subject_id=person_id,
            field_name="birth_date",
            explanation="the register says 1884, the civil record says 1886",
            sides=(
                ContradictionSide(side=1, assertion="12 March 1884", claim_id=first.claim_id),
                ContradictionSide(side=2, assertion="1886", claim_id=second.claim_id),
            ),
            severity=ConflictSeverity.MAJOR,
        ),
        reason="fixture",
        at=MOMENT,
    )

    after = rescore_claim(conn, first.claim_id, at=MOMENT)
    assert after is not None
    consistency = components(conn, first.claim_id)[ScoreComponent.CONSISTENCY.value][0]
    assert consistency == 0.0
    assert after.total < before.total
    counts = ClaimRepository(conn).conflict_counts(first.claim_id)
    assert counts.unresolved_major == 1


def test_a_pack_policy_change_re_scores_every_claim(conn: sqlite3.Connection) -> None:
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    captured = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text="bautizada en 1884",
            citation="Parish register, book 12",
            title="Rexistro de bautismos",
            date="1884",
            created_or_published="1884",
        ),
        at=MOMENT,
    )
    baseline = rescore_claim(conn, captured.claim_id, at=MOMENT)
    assert baseline is not None
    original_weight = components(conn, captured.claim_id)[ScoreComponent.SOURCE_QUALITY.value][1]

    #: A pack that treats oral tradition as heavier than the default: every claim it touched must
    # now carry the weight actually used, not the one stored when it was written (SPEC §5, §7).
    policy = DEFAULT_POLICY.with_weights(
        source_quality=40, independence=15, corroboration=20, consistency=15, event_proximity=10
    )
    touched = rescore_live_claims(conn, policy=policy, reason="pack policy change", at=MOMENT)

    assert touched == 1
    stored = components(conn, captured.claim_id)
    assert stored[ScoreComponent.SOURCE_QUALITY.value][1] == 40.0
    assert stored[ScoreComponent.SOURCE_QUALITY.value][0] == baseline.components[0].value
    assert original_weight == 30.0


def test_an_unreadable_event_date_is_scored_as_unknown_not_as_zero(
    conn: sqlite3.Connection,
) -> None:
    """A date the tool cannot parse must not become a date far from the document.

    SPEC §5's `event_proximity` counts "unknown" as 0.40, not 0: a baptism register whose event
    line reads "circa unknown" is not as contemporary as one dated the same year, but treating it
    as infinitely distant would punish the researcher for a transcription gap rather than name it.
    """
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    captured = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text="bautizada, fecha ilegible",
            citation="Parish register, book 12",
            title="Rexistro de bautismos",
            date="circa unknown",
            created_or_published="1884",
        ),
        at=MOMENT,
    )
    score = rescore_claim(conn, captured.claim_id, at=MOMENT)
    assert score is not None

    proximity = components(conn, captured.claim_id)[ScoreComponent.EVENT_PROXIMITY.value][0]
    assert proximity == DEFAULT_POLICY.proximity_value(None)
    assert any("creation date" in gap for gap in score.gaps), "the gap must be named, not implied"


def test_a_document_with_no_creation_date_is_scored_as_unknown(conn: sqlite3.Connection) -> None:
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    captured = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text="bautizada en 1884",
            citation="Parish register, book 12",
            title="Rexistro de bautismos",
            date="1884",
        ),
        at=MOMENT,
    )
    score = rescore_claim(conn, captured.claim_id, at=MOMENT)
    assert score is not None
    proximity = components(conn, captured.claim_id)[ScoreComponent.EVENT_PROXIMITY.value][0]
    assert proximity == DEFAULT_POLICY.proximity_value(None)


def test_a_retired_claim_is_never_scored_again(conn: sqlite3.Connection) -> None:
    """A tombstoned conclusion keeps the number it had when it was retired (SPEC §6 rule 4).

    Re-scoring a retired claim would write an audit entry for a record the researcher set aside,
    and the tree would then be reading an explanation produced after the decision to discard it.
    """
    person_id = one_person(conn, "SEOANE OTERO, ENCARNACTION")
    captured = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text="bautizada en 1884",
            citation="Parish register, book 12",
            title="Rexistro de bautismos",
            date="1884",
            created_or_published="1884",
        ),
        at=MOMENT,
    )
    before = stored_claim(conn, captured.claim_id)
    events_before = conn.execute(
        "SELECT COUNT(*) AS n FROM provenance_log WHERE entity_id = :claim",
        {"claim": captured.claim_id},
    ).fetchone()["n"]

    ClaimRepository(conn).tombstone(
        captured.claim_id, reason="duplicate of a later record", at=MOMENT
    )
    scored = rescore_claim(conn, captured.claim_id, at=MOMENT)
    batch = rescore_claims(conn, [captured.claim_id, "CLAIM-does-not-exist"], at=MOMENT)

    assert scored is None, "a retired conclusion has no band to draw"
    assert batch == 0, "rescoring a set of retired and absent claims wrote nothing"
    assert stored_claim(conn, captured.claim_id) == before
    events_after = conn.execute(
        "SELECT COUNT(*) AS n FROM provenance_log WHERE entity_id = :claim",
        {"claim": captured.claim_id},
    ).fetchone()["n"]
    assert events_after == events_before + 1, "only the retirement itself is audited"

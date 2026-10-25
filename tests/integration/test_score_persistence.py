"""Persisting a score and its explanation together (SPEC §5, ADR-003).

`claim.score` says how well supported a conclusion is; `claim_score_component` says *why*, one row
per component carrying the weight actually applied. Both have to land in one transaction: an
explanation that disagrees with the number beside it is v3's defect moved into a new table, and a
score stored without its components cannot be explained to anyone who asks how 97 was reached.

What the *value object* refuses -- invented words, a partial explanation, parts that do not add
up -- is pinned in `tests/unit/domain/test_scoring.py`. Only one appears here, and it appears
because this is the boundary where a refusal must provably leave no trace in the database.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import Claim, Evidence, Person, Source
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ConfidenceBand,
    EvidenceType,
    ScoreComponent,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.domain.scoring import ComponentScore, ComponentScores, round_half_up
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    EvidenceRepository,
    PersonRepository,
    SourceRepository,
)

MOMENT = datetime(2026, 10, 25, 12, 0, tzinfo=UTC)

#: The explanation of a well-documented birth: primary parish extract, two kinds of document, two
#: custodians, three pieces of evidence, nothing in conflict, one year between record and event.
DEFAULT_COMPONENTS: tuple[ComponentScore, ...] = (
    ComponentScore(ScoreComponent.SOURCE_QUALITY, 1.0, 30),
    ComponentScore(ScoreComponent.INDEPENDENCE, 0.8, 25),
    ComponentScore(ScoreComponent.CORROBORATION, 0.6, 20),
    ComponentScore(ScoreComponent.CONSISTENCY, 1.0, 15),
    ComponentScore(ScoreComponent.EVENT_PROXIMITY, 0.925, 10),
)


def scored(components: tuple[ComponentScore, ...] = DEFAULT_COMPONENTS) -> ComponentScores:
    """A score whose total is derived from its parts, exactly as scoring derives one."""
    return ComponentScores(
        policy_version=1,
        components=components,
        total=round_half_up(sum(item.points for item in components)),
    )


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "score.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def claim_id(conn: sqlite3.Connection) -> str:
    """A real claim, seeded through the repositories so the audit trail under test is genuine."""
    provider_id = new_id(IdPrefix.PROVIDER)
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, 'records', ?)",
        (provider_id, "Arquivo Histórico Diocesano", MOMENT.isoformat()),
    )

    person_id = new_id(IdPrefix.PERSON)
    PersonRepository(conn).create(
        Person(id=person_id, normalized_name="SEOANE OTERO, ENCARNACTION"), reason="fixture"
    )

    source_id = new_id(IdPrefix.SOURCE)
    SourceRepository(conn).create(
        Source(
            id=source_id,
            provider_id=provider_id,
            title="Rexistro de bautismos",
            citation="AHDL, libro 12, f.47v",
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
            extracted_text="bautisado a 12 de marzo de 1884",
            created_at=MOMENT,
        ),
        reason="fixture",
    )

    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.BIRTH,
        subject_person_id=person_id,
        status=ClaimStatus.HYPOTHESIS,
        value="12 March 1884",
    )
    ClaimRepository(conn).create(claim, (evidence_id,), reason="fixture")
    return claim.id


def component_rows(conn: sqlite3.Connection) -> dict[str, tuple[float, float, int]]:
    rows = conn.execute(
        "SELECT component, value, weight, policy_version FROM claim_score_component"
    ).fetchall()
    return {
        str(row["component"]): (row["value"], row["weight"], row["policy_version"]) for row in rows
    }


# --- the explanation is stored with the number ----------------------------------


def test_a_score_lands_with_one_row_per_component(conn: sqlite3.Connection, claim_id: str) -> None:
    ClaimRepository(conn).set_score(claim_id, scored(), reason="scored")

    row = conn.execute("SELECT score, band, policy_version FROM claim WHERE id = ?", (claim_id,))
    stored = row.fetchone()
    assert (stored["score"], stored["band"], stored["policy_version"]) == (86, "highly_likely", 1)

    components = component_rows(conn)
    assert set(components) == {component.value for component in ScoreComponent}
    assert components[ScoreComponent.EVENT_PROXIMITY.value] == (0.925, 10.0, 1)


def test_the_stored_explanation_adds_up_to_the_stored_score(
    conn: sqlite3.Connection, claim_id: str
) -> None:
    """What a provenance panel will recompute from the rows must equal the number on the claim card.

    The invariant is enforced on the object (see `domain/scoring.py`); this checks it survives the
    round trip through SQL, where floats are stored and read back -- which is where "97 explained by
    84" would reappear if weights or values were persisted differently from how they were applied.
    """
    ClaimRepository(conn).set_score(claim_id, scored(), reason="scored")

    recomputed = conn.execute(
        "SELECT ROUND(SUM(value * weight)) AS total FROM claim_score_component"
    ).fetchone()["total"]
    claimed = conn.execute("SELECT score FROM claim WHERE id = ?", (claim_id,)).fetchone()["score"]

    assert float(recomputed) == float(claimed)


def test_re_scoring_updates_the_explanation_rather_than_adding_a_second_one(
    conn: sqlite3.Connection, claim_id: str
) -> None:
    """A claim is re-scored every time evidence changes. Five rows per re-scoring would mean an
    explanation panel showing five components from 2026 beside five from 2027."""
    repository = ClaimRepository(conn)
    repository.set_score(claim_id, scored(), reason="first")

    weakened = tuple(
        ComponentScore(item.component, item.value / 2, item.weight) for item in DEFAULT_COMPONENTS
    )
    repository.set_score(claim_id, scored(weakened), reason="second")

    components = component_rows(conn)
    assert len(components) == 5
    assert components[ScoreComponent.CORROBORATION.value] == (0.3, 20.0, 1)


def test_the_audit_entry_records_which_policy_scored_the_claim(
    conn: sqlite3.Connection, claim_id: str
) -> None:
    ClaimRepository(conn).set_score(claim_id, scored(), reason="scored")

    # The newest entry, not the first: seeding the claim through the repositories logged its own
    # creation beside this mutation, and `seq` ascending would audit the fixture instead.
    payload = conn.execute(
        "SELECT after_json FROM provenance_log WHERE entity_id = ? ORDER BY seq DESC LIMIT 1",
        (claim_id,),
    ).fetchone()["after_json"]
    recorded = json.loads(payload)

    assert recorded["policy_version"] == 1
    assert recorded["band"] == ConfidenceBand.HIGHLY_LIKELY.value
    assert recorded["components"][ScoreComponent.SOURCE_QUALITY.value] == 1.0


# --- what cannot be written, and what a refusal leaves behind -------------------


def test_an_invented_component_word_never_reaches_the_table(
    conn: sqlite3.Connection, claim_id: str
) -> None:
    """The quiet failure: a word outside the vocabulary, written now and noticed only when something
    tries to explain the score, or after a restore that verified every byte and nothing of meaning.
    The column has no CHECK on purpose (SPEC §10 keeps vocabularies in `domain/enums.py`), so the
    value object is what refuses it."""
    with pytest.raises(ValueError, match="ScoreComponent"):
        scored((*DEFAULT_COMPONENTS[:-1], ComponentScore("evidence_count", 0.75, 10)))

    row = conn.execute("SELECT score, band FROM claim WHERE id = ?", (claim_id,)).fetchone()
    assert (row["score"], row["band"]) == (None, None)
    assert component_rows(conn) == {}


def test_a_score_can_still_be_written_without_components(
    conn: sqlite3.Connection, claim_id: str
) -> None:
    """A number with no explanation is a state storage must survive: imports carry somebody else's
    rating, and M0 exercised scoring before any scorer existed."""
    bare = ComponentScores.without_explanation(total=71, policy_version=1)
    ClaimRepository(conn).set_score(claim_id, bare, reason="bare")

    row = conn.execute("SELECT band FROM claim WHERE id = ?", (claim_id,)).fetchone()
    assert row["band"] == "probable"
    assert component_rows(conn) == {}

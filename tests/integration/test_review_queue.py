"""The review queue: a model suggests, a person decides (Task 1.12; SPEC §6 rule 1).

What is being protected here is not convenience but a door with one direction. A machine may put a
suggestion into `proposed_evidence`; it may not take it out. Until a human decides, the suggestion
exists nowhere else — not as evidence, not as a claim, not as a score. The tests below check that
invariant from both sides: the machine's side cannot cross, the human's side produces exactly what
SPEC §4 says a conclusion needs, and the queue never leaks into the proof gate before a decision.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.domain.entities import Person, ProposedEvidence, Provider, Source
from genealogy_pro.domain.enums import (
    ActorKind,
    ClaimStatus,
    ClaimType,
    ProposalStatus,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.review.queue import (
    AlreadyDecidedError,
    Correction,
    ProposalNotFoundError,
    ReviewError,
    accept,
    queue,
    reject,
)
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.graph_store_sqlite import SqliteGraphStore
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    PersonRepository,
    ProposalRepository,
    ProviderRepository,
    RecordNotFoundError,
    RepositoryError,
    SourceRepository,
)

STAMP = datetime(2026, 10, 31, 9, 0, tzinfo=UTC)
LATER = datetime(2026, 10, 31, 10, 30, tzinfo=UTC)
MISSING = "PRS-00000000-0000-0000-0000-000000000000"
TEXT = "nació el 3 de enero de 1884"


def fresh_database(tmp_path: Path) -> Path:
    """A migrated database, exactly as `gpro db init` leaves it."""
    path = tmp_path / "genealogy.db"
    init_database(path)
    return path


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(fresh_database(tmp_path))
    yield conn
    conn.close()


class World:
    """One person, one provider, one citable source: the minimum a suggestion needs to exist."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.person_id = new_id(IdPrefix.PERSON)
        self.provider_id = new_id(IdPrefix.PROVIDER)
        self.source_id = new_id(IdPrefix.SOURCE)

    def build(self) -> World:
        PersonRepository(self.conn).create(
            Person(
                id=self.person_id,
                normalized_name="nunez, aurora",
                given_name="Aurora",
                surname="Núñez",
            ),
            at=STAMP,
        )
        ProviderRepository(self.conn).create(
            Provider(
                id=self.provider_id,
                name="Parroquia de Cambados",
                kind=ProviderKind.RECORDS,
                country="ES",
            ),
            at=STAMP,
        )
        SourceRepository(self.conn).create(
            Source(
                id=self.source_id,
                provider_id=self.provider_id,
                title="Acta de bautismo, Cambados, 1884",
                citation="Acta de bautismo 3-1-1884, parroquia de Cambados, libro 4, folio 21",
                retrieved_at=STAMP,
                tier=SourceTier.PRIMARY,
            ),
            at=STAMP,
        )
        return self

    def suggestion(
        self,
        *,
        claim_type: ClaimType = ClaimType.BIRTH,
        text: str = TEXT,
        at: datetime = STAMP,
    ) -> ProposedEvidence:
        """One machine suggestion, recorded under the model actor, never a person's."""
        proposal = ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=self.source_id,
            subject_person_id=self.person_id,
            claim_type=claim_type.value,
            extracted_text=text,
            model_id="qwen2.5-7b",
            prompt_hash="0" * 64,
            value="3 January 1884",
            event_date="1884-01-03",
            page_number=21,
            confidence=91,
            created_at=at,
        )
        ProposalRepository(self.conn, actor=ActorKind.AI_SUGGESTION).record(proposal, at=at)
        return proposal


def live(conn: sqlite3.Connection, proposal_id: str) -> ProposedEvidence:
    """The stored row, with the missing-row case already argued away."""
    stored = ProposalRepository(conn).get(proposal_id)
    assert stored is not None
    return stored


def count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def audit(conn: sqlite3.Connection, entity_id: str) -> list[tuple[str, str]]:
    rows = conn.execute(
        "SELECT actor_kind, action FROM provenance_log WHERE entity_id = ? ORDER BY seq",
        (entity_id,),
    ).fetchall()
    return [(str(row["actor_kind"]), str(row["action"])) for row in rows]


# ---------------------------------------------------------------- the machine side


def test_a_model_may_put_a_suggestion_in_and_it_shows_up_pending(db: sqlite3.Connection) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()

    entries = queue(db)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.proposal.id == proposal.id
    assert entry.proposal.status == ProposalStatus.PENDING
    assert entry.proposal.page_number == 21
    # The reviewer sees the citation and the name, not two bare foreign keys.
    assert "Cambados" in entry.citation
    assert entry.person.given_name == "Aurora"
    assert count(db, "claim") == 0
    assert count(db, "evidence") == 0


def test_a_model_cannot_take_its_own_suggestion_out(db: sqlite3.Connection) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()

    with pytest.raises(RepositoryError, match="only a user may decide"):
        ProposalRepository(db, actor=ActorKind.AI_SUGGESTION).decide(
            proposal.id, status=ProposalStatus.ACCEPTED, note="looks right to me", at=LATER
        )
    with pytest.raises(RepositoryError, match="only a user may decide"):
        ProposalRepository(db, actor=ActorKind.SYSTEM).decide(
            proposal.id, status=ProposalStatus.REJECTED, note="system cleanup", at=LATER
        )

    # The refusal is not partial: nothing was written, and the queue still has the suggestion.
    assert count(db, "claim") == 0
    assert count(db, "evidence") == 0
    assert live(db, proposal.id).status == ProposalStatus.PENDING
    assert audit(db, proposal.id) == [("ai_suggestion", "created")]


def test_a_proposal_cannot_enter_the_queue_already_decided(db: sqlite3.Connection) -> None:
    ctx = World(db).build()
    decided = ProposedEvidence(
        id=new_id(IdPrefix.PROPOSAL),
        source_id=ctx.source_id,
        subject_person_id=ctx.person_id,
        claim_type=ClaimType.BIRTH.value,
        extracted_text=TEXT,
        model_id="qwen2.5-7b",
        prompt_hash="0" * 64,
        status=ProposalStatus.ACCEPTED,
        decided_at=LATER,
        result_claim_id=new_id(IdPrefix.CLAIM),
        created_at=STAMP,
    )
    with pytest.raises(RepositoryError, match="presupposes a decision"):
        ProposalRepository(db, actor=ActorKind.AI_SUGGESTION).record(decided, at=STAMP)
    assert count(db, "proposed_evidence") == 0


def test_the_schema_alone_refuses_a_decision_with_no_timestamp(
    db: sqlite3.Connection,
) -> None:
    ctx = World(db).build()
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT INTO proposed_evidence (id, source_id, subject_person_id, claim_type,"
            " extracted_text, model_id, prompt_hash, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'accepted', ?)",
            (
                new_id(IdPrefix.PROPOSAL),
                ctx.source_id,
                ctx.person_id,
                ClaimType.BIRTH.value,
                TEXT,
                "qwen2.5-7b",
                "0" * 64,
                STAMP.isoformat(),
            ),
        )


# ---------------------------------------------------------------- accepting


def test_accepting_writes_evidence_citing_the_source_and_a_hypothesis_claim(
    db: sqlite3.Connection,
) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()

    decision = accept(db, proposal.id, note="read the page myself, matches the image", at=LATER)

    assert decision.outcome == ProposalStatus.ACCEPTED
    assert decision.evidence_id is not None
    assert decision.claim_id is not None

    evidence = db.execute(
        "SELECT source_id, evidence_type, extracted_text FROM evidence WHERE id = ?",
        (decision.evidence_id,),
    ).fetchone()
    assert evidence["source_id"] == ctx.source_id
    assert evidence["evidence_type"] == "birth_date"
    assert evidence["extracted_text"] == "nació el 3 de enero de 1884"

    claim = db.execute(
        "SELECT claim_type, status, value, event_date FROM claim WHERE id = ?",
        (decision.claim_id,),
    ).fetchone()
    # Endorsed is not proven: SPEC §5 decides later, and the gate has not run here.
    assert claim["status"] == ClaimStatus.HYPOTHESIS.value
    assert claim["value"] == "3 January 1884"
    assert claim["event_date"] == "1884-01-03"

    support = db.execute(
        "SELECT evidence_id FROM claim_support WHERE claim_id = ?", (decision.claim_id,)
    ).fetchall()
    assert [row["evidence_id"] for row in support] == [decision.evidence_id]

    stored = live(db, proposal.id)
    assert stored.status == ProposalStatus.ACCEPTED
    assert stored.result_claim_id == decision.claim_id
    assert stored.decision_note == "read the page myself, matches the image"


def test_accepting_keeps_the_model_words_while_the_human_endorses_others(
    db: sqlite3.Connection,
) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()

    decision = accept(
        db,
        proposal.id,
        note="the model misread the day; the register says 5",
        correction=Correction(value="5 January 1884", event_date="1884-01-05"),
        at=LATER,
    )

    evidence_text = db.execute(
        "SELECT extracted_text FROM evidence WHERE id = ?", (decision.evidence_id,)
    ).fetchone()["extracted_text"]
    claim_row = db.execute(
        "SELECT value, event_date FROM claim WHERE id = ?", (decision.claim_id,)
    ).fetchone()

    assert evidence_text == "nació el 3 de enero de 1884"  # what the model said
    assert claim_row["value"] == "5 January 1884"  # what the human is claiming
    assert claim_row["event_date"] == "1884-01-05"


def test_accepting_without_a_reason_is_refused_before_anything_is_written(
    db: sqlite3.Connection,
) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()

    with pytest.raises(ReviewError, match="needs a note"):
        accept(db, proposal.id, note="   ", at=LATER)
    assert count(db, "claim") == 0
    assert count(db, "evidence") == 0
    assert live(db, proposal.id).status == ProposalStatus.PENDING
    assert audit(db, proposal.id) == [("ai_suggestion", "created")]


def test_a_lineage_suggestion_cannot_be_accepted_as_a_fact(db: sqlite3.Connection) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion(
        claim_type=ClaimType.PARENT_CHILD,
        text="Juan era el padre de Aurora",
    )

    with pytest.raises(ReviewError, match="cannot be accepted as a fact"):
        accept(db, proposal.id, note="looks like a father", at=LATER)
    assert count(db, "evidence") == 0
    assert count(db, "claim") == 0
    assert live(db, proposal.id).status == ProposalStatus.PENDING


def test_a_decided_row_leaves_the_pending_queue_but_stays_readable(db: sqlite3.Connection) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()

    decision = accept(db, proposal.id, note="verified against the scan", at=LATER)
    assert count(db, "proposed_evidence") == 1
    assert ProposalRepository(db).pending() == ()
    assert (
        db.execute("SELECT status FROM proposed_evidence WHERE id = ?", (proposal.id,)).fetchone()[
            "status"
        ]
        == ProposalStatus.ACCEPTED.value
    )
    assert decision.proposal_id == proposal.id


# ---------------------------------------------------------------- rejecting


def test_rejecting_writes_the_decision_and_nothing_else(db: sqlite3.Connection) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()

    decision = reject(db, proposal.id, note="the folio is the wrong person", at=LATER)

    assert decision.outcome == ProposalStatus.REJECTED
    assert decision.evidence_id is None
    assert decision.claim_id is None
    assert count(db, "evidence") == 0
    assert count(db, "claim") == 0

    stored = live(db, proposal.id)
    assert stored.status == ProposalStatus.REJECTED
    assert stored.decision_note == "the folio is the wrong person"
    assert stored.result_claim_id is None
    assert audit(db, proposal.id) == [("ai_suggestion", "created"), ("user", "updated")]


def test_rejecting_without_a_reason_is_refused(db: sqlite3.Connection) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()
    with pytest.raises(ReviewError, match="needs a reason"):
        reject(db, proposal.id, note="")
    assert live(db, proposal.id).status == ProposalStatus.PENDING


def test_a_suggestion_is_decided_once(db: sqlite3.Connection) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()
    accept(db, proposal.id, note="confirmed by the scan", at=LATER)

    with pytest.raises(AlreadyDecidedError, match="already accepted"):
        reject(db, proposal.id, note="changed my mind", at=LATER)
    with pytest.raises(RepositoryError, match="cannot un-decide"):
        ProposalRepository(db).decide(
            proposal.id, status=ProposalStatus.PENDING, note="reset", at=LATER
        )


def test_deciding_an_id_that_does_not_exist_raises(db: sqlite3.Connection) -> None:
    World(db).build()
    with pytest.raises(ProposalNotFoundError, match="no live proposal"):
        reject(db, MISSING, note="nothing there", at=LATER)


# ---------------------------------------------------------------- audit trail and ordering


def test_the_audit_trail_names_the_model_for_the_suggestion_and_the_human_for_the_decision(
    db: sqlite3.Connection,
) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()
    accept(db, proposal.id, note="compared with the scan by hand", at=LATER)

    assert audit(db, proposal.id) == [("ai_suggestion", "created"), ("user", "updated")]


def test_the_queue_is_ordered_oldest_first_and_can_be_filtered_by_person(
    db: sqlite3.Connection,
) -> None:
    ctx = World(db).build()
    other_id = new_id(IdPrefix.PERSON)
    PersonRepository(db).create(Person(id=other_id, normalized_name="other, someone"), at=STAMP)

    older = ctx.suggestion(at=STAMP)
    newer = ProposedEvidence(
        id=new_id(IdPrefix.PROPOSAL),
        source_id=ctx.source_id,
        subject_person_id=other_id,
        claim_type=ClaimType.RESIDENCE.value,
        extracted_text="vecino en Cambados",
        model_id="qwen2.5-7b",
        prompt_hash="1" * 64,
        created_at=LATER,
    )
    ProposalRepository(db, actor=ActorKind.AI_SUGGESTION).record(newer, at=LATER)

    assert [entry.proposal.id for entry in queue(db)] == [older.id, newer.id]
    assert [entry.proposal.id for entry in queue(db, person_id=ctx.person_id)] == [older.id]
    assert queue(db, person_id=MISSING) == ()


def test_a_pending_suggestion_is_invisible_to_every_read_path_the_gate_uses(
    db: sqlite3.Connection,
) -> None:
    ctx = World(db).build()
    ctx.suggestion()

    # The gate and the scorer read claims and evidence; the queue is neither.
    assert count(db, "claim") == 0
    assert count(db, "evidence") == 0
    assert count(db, "claim_score_component") == 0
    assert count(db, "contradiction") == 0
    assert count(db, "proposed_evidence") == 1


def test_an_accepted_suggestion_reaches_the_tree_read_paths(db: sqlite3.Connection) -> None:
    """SPEC §6 rule 1's other half: once a person decides, the result is a normal claim.

    The graph store is what the tree view and the provenance inspector read. If acceptance
    produced a row only those paths could not see, the queue would be a dead end rather than
    the front door of the proof gate.
    """
    ctx = World(db).build()
    proposal = ctx.suggestion()
    decision = accept(db, proposal.id, note="verified against the scan", at=LATER)

    claim_id = decision.claim_id
    evidence_id = decision.evidence_id
    assert claim_id is not None and evidence_id is not None

    explanation = SqliteGraphStore(db).explain_claim(claim_id)
    assert explanation is not None
    assert evidence_id in {row.evidence_id for row in explanation.supported_by}
    # Acceptance scores the conclusion it creates (SPEC §5): a band with no arithmetic behind it
    # would be a guess wearing a label.
    stored = db.execute("SELECT score, band FROM claim WHERE id = ?", (claim_id,)).fetchone()
    assert stored["score"] is not None and stored["band"] is not None
    assert count(db, "claim_score_component") == 5


def test_a_rejected_suggestion_never_reaches_them(db: sqlite3.Connection) -> None:
    ctx = World(db).build()
    proposal = ctx.suggestion()
    reject(db, proposal.id, note="the page names a different person", at=LATER)

    assert count(db, "claim") == 0
    assert count(db, "evidence") == 0
    assert live(db, proposal.id).result_claim_id is None


# ---------------------------------------------------------------- the CLI


def test_cli_queue_lists_pending_suggestions_with_their_context(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = fresh_database(tmp_path)
    conn = connect(db_path)
    World(conn).build().suggestion()
    conn.close()

    code = main(["review", "queue", "--db", str(db_path)])
    out = capsys.readouterr().out
    assert code == EXIT_OK
    assert "1 pending suggestion" in out
    assert "Aurora Núñez" in out
    assert "qwen2.5-7b" in out
    assert "fairly sure of the reading" in out


def test_cli_queue_on_an_empty_database_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = tmp_path / "genealogy.db"
    init_database(db_path)
    code = main(["review", "queue", "--db", str(db_path)])
    assert code == EXIT_OK
    assert "nothing pending" in capsys.readouterr().out


def test_cli_queue_can_be_filtered_by_person(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = fresh_database(tmp_path)
    conn = connect(db_path)
    world = World(conn).build()
    proposal = world.suggestion()
    other_id = new_id(IdPrefix.PERSON)
    PersonRepository(conn).create(Person(id=other_id, normalized_name="other, someone"), at=STAMP)
    conn.close()

    code = main(["review", "queue", "--person", other_id, "--db", str(db_path)])
    out = capsys.readouterr().out
    assert code == EXIT_OK
    assert "nothing pending" in out
    assert proposal.id not in out


def test_cli_accept_then_queue_is_empty(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_path = fresh_database(tmp_path)
    conn = connect(db_path)
    world = World(conn).build()
    proposal = world.suggestion()
    conn.close()

    code = main(
        [
            "review",
            "accept",
            proposal.id,
            "--note",
            "checked the scan by hand",
            "--db",
            str(db_path),
        ]
    )
    assert code == EXIT_OK
    assert "hypothesis until the gate proves it" in capsys.readouterr().out

    conn = connect(db_path)
    assert count(conn, "claim") == 1
    assert count(conn, "evidence") == 1
    conn.close()

    main(["review", "queue", "--db", str(db_path)])
    assert "nothing pending" in capsys.readouterr().out


def test_cli_accept_with_a_blank_note_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = fresh_database(tmp_path)
    conn = connect(db_path)
    proposal = World(conn).build().suggestion()
    conn.close()

    code = main(["review", "accept", proposal.id, "--note", " ", "--db", str(db_path)])
    assert code == EXIT_FAILURE
    assert "needs a note" in capsys.readouterr().err


def test_cli_reject_writes_no_claim(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_path = fresh_database(tmp_path)
    conn = connect(db_path)
    proposal = World(conn).build().suggestion()
    conn.close()

    code = main(["review", "reject", proposal.id, "--note", "wrong folio", "--db", str(db_path)])
    assert code == EXIT_OK
    assert "rejected" in capsys.readouterr().out

    conn = connect(db_path)
    assert count(conn, "claim") == 0
    assert count(conn, "evidence") == 0
    conn.close()


def test_cli_queue_on_a_missing_database_fails_without_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["review", "queue", "--db", str(tmp_path / "nothing.db")])
    assert code == EXIT_FAILURE
    assert "no database" in capsys.readouterr().err


def test_a_proposal_whose_person_is_retired_cannot_be_judged(
    db: sqlite3.Connection,
) -> None:
    """The queue refuses work it cannot show, rather than rendering a half-context card.

    Tombstone guards stop a *repository* retirement while live claims depend on a record, but a
    hand-edited or restored row can still carry a pending suggestion. The entry guard is the
    second line: a reviewer must never be asked to judge a suggestion about nobody.
    """
    world = World(db).build()
    proposal = world.suggestion()
    db.execute(
        "UPDATE person SET tombstoned_at = ? WHERE id = ?",
        (STAMP.isoformat(), world.person_id),
    )

    with pytest.raises(ProposalNotFoundError) as exc:
        queue(db)
    assert world.person_id in str(exc.value)

    with pytest.raises(ProposalNotFoundError) as accepted:
        accept(db, proposal.id, note="still worth a look", at=LATER)
    assert "no live person" in str(accepted.value)
    assert count(db, "claim") == 0


def test_a_proposal_citing_a_retired_source_cannot_be_accepted(db: sqlite3.Connection) -> None:
    """Accepting writes evidence that cites the source; citing a retired one is a dead reference."""
    world = World(db).build()
    proposal = world.suggestion()
    db.execute(
        "UPDATE source SET tombstoned_at = ? WHERE id = ?",
        (STAMP.isoformat(), world.source_id),
    )

    with pytest.raises(ProposalNotFoundError) as exc:
        accept(db, proposal.id, note="the wording is right", at=LATER)
    assert world.source_id in str(exc.value)
    assert count(db, "evidence") == 0
    assert count(db, "claim") == 0


def test_accepting_an_id_that_is_not_in_the_queue_says_so(db: sqlite3.Connection) -> None:
    with pytest.raises(ProposalNotFoundError) as exc:
        accept(db, MISSING, note="whatever", at=LATER)
    assert MISSING in str(exc.value)
    with pytest.raises(ProposalNotFoundError):
        reject(db, MISSING, note="whatever", at=LATER)


def test_deciding_refuses_a_connection_inside_another_transaction(
    db: sqlite3.Connection,
) -> None:
    """Acceptance is its own transaction; nesting it in an unknown one hides its rollback."""
    world = World(db).build()
    proposal = world.suggestion()
    db.execute("BEGIN")
    with pytest.raises(RepositoryError) as exc:
        accept(db, proposal.id, note="fine", at=LATER)
    assert "own transaction" in str(exc.value)
    db.execute("ROLLBACK")
    assert count(db, "claim") == 0
    assert live(db, proposal.id).status == ProposalStatus.PENDING


def test_an_acceptance_that_fails_halfway_leaves_nothing_behind(db: sqlite3.Connection) -> None:
    """The evidence write and the claim write are one decision or neither (SPEC §4).

    The fault is injected at the SQL level with a trigger, so the rollback is proven through the
    real write path rather than a patched function.
    """
    world = World(db).build()
    proposal = world.suggestion()
    db.execute(
        "CREATE TRIGGER claim_refuses BEFORE INSERT ON claim "
        "BEGIN SELECT RAISE(ABORT, 'injected failure in the claim write'); END"
    )

    with pytest.raises(sqlite3.Error):
        accept(db, proposal.id, note="looks right", at=LATER)
    db.execute("DROP TRIGGER claim_refuses")

    assert count(db, "evidence") == 0
    assert count(db, "claim") == 0
    assert count(db, "claim_support") == 0
    assert live(db, proposal.id).status == ProposalStatus.PENDING
    assert live(db, proposal.id).result_claim_id is None
    assert audit(db, proposal.id) == [("ai_suggestion", "created")]


# ------------------------------------------------------------------ the decide() guard itself
#
# `review/queue.py` is the only caller that decides, and it always passes a claim id. The
# repository still has to refuse the shapes it was not given, because a decided proposal with no
# conclusion attached is exactly the silent half-write SPEC §6 rule 5 is there to prevent.


def test_accepting_without_naming_the_claim_is_refused(db: sqlite3.Connection) -> None:
    world = World(db).build()
    proposal = world.suggestion()

    with pytest.raises(RepositoryError, match="pass the claim id"):
        ProposalRepository(db, actor=ActorKind.USER).decide(
            proposal.id, status=ProposalStatus.ACCEPTED, note="looks right"
        )

    row = db.execute(
        "SELECT status, result_claim_id FROM proposed_evidence WHERE id = ?", (proposal.id,)
    ).fetchone()
    assert row["status"] == ProposalStatus.PENDING.value
    assert row["result_claim_id"] is None
    assert db.execute("SELECT count(*) FROM claim").fetchone()[0] == 0


def test_deciding_a_proposal_that_is_not_in_the_queue_says_so(db: sqlite3.Connection) -> None:
    """A typo in a proposal id must be a refusal, not a row nobody will ever read."""
    with pytest.raises(RecordNotFoundError, match="proposal"):
        ProposalRepository(db, actor=ActorKind.USER).decide(
            MISSING,
            status=ProposalStatus.REJECTED,
            note="wrong person",
        )

    assert db.execute("SELECT count(*) FROM proposed_evidence").fetchone()[0] == 0


def test_a_decided_proposal_cannot_be_decided_again(db: sqlite3.Connection) -> None:
    """SPEC §6 rule 4: a decision is not undone by changing one column. Re-deciding would leave
    the audit trail describing a conclusion that no longer matches the row."""
    world = World(db).build()
    proposal = world.suggestion()
    repo = ProposalRepository(db, actor=ActorKind.USER)

    repo.decide(proposal.id, status=ProposalStatus.REJECTED, note="wrong person")

    with pytest.raises(RepositoryError, match="a decision is made once"):
        repo.decide(proposal.id, status=ProposalStatus.REJECTED, note="changed my mind")

    row = db.execute(
        "SELECT status, decision_note, result_claim_id FROM proposed_evidence WHERE id = ?",
        (proposal.id,),
    ).fetchone()
    assert row["status"] == ProposalStatus.REJECTED.value
    assert row["decision_note"] == "wrong person"
    assert row["result_claim_id"] is None
    assert db.execute("SELECT count(*) FROM claim").fetchone()[0] == 0

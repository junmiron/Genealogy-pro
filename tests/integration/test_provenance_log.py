"""Append-only, hash-chained provenance log (Task 0.7).

The log is what makes a conclusion defensible years later, so three things are pinned here:

* every mutation leaves an entry, and a rolled-back mutation leaves none — the audit entry and the
  write commit or disappear together, which is why `append()` joins the caller's transaction;
* each entry links to its predecessor's hash, so a gap, a fork or a reordering breaks the chain;
* tampering is *detected*, not merely discouraged. The schema's triggers refuse UPDATE and DELETE,
  and `verify_chain` still recomputes everything because a database can arrive from a backup whose
  triggers were dropped, or from a tool that wrote around them.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import Person, utcnow
from genealogy_pro.domain.enums import ActorKind, ProvenanceAction
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.provenance_log import (
    GENESIS,
    ChainProblem,
    ChainReport,
    Mutation,
    append,
    entry_hash,
    tip_hash,
    verify_chain,
)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "provenance.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


def rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(conn.execute("SELECT * FROM provenance_log ORDER BY seq"))


def person_payload(name: str = "Xoan Munoz Carballa") -> Person:
    return Person(id=new_id(IdPrefix.PERSON), normalized_name=name)


def reasons_at(report: ChainReport, seq: int) -> list[str]:
    """Reasons reported for one sequence number, so a test can name the exact defect."""
    return [problem.reason for problem in report.problems if problem.seq == seq]


# ------------------------------------------------------------------ appending


def test_first_entry_links_to_genesis(conn: sqlite3.Connection) -> None:
    subject = person_payload()
    event = append(
        conn,
        Mutation(
            entity_id=subject.id,
            actor_kind=ActorKind.USER,
            action=ProvenanceAction.CREATED,
            after=subject,
        ),
    )

    stored = rows(conn)
    assert len(stored) == 1
    assert stored[0]["prev_link"] == GENESIS
    assert stored[0]["seq"] == 1
    assert event.id == stored[0]["id"]


def test_each_entry_links_to_the_hash_of_its_predecessor(conn: sqlite3.Connection) -> None:
    subject = person_payload().id
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.CREATED),
    )
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.SYSTEM, action=ProvenanceAction.UPDATED),
    )
    append(
        conn,
        Mutation(
            entity_id=subject,
            actor_kind=ActorKind.USER,
            action=ProvenanceAction.STATUS_CHANGED,
        ),
    )

    stored = rows(conn)
    links = [row["prev_link"] for row in stored]
    assert links == [GENESIS, entry_hash(stored[0]), entry_hash(stored[1])]


def test_the_first_entry_is_its_own_tip_and_then_moves(conn: sqlite3.Connection) -> None:
    assert tip_hash(conn) is None  # nothing recorded yet

    subject = person_payload().id
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.CREATED),
    )
    first_tip = tip_hash(conn)
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.UPDATED),
    )

    assert first_tip is not None
    assert tip_hash(conn) != first_tip


def test_payloads_and_their_hashes_are_written_together(conn: sqlite3.Connection) -> None:
    before = person_payload("Xoan Munoz")
    after = person_payload("Xoan Muñoz Carballa")
    append(
        conn,
        Mutation(
            entity_id=before.id,
            actor_kind=ActorKind.USER,
            action=ProvenanceAction.UPDATED,
            before=before,
            after=after,
            reason="paternal surname restored from the baptism entry",
        ),
    )

    stored = rows(conn)[0]
    assert stored["before_json"] and stored["after_json"]
    assert "Carballa" in str(stored["after_json"])
    assert stored["before_hash"] != stored["after_hash"]


def test_creation_has_no_before_state(conn: sqlite3.Connection) -> None:
    """NULL means there was nothing before — distinct from an empty payload."""
    subject = person_payload()
    append(
        conn,
        Mutation(
            entity_id=subject.id,
            actor_kind=ActorKind.USER,
            action=ProvenanceAction.CREATED,
            after=subject,
        ),
    )

    stored = rows(conn)[0]
    assert stored["before_json"] is None
    assert stored["before_hash"] is None


def test_the_actor_kind_distinguishes_a_human_from_an_ai_suggestion(
    conn: sqlite3.Connection,
) -> None:
    """SPEC §4 keeps machine suggestions off the conclusion path; the log must show who acted."""
    append(
        conn,
        Mutation(
            entity_id=person_payload().id,
            actor_kind=ActorKind.AI_SUGGESTION,
            action=ProvenanceAction.CREATED,
            reason="extracted from a transcription",
        ),
    )

    assert rows(conn)[0]["actor_kind"] == "ai_suggestion"


def test_reason_defaults_to_empty_text_not_null(conn: sqlite3.Connection) -> None:
    append(
        conn,
        Mutation(
            entity_id=person_payload().id,
            actor_kind=ActorKind.SYSTEM,
            action=ProvenanceAction.CREATED,
        ),
    )

    assert rows(conn)[0]["reason"] == ""


def test_a_supplied_timestamp_is_stored_verbatim(conn: sqlite3.Connection) -> None:
    moment = utcnow()
    append(
        conn,
        Mutation(
            entity_id=person_payload().id,
            actor_kind=ActorKind.USER,
            action=ProvenanceAction.CREATED,
        ),
        at=moment,
    )

    assert rows(conn)[0]["at"] == moment.isoformat()


def test_a_mutation_about_nothing_is_refused() -> None:
    """An entry with no subject cannot be traced back to anything; it must not reach the log."""
    for blank in ("", "   "):
        with pytest.raises(ValueError, match="entity_id"):
            Mutation(
                entity_id=blank,
                actor_kind=ActorKind.USER,
                action=ProvenanceAction.CREATED,
            )


# ------------------------------------------------------------------ transaction coupling


def test_a_rolled_back_write_leaves_no_audit_entry(conn: sqlite3.Connection) -> None:
    """The audit trail and the mutation are one unit; half of it must not be able to exist."""
    subject = person_payload()
    conn.execute("BEGIN IMMEDIATE")
    append(
        conn,
        Mutation(
            entity_id=subject.id,
            actor_kind=ActorKind.USER,
            action=ProvenanceAction.CREATED,
            after=subject,
        ),
    )
    conn.execute("ROLLBACK")

    assert rows(conn) == []


def test_an_append_that_fails_halfway_leaves_nothing_behind(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fault between taking the write lock and inserting must not leave a half-written entry."""

    def io_fault(_: sqlite3.Connection) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr("genealogy_pro.storage.provenance_log.tip_hash", io_fault)

    with pytest.raises(sqlite3.OperationalError, match="disk I/O"):
        append(
            conn,
            Mutation(
                entity_id=person_payload().id,
                actor_kind=ActorKind.USER,
                action=ProvenanceAction.CREATED,
            ),
        )

    assert rows(conn) == []
    assert conn.in_transaction is False  # the rollback released the write lock, it did not hang on


def test_the_log_still_works_after_a_failed_append(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One bad append must not wedge the database or fork the chain for everything written after."""
    subject = person_payload().id
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.CREATED),
    )

    def io_fault(_: sqlite3.Connection) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr("genealogy_pro.storage.provenance_log.tip_hash", io_fault)
    with pytest.raises(sqlite3.OperationalError):
        append(
            conn,
            Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.UPDATED),
        )
    monkeypatch.undo()

    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.SYSTEM, action=ProvenanceAction.UPDATED),
    )

    assert verify_chain(conn).ok is True
    assert [row["action"] for row in rows(conn)] == ["created", "updated"]


def test_appending_joins_a_transaction_already_open_by_the_caller(conn: sqlite3.Connection) -> None:
    """Repositories wrap several writes plus one audit entry; a nested BEGIN would crash."""
    subject = person_payload().id
    conn.execute("BEGIN IMMEDIATE")
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.CREATED),
    )
    assert conn.in_transaction is True
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.UPDATED),
    )
    conn.execute("COMMIT")

    assert [row["action"] for row in rows(conn)] == ["created", "updated"]


# ------------------------------------------------------------------ verification


def test_a_fresh_log_verifies_cleanly(conn: sqlite3.Connection) -> None:
    subject = person_payload().id
    for action in (ProvenanceAction.CREATED, ProvenanceAction.UPDATED):
        append(
            conn,
            Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=action),
        )

    report = verify_chain(conn)
    assert report.ok is True
    assert report.entries == 2


def test_an_empty_log_is_valid_vacuously(conn: sqlite3.Connection) -> None:
    report = verify_chain(conn)
    assert report.ok is True
    assert report.entries == 0


def insert_raw(
    conn: sqlite3.Connection,
    *,
    prev_link: str,
    before_hash: str | None = None,
    after_hash: str | None = None,
    after_json: str | None = None,
) -> int:
    """Write an entry directly — how a corrupted restore or a trigger-less tool would."""
    conn.execute(
        "INSERT INTO provenance_log (id, at, actor_kind, action, entity_id, reason,"
        " before_hash, after_hash, after_json, prev_link) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            new_id(IdPrefix.PROVENANCE_EVENT),
            utcnow().isoformat(),
            "user",
            "updated",
            new_id(IdPrefix.PERSON),
            "",
            before_hash,
            after_hash,
            after_json,
            prev_link,
        ),
    )
    conn.commit()
    return int(rows(conn)[-1]["seq"])


def test_a_forked_entry_is_detected(conn: sqlite3.Connection) -> None:
    """An entry claiming genesis as its parent while others exist means a lost or grafted link."""
    subject = person_payload().id
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.CREATED),
    )
    broken_seq = insert_raw(conn, prev_link=GENESIS)

    report = verify_chain(conn)
    assert report.ok is False
    assert report.problems[0].seq == broken_seq
    assert "link" in report.problems[0].reason.lower()


def test_a_missing_first_entry_is_detected(conn: sqlite3.Connection) -> None:
    """History that does not start at genesis had entries removed from its front."""
    insert_raw(conn, prev_link="some-older-hash")

    report = verify_chain(conn)
    assert report.ok is False
    assert "genesis" in report.problems[0].reason.lower()


def test_a_payload_that_no_longer_matches_its_hash_is_detected(conn: sqlite3.Connection) -> None:
    """The classic edit: change the text, leave the hash column alone."""
    broken_seq = insert_raw(
        conn, prev_link=GENESIS, after_hash="0" * 64, after_json='{"normalized_name": "altered"}'
    )

    report = verify_chain(conn)
    assert report.ok is False
    assert report.problems[0].seq == broken_seq
    assert "hash" in reasons_at(report, broken_seq)[0].lower()


def test_a_hash_recorded_without_its_payload_is_detected(conn: sqlite3.Connection) -> None:
    """A restore that kept the columns but lost the JSON cannot claim to be verifiable."""
    broken_seq = insert_raw(conn, prev_link=GENESIS, before_hash="0" * 64)

    report = verify_chain(conn)
    assert report.ok is False
    assert reasons_at(report, broken_seq) == ["before hash recorded with no payload to check"]


def test_a_payload_recorded_without_its_hash_is_detected(conn: sqlite3.Connection) -> None:
    """A payload nobody hashed is a state no future audit can confirm."""
    broken_seq = insert_raw(
        conn, prev_link=GENESIS, after_json='{"normalized_name": "unhashed state"}'
    )

    report = verify_chain(conn)
    assert report.ok is False
    assert reasons_at(report, broken_seq) == ["after payload recorded without its hash"]


def test_verification_reports_every_break_not_only_the_first(conn: sqlite3.Connection) -> None:
    subject = person_payload().id
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.CREATED),
    )
    first_bad = insert_raw(conn, prev_link=GENESIS)
    second_bad = insert_raw(conn, prev_link=GENESIS)

    report = verify_chain(conn)
    assert [problem.seq for problem in report.problems] == [first_bad, second_bad]


def test_a_clean_log_stays_valid_after_more_appends(conn: sqlite3.Connection) -> None:
    subject = person_payload().id
    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.CREATED),
    )
    assert verify_chain(conn).ok is True

    append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.SYSTEM, action=ProvenanceAction.UPDATED),
    )
    assert verify_chain(conn).ok is True


# ------------------------------------------------------------------ immutability contract


def test_history_cannot_be_rewritten_or_removed(conn: sqlite3.Connection) -> None:
    """Enforced by trigger in 0001; asserted here because the log's whole value depends on it."""
    subject = person_payload().id
    event = append(
        conn,
        Mutation(entity_id=subject, actor_kind=ActorKind.USER, action=ProvenanceAction.CREATED),
    )

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE provenance_log SET action = 'created' WHERE id = ?", (event.id,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM provenance_log WHERE id = ?", (event.id,))


def test_a_chain_problem_carries_its_location() -> None:
    """Reports are read by humans through the CLI; each needs a seq and a reason."""
    problem = ChainProblem(seq=7, reason="broken link")
    assert (problem.seq, problem.reason) == (7, "broken link")


def test_a_failed_append_in_someone_elses_transaction_is_left_to_its_owner(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`append` only rolls back a transaction it opened itself.

    When a repository is already mid-write, the failure belongs to that repository's unit of work:
    silently rolling back here would discard a researcher's edit that the caller still intends to
    undo deliberately.
    """

    def io_fault(_: sqlite3.Connection) -> str:
        raise sqlite3.OperationalError("injected fault at the chain tip")

    monkeypatch.setattr("genealogy_pro.storage.provenance_log.tip_hash", io_fault)

    conn.execute("BEGIN")
    conn.execute(
        "INSERT INTO person (id, normalized_name, living, created_at) VALUES (?, ?, ?, ?)",
        (person_payload().id, "Otero, Aurora", "unknown", utcnow().isoformat()),
    )

    with pytest.raises(sqlite3.OperationalError, match="chain tip"):
        append(
            conn,
            Mutation(
                entity_id=person_payload().id,
                actor_kind=ActorKind.USER,
                action=ProvenanceAction.CREATED,
            ),
        )

    assert conn.in_transaction  # the owner is still inside its own transaction
    conn.execute("ROLLBACK")
    assert conn.execute("SELECT count(*) FROM person").fetchone()[0] == 0
    assert rows(conn) == []

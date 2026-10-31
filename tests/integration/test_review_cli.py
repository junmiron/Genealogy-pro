"""The review commands on the CLI (Task 1.12; SPEC §1).

SPEC §1 says every capability must work with no UI at all, so the queue is not a screen feature:
`gpro review queue|accept|reject` is the same door the API uses. These tests run the real parser and
the real handlers against a real database and check what was printed *and* what ended up in the
rows, because a CLI that prints a reassuring line while writing nothing is exactly the failure this
project is built to prevent.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.cli import main
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_USAGE_ERROR
from genealogy_pro.domain.entities import Person, ProposedEvidence, Provider, Source
from genealogy_pro.domain.enums import ActorKind, ClaimType, ProviderKind, SourceTier
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    PersonRepository,
    ProposalRepository,
    ProviderRepository,
    SourceRepository,
)

STAMP = datetime(2026, 10, 31, 9, 0, tzinfo=UTC)
LATER = datetime(2026, 10, 31, 12, 0, tzinfo=UTC)
TRANSCRIPT = "nació el 3 de enero de 1884"
CITATION = "Acta de bautismo 3-1-1884, parroquia de Cambados"


class World:
    """A database with a person, a source and two pending suggestions."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.person_id = new_id(IdPrefix.PERSON)
        self.source_id = new_id(IdPrefix.SOURCE)
        self.high = ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=self.source_id,
            subject_person_id=self.person_id,
            claim_type=ClaimType.BIRTH.value,
            extracted_text=TRANSCRIPT,
            model_id="qwen2.5-7b-instruct",
            prompt_hash="a" * 64,
            value="3 January 1884",
            event_date="1884-01-03",
            confidence=92,
            created_at=STAMP,
        )
        self.low = ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=self.source_id,
            subject_person_id=self.person_id,
            claim_type=ClaimType.RESIDENCE.value,
            extracted_text="vecina de Cambados",
            model_id="qwen2.5-7b-instruct",
            prompt_hash="b" * 64,
            value="Cambados",
            event_date="1891",
            confidence=48,
            created_at=datetime(2026, 10, 31, 9, 30, tzinfo=UTC),
        )

        with connect(self.db_path) as conn:
            PersonRepository(conn).create(
                Person(
                    id=self.person_id,
                    normalized_name="nunez, aurora",
                    given_name="Aurora",
                    surname="Núñez",
                ),
                at=STAMP,
            )
            provider = Provider(
                id=new_id(IdPrefix.PROVIDER), name="Cambados", kind=ProviderKind.RECORDS
            )
            ProviderRepository(conn).create(provider, at=STAMP)
            SourceRepository(conn).create(
                Source(
                    id=self.source_id,
                    provider_id=provider.id,
                    title="Baptism register",
                    citation=CITATION,
                    retrieved_at=STAMP,
                    tier=SourceTier.PRIMARY,
                ),
                at=STAMP,
            )
            proposals = ProposalRepository(conn, actor=ActorKind.AI_SUGGESTION)
            proposals.record(self.high, at=STAMP)
            proposals.record(self.low, at=LATER)


@pytest.fixture
def world(tmp_path: Path) -> World:
    db = tmp_path / "genealogy.db"
    init_database(db)
    return World(db)


def run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str]:
    """Run the real CLI and return its exit code plus everything it printed.

    argparse exits by raising SystemExit, which is how a usage error reaches the shell; catching it
    here means the test asserts on the message the researcher actually sees instead of on a
    traceback.
    """
    try:
        code = main(argv)
    except SystemExit as exc:  # argparse usage error: the code it exits with is the code we check
        code = EXIT_USAGE_ERROR if exc.code is None else int(exc.code)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def live(conn: sqlite3.Connection, table: str, entity_id: str) -> dict | None:
    row = conn.execute(
        f"SELECT * FROM {table} WHERE id = ? AND tombstoned_at IS NULL", (entity_id,)
    ).fetchone()
    return dict(row) if row is not None else None


def test_queue_lists_every_pending_suggestion(world: World, capsys) -> None:
    code, output = run(capsys, ["review", "queue", "--db", str(world.db_path)])

    assert code == 0
    assert "2 pending suggestion(s)" in output
    assert "Aurora Núñez" in output
    assert TRANSCRIPT in output
    assert CITATION in output
    # A pending suggestion's number is the model's certainty about its transcription, never a
    # proof percentage (SPEC §4) — so it must not read as "92% true".
    assert "fairly sure of the reading" in output
    assert "barely legible reading" in output
    assert "%" not in output


def test_queue_says_so_when_there_is_nothing_to_review(world: World, capsys) -> None:
    code, output = run(
        capsys,
        ["review", "reject", world.high.id, "--note", "wrong person", "--db", str(world.db_path)],
    )
    assert code == 0
    assert "rejected" in output

    code, output = run(
        capsys, ["review", "queue", "--db", str(world.db_path), "--person", world.person_id]
    )
    assert code == 0
    assert "1 pending suggestion(s)" in output
    assert world.high.id not in output


def test_cli_accept_writes_evidence_and_a_hypothesis_claim(world: World, capsys) -> None:
    code, output = run(
        capsys,
        [
            "review",
            "accept",
            world.high.id,
            "--note",
            "read the page myself",
            "--db",
            str(world.db_path),
        ],
    )
    assert code == 0
    assert "accepted" in output

    with connect(world.db_path) as check:
        row = live(check, "proposed_evidence", world.high.id)
        assert row["status"] == "accepted"
        assert row["decision_note"] == "read the page myself"
        claim_id = row["result_claim_id"]
        assert claim_id is not None
        assert live(check, "claim", claim_id)["status"] == "HYPOTHESIS"
        assert live(check, "claim", claim_id)["event_date"] == "1884-01-03"
        assert check.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == 1


def test_cli_accept_with_a_correction_endorses_the_corrected_date(world: World, capsys) -> None:
    code, _ = run(
        capsys,
        [
            "review",
            "accept",
            world.high.id,
            "--note",
            "the register says 5 January",
            "--date",
            "1884-01-05",
            "--db",
            str(world.db_path),
        ],
    )
    assert code == 0

    with connect(world.db_path) as check:
        proposal = live(check, "proposed_evidence", world.high.id)
        claim = live(check, "claim", proposal["result_claim_id"])
        assert claim["event_date"] == "1884-01-05"
        assert check.execute("SELECT extracted_text FROM evidence").fetchone()[0] == TRANSCRIPT


def test_reject_needs_a_reason_and_writes_nothing(world: World, capsys) -> None:
    # `--note` is required by argparse, so the missing-reason case is the empty string.
    code, output = run(
        capsys, ["review", "reject", world.low.id, "--note", "   ", "--db", str(world.db_path)]
    )
    assert code == EXIT_FAILURE
    assert "needs a reason" in output

    with connect(world.db_path) as check:
        assert live(check, "proposed_evidence", world.low.id)["status"] == "pending"
        assert check.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == 0
        assert check.execute("SELECT COUNT(*) FROM claim").fetchone()[0] == 0


def test_deciding_twice_is_refused_by_the_cli(world: World, capsys) -> None:
    run(
        capsys,
        [
            "review",
            "reject",
            world.low.id,
            "--note",
            "duplicate of a manual capture",
            "--db",
            str(world.db_path),
        ],
    )

    code, output = run(
        capsys,
        ["review", "accept", world.low.id, "--note", "changed my mind", "--db", str(world.db_path)],
    )
    assert code == EXIT_FAILURE
    assert "already rejected" in output

    with connect(world.db_path) as check:
        assert check.execute("SELECT COUNT(*) FROM claim").fetchone()[0] == 0


def test_lineage_suggestions_cannot_be_accepted_through_the_queue(world: World, capsys) -> None:
    """SPEC §6 rule 3 blocks a machine from creating lineage edges, so the queue refuses the
    accept rather than handing a `PARENT_OF` guess to the gate."""
    with connect(world.db_path) as conn:
        lineage = ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=world.source_id,
            subject_person_id=world.person_id,
            claim_type=ClaimType.PARENT_CHILD.value,
            extracted_text="su padre era Jacinto Núñez",
            model_id="qwen2.5-7b-instruct",
            prompt_hash="c" * 64,
            value="Jacinto Núñez",
            created_at=STAMP,
        )
        ProposalRepository(conn, actor=ActorKind.AI_SUGGESTION).record(lineage, at=STAMP)

    code, output = run(
        capsys,
        ["review", "accept", lineage.id, "--note", "looks right", "--db", str(world.db_path)],
    )
    assert code == EXIT_FAILURE
    assert "cannot be accepted as a fact" in output

    with connect(world.db_path) as check:
        assert live(check, "proposed_evidence", lineage.id)["status"] == "pending"
        assert check.execute("SELECT COUNT(*) FROM claim_role").fetchone()[0] == 0
        assert check.execute("SELECT COUNT(*) FROM claim").fetchone()[0] == 0


def test_review_queue_survives_a_reopen_of_the_database(world: World, capsys) -> None:
    """The queue is a database state, not a session state: reopening must show the same work."""
    code, first = run(capsys, ["review", "queue", "--db", str(world.db_path)])
    code, second = run(capsys, ["review", "queue", "--db", str(world.db_path)])
    assert code == 0
    assert first == second


# ---------------------------------------------------------------- failure paths


def test_accept_and_reject_on_a_missing_database_refuse_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No traceback and no half-written decision: the CLI names the missing file and exits."""
    missing = str(tmp_path / "nothing.db")
    for action in ("accept", "reject"):
        code = main(["review", action, "PRS-1", "--note", "whatever", "--db", missing])
        assert code == EXIT_FAILURE
    err = capsys.readouterr().err
    assert err.count("no database") == 2
    assert "Traceback" not in err


def test_review_queue_on_a_file_that_is_not_a_database_refuse_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A stray file named *.db is not a database; the error says so instead of crashing."""
    decoy = tmp_path / "genealogy.db"
    decoy.write_text("this is not sqlite", encoding="utf-8")

    code = main(["review", "queue", "--db", str(decoy)])
    assert code == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "cannot open" in err
    assert "Traceback" not in err


def test_the_queue_names_a_suggestion_it_cannot_judge(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Unreviewable work is reported as a problem, not dumped as a stack trace."""
    with connect(world.db_path) as conn:
        conn.execute(
            "UPDATE source SET tombstoned_at = ? WHERE id = ?",
            (STAMP.isoformat(), world.source_id),
        )

    code = main(["review", "queue", "--db", str(world.db_path)])
    assert code == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "review queue:" in err
    assert "retired" in err
    assert "Traceback" not in err


@pytest.mark.parametrize(
    ("confidence", "words"),
    [
        (97, "very sure of the reading"),
        (72, "unsure of the reading"),
        (None, "no confidence reported"),
    ],
)
def test_a_model_reading_is_described_in_words_never_as_a_probability(
    world: World,
    capsys: pytest.CaptureFixture[str],
    confidence: int | None,
    words: str,
) -> None:
    """SPEC §4 ties confidence bands to the proof gate. A pending suggestion has no gate yet, so
    the CLI must not print a bare percentage that a researcher could read as "97% true"."""
    extra = ProposedEvidence(
        id=new_id(IdPrefix.PROPOSAL),
        source_id=world.source_id,
        subject_person_id=world.person_id,
        claim_type=ClaimType.RESIDENCE.value,
        extracted_text="vecina en la calle Corrientes",
        model_id="qwen2.5-7b-instruct",
        prompt_hash="c" * 64,
        value="Buenos Aires",
        event_date="1891",
        confidence=confidence,
        created_at=STAMP,
    )
    with connect(world.db_path) as conn:
        ProposalRepository(conn, actor=ActorKind.AI_SUGGESTION).record(extra, at=STAMP)

    code, output = run(capsys, ["review", "queue", "--db", str(world.db_path)])

    assert code == 0
    assert words in output
    assert "%" not in output

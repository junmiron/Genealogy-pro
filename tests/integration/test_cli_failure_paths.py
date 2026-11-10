"""The branches that only fire when something is wrong (Task 1.23, SPEC §11 contract row).

SPEC §11 says an `except` is only real if a test drives it. Most of these are the CLI's
"the file you gave me is not a database" paths — the failure a researcher actually produces
(a typo in `--db`, a path that points at a folder, a pack directory deleted after it was set).
A defensive branch that no test reaches is code that has never run, and the repo's coverage
gate cannot tell the difference between a guard that works and a guard that is wrong.

The rollback tests here are the important ones: SPEC §12's atomicity claim ("a transaction
fails whole") is only true if the failure is injected in the middle of the write, not before
it.
"""

from __future__ import annotations

import io
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from genealogy_pro.ai.strata import _solid_pixel_png
from genealogy_pro.ai.transcription import Segment, TranscriptionAnswer
from genealogy_pro.app import transcribe_commands
from genealogy_pro.app.cli import EXIT_FAILURE, ensure_stream_utf8, main
from genealogy_pro.capture import evidence as evidence_module
from genealogy_pro.capture.evidence import EvidenceOptions, add_evidence
from genealogy_pro.capture.media import CaptureOptions, add_file
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ActorKind, ClaimType, SourceTier
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.packs.registry import DEFAULT_PACKS_DIR
from genealogy_pro.review.intake import IntakeReport
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository, ProposalRepository


def junk_database(tmp_path: Path) -> Path:
    """A file named `.db` that is not a SQLite database at all."""
    path = tmp_path / "notes.db"
    path.write_text("Vilniaus, 1905: a shopping list, not a database\n", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "argv",
    [
        ["coverage", "--db", "PLACEHOLDER"],
        ["pack", "clear", "--db", "PLACEHOLDER"],
        ["db", "backup", "--db", "PLACEHOLDER"],
        ["capture", "media", "PLACEHOLDER", "--db", "PLACEHOLDER"],
        [
            "capture",
            "evidence",
            "--db",
            "PLACEHOLDER",
            "--person",
            "PER-00000000-0000-7000-8000-000000000000",
            "--type",
            "birth",
            "--extract",
            "born 1884",
            "--citation",
            "register entry 212",
            "--title",
            "Baptism record",
        ],
        ["ai", "draft", "CLM-00000000-0000-7000-8000-000000000001", "--db", "PLACEHOLDER"],
    ],
)
def test_a_file_that_is_not_a_database_is_refused_with_a_named_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    """No traceback, no silent success: exit 4 and the offending path, for every command."""
    bad = junk_database(tmp_path)
    code = main([item.replace("PLACEHOLDER", str(bad)) for item in argv])
    captured = capsys.readouterr()

    assert code == EXIT_FAILURE
    assert "cannot open" in captured.err, captured.err
    assert str(bad) in captured.err
    assert "Traceback" not in captured.err


def test_db_init_on_a_directory_is_refused_not_crashed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--db` pointed at a folder: SQLite cannot open it, and the CLI says so."""
    directory = tmp_path / "data.db"
    directory.mkdir()

    code = main(["db", "init", "--db", str(directory)])

    assert code == EXIT_FAILURE
    assert "gpro db init:" in capsys.readouterr().err


def test_a_missing_person_is_refused_by_capture_evidence(tmp_path: Path) -> None:
    """SPEC §6 rule 2: a fact has to attach to somebody who exists in the tree."""
    path = tmp_path / "genealogy.db"
    init_database(path)

    code = main(
        [
            "capture",
            "evidence",
            "--db",
            str(path),
            "--person",
            new_id(IdPrefix.PERSON),
            "--type",
            "birth",
            "--extract",
            "born 1884",
            "--citation",
            "Parish register, entry 212",
            "--title",
            "Acta de bautismo, Cambados, 1884",
            "--tier",
            "1",
        ]
    )

    assert code == EXIT_FAILURE


def test_a_pack_deleted_after_it_was_set_reports_the_gap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The database still names a pack that is no longer on disk: it says so instead of guessing."""
    path = tmp_path / "genealogy.db"
    init_database(path)
    packs = tmp_path / "packs"
    shutil.copytree(DEFAULT_PACKS_DIR, packs)

    assert main(["pack", "set", "es-ES.galicia", "--db", str(path), "--packs-dir", str(packs)]) == 0
    shutil.rmtree(packs / "es-ES")

    code = main(["pack", "list", "--db", str(path), "--packs-dir", str(packs)])

    assert code == EXIT_FAILURE
    assert "gpro pack:" in capsys.readouterr().err


def test_a_missing_table_makes_the_coverage_read_fail_loudly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Opening succeeds and the query still fails: that is a report, not a traceback."""
    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    conn.execute("DROP TABLE source")
    conn.close()

    code = main(["coverage", "--db", str(path)])

    assert code == EXIT_FAILURE
    assert "the read failed" in capsys.readouterr().err


def test_a_transcript_that_cannot_be_queued_leaves_no_half_written_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SPEC §12 atomicity, driven from the middle of the write.

    The transcript rows are inserted first and the queue is opened second, where it fails. A
    corridor that commits the transcript and loses the proposals leaves a page in the database
    that no reviewer can ever reach.
    """

    class LockedQueue(ProposalRepository):
        def __init__(self, conn: sqlite3.Connection, actor: ActorKind) -> None:
            raise sqlite3.OperationalError("the review queue is locked")

    monkeypatch.setattr(transcribe_commands, "ProposalRepository", LockedQueue)

    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    image = tmp_path / "page.png"
    image.write_bytes(_solid_pixel_png(120, 90, 60))
    captured = add_file(conn, image, tmp_path / "media", CaptureOptions(mime="image/png"))
    answer = TranscriptionAnswer(
        segments=(Segment(text="bautizado Jacobo", confidence=0.91),),
        model="q2_0",
        prompt_hash="0" * 64,
        raw="{}",
    )

    with pytest.raises(sqlite3.OperationalError):
        transcribe_commands._write_corridor(
            conn, captured=captured, answer=answer, intake=IntakeReport(proposals=(), skipped=())
        )

    remaining = conn.execute("SELECT COUNT(*) FROM transcript_segment").fetchone()[0]
    conn.close()
    assert remaining == 0, "the rollback must undo the segments written before the failure"


def test_evidence_whose_score_cannot_be_written_is_not_written_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A conclusion and its number are one unit: SPEC §5 forbids a claim the tree cannot band."""

    def broken_rescore(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("scoring unavailable")

    monkeypatch.setattr(evidence_module, "rescore_claim", broken_rescore)

    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    person = Person(id=new_id(IdPrefix.PERSON), normalized_name="outeiral, jacobo")
    PersonRepository(conn, ActorKind.USER).create(person, reason="fixture")

    with pytest.raises(RuntimeError):
        add_evidence(
            conn,
            EvidenceOptions(
                person_id=person.id,
                claim_type=ClaimType.BIRTH,
                value="1884",
                citation="Parish register, entry 212",
                title="Acta de bautismo, Cambados, 1884",
                extracted_text="born 1884",
                tier=SourceTier.PRIMARY,
            ),
        )

    claims = conn.execute("SELECT COUNT(*) FROM claim").fetchone()[0]
    conn.close()
    assert claims == 0, "the transaction rolled back, so no conclusion exists"


def test_a_backup_that_cannot_be_written_names_the_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--out` already occupied by a file: the backup refuses, it does not overwrite.

    A researcher who points `--out` at the previous backup's name must not lose the old one.
    """
    path = tmp_path / "genealogy.db"
    init_database(path)
    blocker = tmp_path / "previous.tar.gz"
    blocker.write_text("an old archive", encoding="utf-8")

    code = main(["db", "backup", "--db", str(path), "--out", str(blocker)])

    assert code == EXIT_FAILURE
    assert "gpro db backup:" in capsys.readouterr().err
    assert blocker.read_text(encoding="utf-8") == "an old archive", "the refusal wrote nothing"


def test_clearing_a_pack_from_a_database_missing_its_bookkeeping_reports_the_gap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The file opens and the query still fails: SPEC 11 says that is a message, not a crash."""
    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    conn.execute("DROP TABLE meta")
    conn.close()

    code = main(["pack", "clear", "--db", str(path)])

    assert code == EXIT_FAILURE
    assert "gpro pack clear:" in capsys.readouterr().err


def test_stdout_reconfigured_for_utf8_does_not_report_success_when_it_cannot_be(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The guard's own failure path: a stream that refuses reconfiguration is handled, not fatal.

    `io.TextIOWrapper` on a closed buffer raises, and the CLI still has to print in UTF-8 or say
    plainly that it could not. A traceback here would kill every command on a Windows console
    that hands the process something unusual.
    """
    closed = io.TextIOWrapper(io.BytesIO(b""))
    closed.close()

    assert ensure_stream_utf8(closed) is False

"""`gpro chain <claim-id>`: the reasoning path without a browser (Task 1.14; SPEC §1, §5, §14).

SPEC §1 says the tool works with no UI, so the chain is not a screen feature. These tests run the
real parser against a real database and check the three things this command must never do: print a
percentage, state "not proven" without saying which condition failed, or present a chain with a leg
missing as if the leg were there.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from genealogy_pro.app.cli import main
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.domain.entities import Claim
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, SourceTier
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import ClaimRepository
from tests.integration.test_chain_read import (
    _extract,
    _person,
    _provider,
    _record,
    build_conclusion,
)


def run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str]:
    try:
        code = main(argv)
    except SystemExit as exc:  # argparse usage errors raise; their code is the code
        code = 2 if exc.code is None else int(exc.code)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


@pytest.fixture
def seeded(tmp_path: Path) -> tuple[str, Path]:
    """A family with every chain leg attached, on a database the CLI can open by path."""
    db_path = tmp_path / "chain.db"
    init_database(db_path)
    conn = connect(db_path)
    claim_id = build_conclusion(conn).claim_id
    conn.close()
    return claim_id, db_path


def test_the_chain_command_prints_the_verdict_before_any_of_the_legs(seeded, capsys) -> None:
    claim_id, db_path = seeded

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    lines = output.splitlines()
    verdict_line = next(line for line in lines if "verdict:" in line)
    assert verdict_line.strip() == "verdict: proven"
    assert lines.index(verdict_line) < lines.index("witnesses: 2 extracts from 2 sources")
    assert "gate: every SPEC §5 condition passes" in output
    assert "legs missing: none" in output


def test_every_leg_the_researcher_asked_for_appears_in_the_output(seeded, capsys) -> None:
    claim_id, db_path = seeded

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert '"Aurora, fillo de Jacinto Outeiro"' in output
    assert "Parish register of Santiago, folio 12, entry 84" in output
    assert "repository: Archivo Diocesano de Santiago" in output
    assert "record date: 1884" in output
    assert "transcription 1 (97):" in output
    assert "transcription 2 (41):" in output
    assert "born 1884" in output and "year not stated" in output
    assert "source quality: 30 of 30 points" in output
    assert "consistency: 11 of 15 points" in output
    assert "reasoning path:" in output


def test_no_line_of_the_chain_output_is_a_percentage(seeded, capsys) -> None:
    claim_id, db_path = seeded

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "%" not in output
    assert "96 of 100 points" in output  # points against the pack's budget, not a probability


def test_a_chain_with_no_scan_says_the_leg_is_missing_but_keeps_the_verdict(seeded, capsys) -> None:
    claim_id, db_path = seeded
    conn = connect(db_path)
    conn.execute(
        "UPDATE media_object SET tombstoned_at = '2026-10-31T00:00:00' WHERE id IN"
        " (SELECT id FROM media_object)"
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "verdict: proven" in output
    assert "legs the chain does not have:" in output
    assert "no scan, photograph or pdf attached to this conclusion" in output


def test_a_conclusion_that_fails_the_gate_names_every_condition_that_failed(
    tmp_path: Path, capsys
) -> None:
    db_path = tmp_path / "gap.db"
    init_database(db_path)
    conn = connect(db_path)
    claim_id = build_conclusion(conn).claim_id
    conn.execute(
        "UPDATE evidence SET tombstoned_at = '2026-10-31T00:00:00'"
        " WHERE id = (SELECT id FROM evidence ORDER BY id LIMIT 1)"
    )
    conn.execute(
        "UPDATE claim_support SET removed_at = '2026-10-31T00:00:00' WHERE claim_id = ?",
        (claim_id,),
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "verdict: not proven" in output
    assert "gate conditions that failed (SPEC §5):" in output
    assert "no extract is quoted for this conclusion" in output


def test_a_withdrawn_conclusion_reads_as_withdrawn_and_not_as_proof(seeded, capsys) -> None:
    claim_id, db_path = seeded
    conn = connect(db_path)
    ClaimRepository(conn).change_status(
        claim_id, ClaimStatus.REJECTED, reason="decided against on review"
    )
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "verdict: withdrawn -- decided against, and kept on the record" in output
    assert "status: rejected" in output


def test_an_unknown_conclusion_exits_with_a_readable_line_not_a_traceback(capsys) -> None:
    code, output = run(
        capsys,
        ["chain", "CLM-00000000-0000-7000-8000-000000000000", "--db", "does-not-exist.db"],
    )

    assert code == EXIT_FAILURE
    assert "no database at" in output
    assert "Traceback" not in output


def test_a_claim_id_that_is_not_in_the_database_reports_no_chain(seeded, capsys) -> None:
    _, db_path = seeded

    code, output = run(
        capsys, ["chain", "CLM-00000000-0000-7000-8000-000000000000", "--db", str(db_path)]
    )

    assert code == EXIT_FAILURE
    assert "no live conclusion" in output
    assert "Traceback" not in output


def test_a_claim_with_no_legs_at_all_says_so_in_every_section(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "bare.db"
    init_database(db_path)
    conn = connect(db_path)
    provider = _provider(conn, "FamilySearch")
    source = _record(conn, provider, "A single index entry", SourceTier.USER_GENERATED_TREE)
    child = _person(conn, "Outeiro, Aurora")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(conn).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=ClaimStatus.HYPOTHESIS,
        ),
        [_extract(conn, source, "Aurora, daughter of Jacinto")],
        reason="one thin record",
    )
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "verdict: not proven" in output
    assert "conflicts: none recorded" in output
    assert "calculation: no components stored, so the total has no parts to show" in output
    assert "no scan, photograph or pdf attached to this conclusion" in output
    assert "no extract is quoted" not in output


def test_a_broken_audit_trail_is_printed_as_broken_not_as_a_missing_leg(seeded, capsys) -> None:
    claim_id, db_path = seeded
    conn = connect(db_path)
    conn.execute(
        "INSERT INTO provenance_log (id, at, actor_kind, action, entity_id, reason, prev_link)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "evt-grafted",
            "2026-10-31T00:00:00+00:00",
            "user",
            "updated",
            claim_id,
            "grafted",
            "0" * 64,
        ),
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "audit trail: BROKEN" in output
    assert "does not link to the one before it" in output
    # A cut link is a separate question from the gate (SPEC §4 vs §5): the verdict stays put.
    assert "verdict: proven" in output


def test_the_chain_reports_the_conflicts_and_transcriptions_it_found(seeded, capsys) -> None:
    claim_id, db_path = seeded

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "conflicts: 1" in output
    assert "minor, open on field birth_year" in output
    assert 'side 1: "born 1884"' in output
    assert 'side 2: "year not stated"' in output
    assert "media: 1 object(s)" in output
    assert "scan of the register page" in output
    assert 'transcription 2 (41): "[illegible line]"' in output
    assert "source quality: 30 of 30 points" in output


def test_a_citation_quality_assertion_and_an_analysis_note_are_printed(seeded, capsys) -> None:
    claim_id, db_path = seeded
    conn = connect(db_path)
    conn.execute(
        "UPDATE claim_support SET quality = 3,"
        " analysis_note = 'cross-checked with the bishop index'"
        " WHERE claim_id = ?",
        (claim_id,),
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "citation quality asserted: 3" in output
    assert "note: cross-checked with the bishop index" in output


def test_a_person_recorded_without_a_first_name_is_still_named(seeded, capsys) -> None:
    claim_id, db_path = seeded
    conn = connect(db_path)
    conn.execute("UPDATE person SET given_name = NULL, surname = NULL")
    conn.commit()
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    # The record only ever said "Outeiro, Aurora", so that is what the chain prints: no invented
    # first name, and no bare id where a name exists (SPEC §4).
    assert "asserts: parentage of Outeiro, Aurora" in output


def test_a_file_that_is_not_a_database_refuses_with_a_named_problem(tmp_path: Path, capsys) -> None:
    junk = tmp_path / "not-a-db.db"
    junk.write_bytes(b"this is a text file pretending to be a database")

    code, output = run(
        capsys, ["chain", "CLM-00000000-0000-7000-8000-000000000000", "--db", str(junk)]
    )

    assert code == EXIT_FAILURE
    assert "cannot open" in output
    assert "Traceback" not in output


def test_a_person_with_a_surname_and_a_first_name_is_named_in_both_fields(seeded, capsys) -> None:
    claim_id, db_path = seeded
    conn = connect(db_path)
    conn.execute(
        "UPDATE person SET surname = 'Outeiro', given_name = 'Aurora' WHERE surname IS NULL"
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_OK
    assert "asserts: parentage of Outeiro, Aurora" in output


def test_a_hand_edited_status_word_is_refused_rather_than_guessed(seeded, capsys) -> None:
    claim_id, db_path = seeded
    conn = connect(db_path)
    conn.execute("UPDATE claim SET status = 'definitely_proven' WHERE id = ?", (claim_id,))
    conn.commit()
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])

    assert code == EXIT_FAILURE
    assert "vocabulary" in output
    assert "Traceback" not in output


def test_a_conclusion_handed_in_without_an_audit_trail_says_so(capsys, tmp_path) -> None:
    """A row someone pasted in by hand has no trail; the chain reports the absence, not a path."""
    db_path = tmp_path / "handmade.db"
    init_database(db_path)
    conn = connect(db_path)
    person_id = new_id(IdPrefix.PERSON)
    claim_id = new_id(IdPrefix.CLAIM)
    conn.execute(
        "INSERT INTO person (id, surname, normalized_name, created_at) VALUES (?, ?, ?, ?)",
        (person_id, "Handwritten", "handwritten", "2026-10-31T00:00:00+00:00"),
    )
    conn.execute(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, created_at)"
        " VALUES (?, 'parent_child', ?, 'HYPOTHESIS', ?)",
        (claim_id, person_id, "2026-10-31T00:00:00+00:00"),
    )
    conn.commit()
    conn.close()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])
    assert code == EXIT_OK
    assert "reasoning path: no audit entries recorded" in output
    assert "no audit trail recorded for this conclusion" in output
    assert "no extract is quoted for this conclusion" in output


def test_a_root_original_is_named_by_title_when_the_database_has_one(seeded, capsys) -> None:
    claim_id, db_path = seeded
    db = connect(db_path)
    # SPEC §5: a copy descends from an original. Naming the original by title is the whole point
    # of the chain; an `SRC-...` string is something the researcher has to look up.
    copy_id = db.execute("SELECT source_id FROM evidence LIMIT 1").fetchone()[0]
    original_id = new_id(IdPrefix.SOURCE)
    db.execute(
        "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, created_at)"
        " SELECT ?, provider_id, 'Original register page, diocesan archive',"
        " 'folio 1, original page', retrieved_at, tier, ? FROM source WHERE id = ?",
        (original_id, "2026-10-31T00:00:00+00:00", copy_id),
    )
    db.execute(
        "INSERT INTO source_derivation (derivative_source_id, original_source_id, created_at)"
        " VALUES (?, ?, ?)",
        (copy_id, original_id, "2026-10-31T00:00:00+00:00"),
    )
    db.commit()

    code, output = run(capsys, ["chain", claim_id, "--db", str(db_path)])
    assert code == EXIT_OK
    assert "root original(s): Original register page, diocesan archive" in output
    assert f"root original(s): {original_id}" not in output

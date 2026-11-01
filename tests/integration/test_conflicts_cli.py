"""`gpro conflicts` and `gpro conflicts scan` without a browser (Task 1.15; SPEC §1, §8, §14).

SPEC §1 makes the contradictions screen a command-line capability, not a web feature, and SPEC §14
acceptance 5 asks for both sides plus a severity. These tests run the real parser against a real
database: the sweep files what it finds and files it once, the view names both sides and the word
the comparison produced, and an empty or missing database is answered in plain language, not with
a traceback.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.cli import main
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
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
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    ContradictionRepository,
    EvidenceRepository,
    PersonRepository,
    SourceRepository,
)

MOMENT = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str]:
    try:
        code = main(argv)
    except SystemExit as exc:  # argparse usage errors raise; their code is the code
        code = 2 if exc.code is None else int(exc.code)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


class Seed:
    """A database on disk, plus the ids a test needs to name."""

    def __init__(self, path: Path) -> None:
        self.path = path
        init_database(path)
        self.conn = connect(path)
        provider_id = new_id(IdPrefix.PROVIDER)
        self.conn.execute(
            "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
            (provider_id, "ARCHIP", str(ProviderKind.RECORDS), MOMENT.isoformat()),
        )
        self.provider_id = provider_id
        self.aurora = ""
        self.brother = ""
        self.birth_one = ""
        self.birth_two = ""

    def person(self, given: str, surname: str) -> str:
        person_id = new_id(IdPrefix.PERSON)
        PersonRepository(self.conn).create(
            Person(
                id=person_id,
                normalized_name=f"{surname}, {given}",
                given_name=given,
                surname=surname,
            ),
            reason="fixture",
        )
        return person_id

    def document(self, title: str) -> str:
        source_id = new_id(IdPrefix.SOURCE)
        SourceRepository(self.conn).create(
            Source(
                id=source_id,
                provider_id=self.provider_id,
                title=title,
                citation=title,
                retrieved_at=MOMENT,
                tier=SourceTier.PRIMARY,
            ),
            reason="fixture",
        )
        evidence_id = new_id(IdPrefix.EVIDENCE)
        EvidenceRepository(self.conn).create(
            Evidence(
                id=evidence_id,
                source_id=source_id,
                evidence_type=EvidenceType.BIRTH_DATE,
                extracted_text=title,
                created_at=MOMENT,
                confidence=90,
            ),
            reason="fixture",
        )
        return evidence_id

    def event(self, kind: ClaimType, subject: str, *, date: str | None = None) -> str:
        claim_id = new_id(IdPrefix.CLAIM)
        ClaimRepository(self.conn).create(
            Claim(
                id=claim_id,
                claim_type=kind,
                subject_person_id=subject,
                status=ClaimStatus.HYPOTHESIS,
                event_date=date,
            ),
            [self.document("parish register")],
            reason="fixture",
        )
        return claim_id

    def close(self) -> None:
        self.conn.close()


@pytest.fixture
def seeded(tmp_path: Path) -> Iterator[Seed]:
    """Aurora has two competing birth dates; her brother has one and nothing to argue about."""
    seed = Seed(tmp_path / "conflicts_cli.db")
    seed.aurora = seed.person("Aurora", "Outeiro")
    seed.brother = seed.person("Xoan", "Outeiro")
    seed.birth_one = seed.event(ClaimType.BIRTH, seed.aurora, date="1884-03-12")
    seed.birth_two = seed.event(ClaimType.BIRTH, seed.aurora, date="1885")
    seed.event(ClaimType.BIRTH, seed.brother, date="1890-06-01")
    try:
        yield seed
    finally:
        seed.close()


def test_the_sweep_files_what_it_finds_and_counts_it(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    code, output = run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])

    assert code == EXIT_OK
    assert "swept 3 live conclusions across 3 field statements" in output
    assert "1 disagreement found" in output
    assert "1 conflict filed" in output
    assert "0 already on file" in output


def test_running_the_sweep_twice_files_nothing_new(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])
    capsys.readouterr()
    code, output = run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])

    assert code == EXIT_OK
    assert "0 conflicts filed" in output
    assert "1 already on file" in output
    assert len(ContradictionRepository(seeded.conn).live_all()) == 1


def test_the_view_names_both_sides_and_the_severity_the_comparison_gave(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])
    capsys.readouterr()
    code, output = run(capsys, ["conflicts", "--db", str(seeded.path)])

    assert code == EXIT_OK
    assert "Aurora Outeiro  birth_date  major" in output
    assert "side 1: 1884-03-12 (conclusion: parish register)" in output
    assert "side 2: 1885 (conclusion: parish register)" in output
    assert "status: open — this blocks proof (SPEC §5)" in output
    assert "%" not in output


def test_narrowing_to_one_person_leaves_the_other_persons_records_alone(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    code, output = run(
        capsys, ["conflicts", "scan", "--person", seeded.brother, "--db", str(seeded.path)]
    )

    assert code == EXIT_OK
    assert "swept 1 live conclusion across 1 field statement" in output
    assert "0 disagreements found" in output


def test_a_settled_conflict_is_hidden_until_asked_for(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])
    capsys.readouterr()
    conflict = ContradictionRepository(seeded.conn).open_for(seeded.aurora)[0]
    ContradictionRepository(seeded.conn).resolve(
        conflict.id,
        ContradictionResolution(outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=1),
        reason="the baptism entry is exact; the index card was written from memory",
    )
    capsys.readouterr()

    code, quiet = run(capsys, ["conflicts", "--db", str(seeded.path)])
    assert code == EXIT_OK
    assert "no open disagreements in this database." in quiet

    code, shown = run(capsys, ["conflicts", "--include-resolved", "--db", str(seeded.path)])
    assert code == EXIT_OK
    assert "status: resolved (decided in favour of one side)" in shown
    assert "decided in favour of side 1" in shown


def test_a_side_nobody_cited_says_so_instead_of_inventing_a_source(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    ContradictionRepository(seeded.conn).record(
        Contradiction(
            id=new_id(IdPrefix.CONTRADICTION),
            subject_kind="person",
            subject_id=seeded.aurora,
            field_name="birth_date",
            explanation="the family notebook says 1884, the register says 1885",
            sides=(
                ContradictionSide(side=1, assertion="1884"),
                ContradictionSide(side=2, assertion="1885", claim_id=seeded.birth_two),
            ),
            severity=ConflictSeverity.MAJOR,
        ),
        reason="filed by hand",
    )
    capsys.readouterr()

    code, output = run(capsys, ["conflicts", "--person", seeded.aurora, "--db", str(seeded.path)])

    assert code == EXIT_OK
    assert "side 1: 1884 (extract: no source cited)" in output
    assert "side 2: 1885 (conclusion: parish register)" in output


def test_an_empty_database_answers_in_words_not_with_a_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "empty.db"
    init_database(path)

    code, output = run(capsys, ["conflicts", "--db", str(path)])

    assert code == EXIT_OK
    assert "no open disagreements in this database." in output
    assert "Run `gpro conflicts scan`" in output


def test_a_missing_database_is_stated_plainly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, output = run(capsys, ["conflicts", "--db", str(tmp_path / "nothing.db")])

    assert code == EXIT_FAILURE
    assert "no database at" in output
    assert "Traceback" not in output


def test_scanning_a_person_id_that_does_not_exist_reports_zero_without_a_traceback(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    ghost = "PER-01a19497-0000-7000-8000-000000000000"

    code, output = run(capsys, ["conflicts", "scan", "--person", ghost, "--db", str(seeded.path)])

    assert code == EXIT_OK
    assert "swept 0 live conclusions across 0 field statements" in output
    assert "0 disagreements found" in output
    assert "Traceback" not in output


def test_the_sweep_is_deterministic(seeded: Seed, capsys: pytest.CaptureFixture[str]) -> None:
    first_code, first = run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])
    capsys.readouterr()
    second_code, second = run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])

    assert first_code == second_code == EXIT_OK
    assert first.splitlines()[1] == second.splitlines()[1]
    assert second.splitlines()[2].strip() == "0 conflicts filed"


def test_the_scan_verb_is_documented_without_touching_a_database(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, output = run(capsys, ["conflicts", "scan", "--help"])

    assert code == 0
    assert "usage: gpro conflicts scan" in output
    assert "only one live person" in output


def test_a_file_that_is_not_a_database_is_refused_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    junk = tmp_path / "not-a-database.db"
    junk.write_text("this is a shopping list, not a corpus", encoding="utf-8")

    code, output = run(capsys, ["conflicts", "--db", str(junk)])

    assert code == EXIT_FAILURE
    assert "cannot open" in output
    assert "Traceback" not in output


def test_a_scan_note_is_printed_rather_than_swallowed(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    """A conclusion naming an unresolved place cannot be compared, and the researcher is told."""
    place_id = new_id(IdPrefix.PLACE)
    seeded.conn.execute(
        "INSERT INTO place (id, label, label_folded, authority_id, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (place_id, "Unresolved village", "unresolved village", None, MOMENT.isoformat()),
    )
    seeded.conn.execute(
        "UPDATE place SET tombstoned_at = ? WHERE id = ?",
        (MOMENT.isoformat(), place_id),
    )
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(seeded.conn).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.BIRTH,
            subject_person_id=seeded.brother,
            status=ClaimStatus.HYPOTHESIS,
            place_id=place_id,
        ),
        [seeded.document("register entry")],
        reason="fixture",
    )
    capsys.readouterr()

    code, output = run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])

    assert code == EXIT_OK
    assert "note:" in output
    assert "retired or not yet resolved" in output


def test_a_reconciled_conflict_says_what_it_was_settled_by(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    """A reconciliation names no winner, so the view must not print a side that lost."""
    run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])
    capsys.readouterr()
    contradiction = ContradictionRepository(seeded.conn).open_for(seeded.aurora)[0]
    ContradictionRepository(seeded.conn).resolve(
        contradiction.id,
        ContradictionResolution(outcome=ResolutionOutcome.RECONCILED),
        reason="old-style and new-style calendar for the same entry",
    )
    capsys.readouterr()

    code, output = run(capsys, ["conflicts", "--include-resolved", "--db", str(seeded.path)])

    assert code == EXIT_OK
    assert "status: resolved (reconciled: both sides turned out true)" in output
    assert "decided in favour" not in output


def test_a_scan_on_a_database_that_is_not_there_fails_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, output = run(capsys, ["conflicts", "scan", "--db", str(tmp_path / "nothing.db")])

    assert code == EXIT_FAILURE
    assert "no database at" in output
    assert "Traceback" not in output


def test_an_unmigrated_database_says_which_table_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A real SQLite file with no schema is a wrong path, not a crash.

    `gpro db init` creates the tables; pointing the view at a bare file (a sibling database, a
    copy made before the migration) is the ordinary way this reaches the storage layer with an
    error, and the researcher has to be told rather than handed a traceback.
    """
    path = tmp_path / "no-schema.db"
    sqlite3.connect(path).close()

    code, listing = run(capsys, ["conflicts", "--db", str(path)])
    assert code == EXIT_FAILURE
    assert "gpro conflicts:" in listing
    assert "no such table" in listing
    assert "Traceback" not in listing

    code, scan = run(capsys, ["conflicts", "scan", "--db", str(path)])
    assert code == EXIT_FAILURE
    assert "gpro conflicts scan:" in scan
    assert "no such table" in scan
    assert "Traceback" not in scan


def test_the_person_page_names_the_disagreements_it_is_blocking_on(
    seeded: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    """`gpro person` is where a researcher looks when a conclusion will not prove.

    SPEC §14 acceptance 5 asks for both sides and the severity, and a page that only says
    "there is a disagreement" makes them go looking for it. A settled one stays visible: SPEC §12
    keeps decisions on the record rather than erasing them.
    """
    run(capsys, ["conflicts", "scan", "--db", str(seeded.path)])
    capsys.readouterr()

    code, output = run(capsys, ["person", seeded.aurora, "--db", str(seeded.path)])

    assert code == EXIT_OK
    section = output.split("disagreements still blocking this person")[1].split("\n\n")[0]
    assert "birth_date  major -- it blocks proof" in section
    assert "side 1 (conclusion): 1884-03-12" in section
    assert "side 2 (conclusion): 1885" in section
    assert "%" not in output
    assert "PER-" not in section

    ContradictionRepository(seeded.conn).resolve(
        ContradictionRepository(seeded.conn).open_for(seeded.aurora)[0].id,
        ContradictionResolution(
            outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR,
            preferred_side=1,
        ),
        reason="the parish register is dated later than the family bible",
    )
    capsys.readouterr()

    code, settled = run(capsys, ["person", seeded.aurora, "--db", str(seeded.path)])

    assert code == EXIT_OK
    assert "disagreements: none outstanding on this person" in settled
    assert "settled here, still on the record" in settled
    assert "birth_date  decided in favour of one side" in settled
    assert "disagreements still blocking" not in settled

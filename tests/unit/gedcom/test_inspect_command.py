"""`gpro gedcom inspect` command tests (Task 1.5, slice 4).

Inspect is read-only by contract: it prints what an import would see and exits 0 only when there
are zero error-severity findings (mapping doc §8 exit semantics: 0 ok, 4 aborted or skipped).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main

FIXTURE = (
    Path(__file__).parents[3]
    / "tests"
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)


def test_inspect_on_the_synthetic_fixture_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["gedcom", "inspect", str(FIXTURE)]) == EXIT_OK

    out = capsys.readouterr().out
    assert "record census: FAM 2, HEAD 1, INDI 3, NOTE 1, OBJE 1, SOUR 1" in out
    assert "verdict: no errors; safe to import (warnings are advisory)" in out
    assert "coverage gaps (2 individual(s) with at least one):" in out


def test_inspect_with_error_findings_exits_failure(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    bad = tmp_path / "broken.ged"
    bad.write_text("0 HEAD\n1 VERS 5.5.1\n0 @I1@ INDI\n1 FAMS @F9@\n", encoding="utf-8")

    assert main(["gedcom", "inspect", str(bad)]) == EXIT_FAILURE

    out = capsys.readouterr().out
    assert "DANGLING_POINTER" in out
    assert "verdict: 1 error(s); import would abort or skip records" in out


def test_inspect_on_a_missing_file_exits_failure(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    missing = tmp_path / "nope.ged"

    assert main(["gedcom", "inspect", str(missing)]) == EXIT_FAILURE

    err = capsys.readouterr().err
    assert "cannot read" in err


def test_inspect_accepts_no_database_flag() -> None:
    """Read-only contract at the interface level: there is no --db to point it at."""
    with pytest.raises(SystemExit):
        main(["gedcom", "inspect", str(FIXTURE), "--db", "x.db"])

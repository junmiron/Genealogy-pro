"""`gpro report`: the printable page a researcher hands to a relative (Task 2.2, SPEC §1 story 6).

The claims under test are the ones that make a printed report trustworthy rather than pretty:

* every assertion on the page carries the record it came from;
* the verdict wording is the gate's wording, not a number the report invented;
* no percentage appears anywhere, because SPEC §4 says confidence is not a probability;
* a living subject's quotations are withheld, and the withholding is stated on the page;
* the same database and the same reference year produce byte-identical output (SPEC §12).

The fixture is the chain fixture from `test_chain_read.py`: two primary records, one scan, one minor
conflict and the arithmetic stored. That is deliberate — a report over a chain with no legs would
test the layout, not the honesty of the report.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from genealogy_pro.app import report_view
from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.app.report_view import build_person_report, build_proof_report
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ActorKind, TriState
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository
from tests.integration.test_chain_read import build_conclusion


def run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str]:
    try:
        code = main(argv)
    except SystemExit as exc:  # argparse usage errors raise; their code is the code
        code = 2 if exc.code is None else int(exc.code)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


@pytest.fixture
def seeded(tmp_path: Path) -> tuple[str, str, Path]:
    """One proven conclusion, its child and its parent, on a database the CLI can open by path."""
    db_path = tmp_path / "report.db"
    init_database(db_path)
    conn = connect(db_path)
    conclusion = build_conclusion(conn)
    conn.close()
    return conclusion.claim_id, conclusion.child, db_path


def test_the_person_report_prints_every_section_with_its_source(seeded, capsys) -> None:
    _, person_id, db_path = seeded

    code, output = run(
        capsys,
        ["report", "person", person_id, "--year", "2026", "--db", str(db_path)],
    )

    assert code == EXIT_OK
    for heading in (
        "The person",
        "Chronology",
        "What is proven, and what is not",
        "Disagreements on file",
        "Relationships",
        "Next steps",
    ):
        assert f"<h2>{heading}</h2>" in output, f"the report dropped the {heading!r} section"
    assert "proven" in output
    assert "parent_child" in output


def test_a_live_claim_with_no_chain_is_reported_as_a_bug(seeded, capsys, monkeypatch) -> None:
    """The report refuses to print a verdict it cannot read.

    `_LIVE_CLAIMS_SQL` and `load_chain` read the same row through the same retired filter, so a live
    row that yields no chain can only mean the two paths disagree. Patching the chain reader is the
    only way to reach that state, and the report's answer is an error, not a silent omission.
    """
    _, person_id, db_path = seeded
    monkeypatch.setattr(report_view, "load_chain", lambda conn, claim_id: None)

    code, output = run(capsys, ["report", "person", person_id, "--db", str(db_path)])
    assert code == EXIT_FAILURE
    assert "is live but has no chain to read" in output


def test_no_report_on_the_plan_ever_prints_a_percentage(seeded, capsys) -> None:
    claim_id, person_id, db_path = seeded

    _, person_page = run(
        capsys, ["report", "person", person_id, "--year", "2026", "--db", str(db_path)]
    )
    _, argument = run(capsys, ["report", "argument", claim_id, "--db", str(db_path)])

    for page in (person_page, argument):
        body = page.split("</style>", 1)[1]
        assert "%" not in body, "SPEC §4: confidence is a band and a point total, never a percent"
        assert "never a percentage" in body, "the page has to say what it is not doing"


def test_the_proof_argument_carries_the_chain_verdict_unchanged(seeded, capsys) -> None:
    claim_id, _, db_path = seeded

    conn = connect(db_path)
    try:
        document = build_proof_report(conn, claim_id)
    finally:
        conn.close()

    claim_section = document.sections[0]
    assert claim_section.heading == "The claim"
    strength = claim_section.rows[0].strength
    assert strength == "proven", "the strength column is the gate's word, nothing else"
    assert claim_section.rows[0].source == claim_id

    scoring = next(
        section for section in document.sections if section.heading == "How the score was built"
    )
    assert "Band: Proven" in scoring.caveat, "the band is spelled out, not echoed as an enum value"
    assert "96 points" in scoring.caveat, "the stored total is printed, not recomputed here"
    assert len(scoring.rows) == 5, "SPEC §5's five components, each with the weight applied"
    assert all("of " in row.statement for row in scoring.rows)


def test_a_report_about_a_living_person_withholds_quotations_and_says_so(tmp_path: Path) -> None:
    db_path = tmp_path / "living.db"
    init_database(db_path)
    conn = connect(db_path)
    try:
        conclusion = build_conclusion(conn)
        subject = conclusion.child
        people = PersonRepository(conn, ActorKind.USER)
        person = people.get(subject)
        assert person is not None, "the fixture must create its subject"
        people.update(
            replace(person, living=TriState.YES),
            reason="flagged living at the person's own request",
        )
        conn.commit()
        argument = build_proof_report(conn, conclusion.claim_id).to_html()
        page = build_person_report(conn, subject).to_html()
    finally:
        conn.close()

    assert "Quotation withheld" in argument
    assert "fillo de Jacinto Outeiro" not in argument, (
        "a living person's quotation must not be printed"
    )
    assert "Parish register of Santiago" in argument, (
        "the document is still named, so it can be looked up"
    )
    assert "flagged living (AD-13)" in argument

    assert "date withheld: this person is flagged living (AD-13)" in page
    assert "1884" not in page, "the chronology is a leak if the printout is exempt (AD-13)"


def test_the_same_database_and_year_produce_the_same_bytes(seeded) -> None:
    _, person_id, db_path = seeded

    conn = connect(db_path)
    try:
        first = build_person_report(conn, person_id, reference_year=2026).to_html()
        second = build_person_report(conn, person_id, reference_year=2026).to_html()
    finally:
        conn.close()

    assert first == second, "a report that changes between runs is not a citation"
    assert "measured against 2026" in first


def test_the_report_file_is_written_and_named(tmp_path: Path, seeded, capsys) -> None:
    _, person_id, db_path = seeded
    out = tmp_path / "out" / "report.html"

    code, output = run(
        capsys,
        ["report", "person", person_id, "--year", "2026", "--out", str(out), "--db", str(db_path)],
    )

    assert code == EXIT_OK
    assert f"wrote {out}" in output
    text = out.read_text(encoding="utf-8")
    assert text.startswith("<!DOCTYPE html>")
    assert "@media print" in text, "the page must carry print CSS so a browser can make the PDF"
    assert "page-break-inside: avoid" in text


def test_a_missing_person_is_reported_not_crashed(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "empty.db"
    init_database(db_path)

    code, output = run(
        capsys,
        ["report", "person", "PER-00000000-0000-7000-8000-000000000000", "--db", str(db_path)],
    )

    assert code == EXIT_FAILURE
    assert "no live person" in output
    assert "Traceback" not in output


def test_a_report_of_a_retired_conclusion_is_refused(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "retired.db"
    init_database(db_path)
    conn = connect(db_path)
    try:
        conclusion = build_conclusion(conn)
        conn.execute(
            "UPDATE claim SET tombstoned_at = ? WHERE id = ?",
            ("2026-11-10T09:00:00+00:00", conclusion.claim_id),
        )
        conn.commit()
    finally:
        conn.close()

    code, output = run(capsys, ["report", "argument", conclusion.claim_id, "--db", str(db_path)])

    assert code == EXIT_FAILURE
    assert "no live conclusion" in output
    assert "Traceback" not in output


def test_a_name_containing_markup_cannot_rewrite_the_page(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "markup.db"
    init_database(db_path)
    conn = connect(db_path)
    try:
        person_id = new_id(IdPrefix.PERSON)
        PersonRepository(conn).create(
            Person(id=person_id, normalized_name="Outeiro, <script>alert(1)</script> Aurora"),
            reason="fixture",
        )
        conn.commit()
        code = main(["report", "person", person_id, "--year", "2026", "--db", str(db_path)])
    finally:
        conn.close()

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert "<script>alert(1)</script>" not in captured.out
    assert "&lt;script&gt;" in captured.out

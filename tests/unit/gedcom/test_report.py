"""Repair report rendering tests (Task 1.5, slice 4).

The report is a contract with the researcher: fixed section order, findings grouped by severity
with errors first, and a verdict line that states whether an import could proceed. Determinism is
part of the contract -- two runs over the same bytes must produce identical text.
"""

from __future__ import annotations

from pathlib import Path

from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.repair import Finding, FindingCode, FindingSeverity
from genealogy_pro.gedcom.report import render_findings, render_repair_report
from genealogy_pro.gedcom.tokenizer import TokenizedFile, tokenize

FIXTURE = (
    Path(__file__).parents[3]
    / "tests"
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)


def _parse_text(text: str):
    return parse(tokenize(text.encode("utf-8")))


def test_report_sections_appear_in_fixed_order() -> None:
    parsed = parse(tokenize(FIXTURE.read_bytes()))
    lines = render_repair_report(parsed).split("\n")
    assert lines[0] == "BOM present; line endings: crlf"
    assert lines[1] == "record census: FAM 2, HEAD 1, INDI 3, NOTE 1, OBJE 1, SOUR 1"


def test_clean_file_reports_only_the_vendor_census_and_a_safe_verdict() -> None:
    report = render_repair_report(parse(tokenize(FIXTURE.read_bytes())))
    assert "VENDOR_TAG_PRESERVED" in report
    assert "error finding(s):" not in report
    assert "warning finding(s):" not in report
    assert report.endswith("verdict: no errors; safe to import (warnings are advisory)")


def test_findings_are_grouped_by_severity_errors_first() -> None:
    parsed = _parse_text("1 NOTE stray\n0 HEAD\n0 @I1@ INDI\n1 _UID abc\n1 FAMS @F9@\n0 @I1@ INDI")
    report = render_repair_report(parsed)
    error_pos = report.index("error finding(s):")
    warning_pos = report.index("warning finding(s):")
    info_pos = report.index("info finding(s):")
    assert error_pos < warning_pos < info_pos
    assert "DANGLING_POINTER" in report and "DUPLICATE_RECORD_ID" in report
    assert report.endswith("verdict: 2 error(s); import would abort or skip records")


def test_report_is_deterministic() -> None:
    parsed = parse(tokenize(FIXTURE.read_bytes()))
    assert render_repair_report(parsed) == render_repair_report(parsed)


def test_envelope_reports_skipped_blank_lines() -> None:
    parsed = _parse_text("0 HEAD\n   \n1 VERS 5.5.1")
    assert "1 blank line(s) skipped" in render_repair_report(parsed).split("\n")[0]


def test_empty_file_report_names_the_problem() -> None:
    report = render_repair_report(parse(TokenizedFile()))
    assert "record census: (none)" in report
    assert "EMPTY_FILE" in report
    assert report.endswith("verdict: 1 error(s); import would abort or skip records")


def test_render_findings_groups_by_severity_errors_first() -> None:
    findings = (
        Finding(FindingCode.VENDOR_TAG_PRESERVED, FindingSeverity.INFO, "kept _MARNM"),
        Finding(FindingCode.RECORD_WITHOUT_UID, FindingSeverity.WARNING, "no _UID", line_no=7),
        Finding(FindingCode.DANGLING_POINTER, FindingSeverity.ERROR, "no @F9@"),
    )

    assert render_findings(findings).splitlines() == [
        "1 error finding(s):",
        "  ERROR DANGLING_POINTER: no @F9@",
        "1 warning finding(s):",
        "  WARNING RECORD_WITHOUT_UID (line 7): no _UID",
        "1 info finding(s):",
        "  INFO VENDOR_TAG_PRESERVED: kept _MARNM",
    ]


def test_render_findings_is_empty_when_there_is_nothing_to_report() -> None:
    assert render_findings(()) == ""

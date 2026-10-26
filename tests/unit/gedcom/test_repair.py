"""Repair-report vocabulary tests (Task 1.5, slice 2).

The findings model is the contract between every importer stage and the report a researcher reads:
codes stay stable, messages stay human, and one finding always renders as exactly one line.
"""

from __future__ import annotations

import pytest

from genealogy_pro.gedcom.repair import Finding, FindingCode, FindingSeverity, format_finding


def test_blank_message_is_refused() -> None:
    """A finding without a message is useless to the researcher reading the report."""
    with pytest.raises(ValueError):
        Finding(code=FindingCode.MALFORMED_LINE, severity=FindingSeverity.ERROR, message="   ")


@pytest.mark.parametrize(
    ("finding", "expected"),
    [
        (
            Finding(
                code=FindingCode.EMPTY_FILE, severity=FindingSeverity.ERROR, message="no records"
            ),
            "ERROR EMPTY_FILE: no records",
        ),
        (
            Finding(
                code=FindingCode.MALFORMED_LINE,
                severity=FindingSeverity.ERROR,
                message="bad line",
                line_no=7,
            ),
            "ERROR MALFORMED_LINE (line 7): bad line",
        ),
        (
            Finding(
                code=FindingCode.LEVEL_JUMP,
                severity=FindingSeverity.WARNING,
                message="jump",
                line_no=3,
                detail="0 HEAD then 2 NOTE",
            ),
            "WARNING LEVEL_JUMP (line 3): jump [0 HEAD then 2 NOTE]",
        ),
    ],
)
def test_format_finding_renders_one_readable_line(finding: Finding, expected: str) -> None:
    assert format_finding(finding) == expected


def test_long_detail_is_truncated_to_the_limit() -> None:
    finding = Finding(
        code=FindingCode.MALFORMED_LINE,
        severity=FindingSeverity.ERROR,
        message="bad line",
        detail="x" * 300,
    )
    rendered = format_finding(finding)
    assert rendered.endswith("...]")
    assert rendered.count("x") == 200


def test_blank_detail_is_omitted() -> None:
    finding = Finding(
        code=FindingCode.VENDOR_TAG_PRESERVED,
        severity=FindingSeverity.INFO,
        message="kept as-is",
        detail="   ",
    )
    assert format_finding(finding) == "INFO VENDOR_TAG_PRESERVED: kept as-is"

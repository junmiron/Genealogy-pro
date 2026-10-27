"""Findings vocabulary for GEDCOM import repair reports (mapping doc, section 8).

A finding is one thing the importer noticed while reading a file. Codes are stable: they appear in
CLI output, in the persisted coverage-gap report and in tests, so renaming one is a breaking change.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class FindingSeverity(StrEnum):
    """How much a finding blocks an import."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class FindingCode(StrEnum):
    """Stable codes for every repair-report finding, in mapping doc section 8 order."""

    ENCODING_ISSUE = "ENCODING_ISSUE"
    EMPTY_FILE = "EMPTY_FILE"
    MALFORMED_LINE = "MALFORMED_LINE"
    LEVEL_JUMP = "LEVEL_JUMP"
    DUPLICATE_RECORD_ID = "DUPLICATE_RECORD_ID"
    DANGLING_POINTER = "DANGLING_POINTER"
    UNKNOWN_TOP_LEVEL_TAG = "UNKNOWN_TOP_LEVEL_TAG"
    VENDOR_TAG_PRESERVED = "VENDOR_TAG_PRESERVED"
    UNPARSED_DATE = "UNPARSED_DATE"
    RECORD_WITHOUT_UID = "RECORD_WITHOUT_UID"
    RECORD_WITHOUT_NAME = "RECORD_WITHOUT_NAME"
    FAMILY_WITHOUT_SPOUSE = "FAMILY_WITHOUT_SPOUSE"
    MEDIA_WITHOUT_FILE = "MEDIA_WITHOUT_FILE"
    INVALID_QUAY = "INVALID_QUAY"


@dataclass(frozen=True, slots=True)
class Finding:
    """One repair-report finding with a stable code and a human-readable message."""

    code: FindingCode
    severity: FindingSeverity
    message: str
    line_no: int | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        if not self.message.strip():
            raise ValueError("Finding.message must be non-blank")


def format_finding(finding: Finding, *, max_detail_chars: int = 200) -> str:
    """Render one finding as a single readable line for CLI output."""
    location = f" (line {finding.line_no})" if finding.line_no is not None else ""
    text = f"{finding.severity.value.upper()} {finding.code.value}{location}: {finding.message}"
    detail = finding.detail.strip()
    if len(detail) > max_detail_chars:
        detail = detail[:max_detail_chars] + "..."
    if detail:
        text += f" [{detail}]"
    return text

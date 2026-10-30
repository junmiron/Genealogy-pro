"""Repair-report rendering: parsed findings into the text a researcher reads (mapping doc §8).

The report is deterministic plain text: fixed section order, findings grouped by severity with
errors first, so two runs over the same bytes produce identical output and diffs are meaningful.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from genealogy_pro.gedcom.parse.model import ParsedGedcom, ParsedRecord
from genealogy_pro.gedcom.repair import Finding, FindingSeverity, format_finding

_SEVERITY_ORDER: Final[tuple[FindingSeverity, ...]] = (
    FindingSeverity.ERROR,
    FindingSeverity.WARNING,
    FindingSeverity.INFO,
)


def render_repair_report(parsed: ParsedGedcom) -> str:
    """Render the repair report for one parsed file as deterministic plain text.

    Sections in fixed order: envelope facts, record census, findings grouped by severity (errors
    before warnings before info), and a verdict line that states whether an import could proceed.
    """
    lines = [_envelope_line(parsed), _census_line(parsed.records)]
    findings = render_findings(parsed.findings)
    if findings:
        lines.append(findings)

    errors = sum(1 for f in parsed.findings if f.severity is FindingSeverity.ERROR)
    if errors:
        lines.append(f"verdict: {errors} error(s); import would abort or skip records")
    else:
        lines.append("verdict: no errors; safe to import (warnings are advisory)")

    return "\n".join(lines)


def render_findings(findings: Sequence[Finding]) -> str:
    """Render findings grouped by severity, errors first, one readable line each.

    Empty when there is nothing to report, so a caller can print the block only when it exists.
    """
    lines: list[str] = []
    for severity in _SEVERITY_ORDER:
        group = [f for f in findings if f.severity is severity]
        if not group:
            continue
        lines.append(f"{len(group)} {severity.value} finding(s):")
        lines.extend(f"  {format_finding(finding)}" for finding in group)
    return "\n".join(lines)


def _envelope_line(parsed: ParsedGedcom) -> str:
    """What the file looks like before any structure: BOM, line endings, skipped blanks."""
    parts = ["BOM present" if parsed.bom_present else "no BOM"]
    parts.append(f"line endings: {parsed.line_endings or 'none'}")
    if parsed.blank_line_count:
        parts.append(f"{parsed.blank_line_count} blank line(s) skipped")
    return "; ".join(parts)


def _census_line(records: tuple[ParsedRecord, ...]) -> str:
    """How many records of each top-level tag the file contains."""
    counts: dict[str, int] = {}
    for record in records:
        counts[record.tag] = counts.get(record.tag, 0) + 1
    if not counts:
        return "record census: (none)"
    ordered = ", ".join(f"{tag} {count}" for tag, count in sorted(counts.items()))
    return f"record census: {ordered}"

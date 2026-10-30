"""Record assembly: tokenizer output into the pure intermediate model (mapping doc, section 8).

This stage adds exactly five parser-level findings -- empty_file, duplicate_record_id,
dangling_pointer, unknown_top_level_tag and vendor_tag_preserved -- on top of whatever the
tokenizer already reported. It never interprets tag meaning; that is domain mapping's job.
"""

from __future__ import annotations

import re
from typing import Final

from genealogy_pro.gedcom.parse.model import ParsedGedcom, ParsedRecord
from genealogy_pro.gedcom.repair import Finding, FindingCode, FindingSeverity
from genealogy_pro.gedcom.tokenizer import GedcomLine, TokenizedFile

# Level-0 tags this importer knows (mapping doc, section 8). Anything else is preserved verbatim
# and flagged -- deciding what a new top-level tag means belongs to packs later, not to a drop.
KNOWN_TOP_LEVEL_TAGS: Final[frozenset[str]] = frozenset(
    {"HEAD", "INDI", "FAM", "SOUR", "OBJE", "NOTE"}
)

_POINTER_REF_RE: Final[re.Pattern[str]] = re.compile(r"@[^@\s]+@")


def parse(tokenized: TokenizedFile) -> ParsedGedcom:
    """Assemble tokenizer output into records, adding parser-level findings.

    Pure function of its input: no I/O, no domain entities, no database. Every well-formed line of
    the file ends up in exactly one place -- an orphan slot or a record's line list -- so the model
    can always re-emit the whole file (round-trip contract).
    """
    findings = list(tokenized.findings)

    if not tokenized.lines:
        # An undecodable file already carries ENCODING_ISSUE; that is the cause, not emptiness.
        if not any(f.code is FindingCode.ENCODING_ISSUE for f in tokenized.findings):
            findings.append(
                Finding(
                    code=FindingCode.EMPTY_FILE,
                    severity=FindingSeverity.ERROR,
                    message="file contains no GEDCOM lines",
                )
            )
        return ParsedGedcom(
            findings=tuple(findings),
            bom_present=tokenized.bom_present,
            line_endings=tokenized.line_endings,
            blank_line_count=tokenized.blank_line_count,
            blank_lines=tokenized.blank_lines,
            final_newline=tokenized.final_newline,
        )

    orphan_lines, records = _group_into_records(tokenized.lines, findings)
    defined_pointers = {record.pointer for record in records if record.pointer is not None}
    findings.extend(_duplicate_and_unknown_findings(records))
    findings.extend(_dangling_pointer_findings(tokenized.lines, defined_pointers))
    findings.extend(_vendor_census(tokenized.lines))

    return ParsedGedcom(
        records=records,
        orphan_lines=tuple(orphan_lines),
        findings=tuple(findings),
        bom_present=tokenized.bom_present,
        line_endings=tokenized.line_endings,
        blank_line_count=tokenized.blank_line_count,
        blank_lines=tokenized.blank_lines,
        final_newline=tokenized.final_newline,
    )


def _group_into_records(
    lines: tuple[GedcomLine, ...], findings: list[Finding]
) -> tuple[list[GedcomLine], tuple[ParsedRecord, ...]]:
    """Split the line stream at every level-0 line; orphans are kept and flagged."""
    orphan_lines: list[GedcomLine] = []
    record_groups: list[list[GedcomLine]] = []
    current: list[GedcomLine] | None = None

    for line in lines:
        if line.level == 0:
            current = [line]
            record_groups.append(current)
        elif current is None:
            orphan_lines.append(line)
            findings.append(
                Finding(
                    code=FindingCode.LEVEL_JUMP,
                    severity=FindingSeverity.WARNING,
                    message="line appears before any level-0 record",
                    line_no=line.line_no,
                )
            )
        else:
            current.append(line)

    records = tuple(
        ParsedRecord(tag=group[0].tag, pointer=group[0].pointer, lines=tuple(group))
        for group in record_groups
    )
    return orphan_lines, records


def _duplicate_and_unknown_findings(records: tuple[ParsedRecord, ...]) -> list[Finding]:
    """Duplicate ids are errors (both copies stay in the model); unknown tags are warnings."""
    findings: list[Finding] = []
    seen_pointers: dict[str, int] = {}  # pointer -> line_no of its first occurrence

    for record in records:
        if record.pointer is not None:
            start_line_no = record.lines[0].line_no
            if record.pointer in seen_pointers:
                findings.append(
                    Finding(
                        code=FindingCode.DUPLICATE_RECORD_ID,
                        severity=FindingSeverity.ERROR,
                        message=(
                            f"record id {record.id} occurs again "
                            f"(first at line {seen_pointers[record.pointer]})"
                        ),
                        line_no=start_line_no,
                    )
                )
            else:
                seen_pointers[record.pointer] = start_line_no
        if record.tag not in KNOWN_TOP_LEVEL_TAGS:
            findings.append(
                Finding(
                    code=FindingCode.UNKNOWN_TOP_LEVEL_TAG,
                    severity=FindingSeverity.WARNING,
                    message=f"level-0 tag {record.tag} is preserved verbatim, not imported",
                    line_no=record.lines[0].line_no,
                )
            )

    return findings


def _dangling_pointer_findings(
    lines: tuple[GedcomLine, ...], defined_pointers: set[str]
) -> list[Finding]:
    """A value that is exactly a pointer token must name an existing record."""
    findings: list[Finding] = []
    for line in lines:
        value = line.value
        if value is None:
            continue
        if _POINTER_REF_RE.fullmatch(value) is None:
            continue
        if value in defined_pointers:
            continue
        findings.append(
            Finding(
                code=FindingCode.DANGLING_POINTER,
                severity=FindingSeverity.ERROR,
                message=f"reference {value} has no matching record",
                line_no=line.line_no,
            )
        )
    return findings


def _vendor_census(lines: tuple[GedcomLine, ...]) -> list[Finding]:
    """One info finding summarising every vendor tag kept verbatim (mapping doc, section 8)."""
    vendor_lines = [line for line in lines if line.tag.startswith("_")]
    if not vendor_lines:
        return []
    distinct_tags = sorted({line.tag for line in vendor_lines})
    return [
        Finding(
            code=FindingCode.VENDOR_TAG_PRESERVED,
            severity=FindingSeverity.INFO,
            message=f"{len(vendor_lines)} vendor-tag lines preserved verbatim",
            detail=", ".join(distinct_tags),
        )
    ]

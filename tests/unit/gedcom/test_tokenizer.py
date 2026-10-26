"""Tokenizer tests for GEDCOM 5.5.1 files (Task 1.5, slice 2).

The tokenizer's whole job is losslessness: whatever bytes a well-formed line carried in must come
back out of ``GedcomLine.render`` unchanged, and whatever is not well-formed must surface as a
finding at the right physical line number instead of an exception.
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from genealogy_pro.gedcom.repair import FindingCode, FindingSeverity
from genealogy_pro.gedcom.tokenizer import TokenizedFile, tokenize


def _tokenize(text: str) -> TokenizedFile:
    return tokenize(text.encode("utf-8"))


# --------------------------------------------------------------------------- encoding and BOM


def test_bom_is_stripped_and_reported() -> None:
    """MyHeritage writes a UTF-8 BOM; the first line must parse as if it were not there."""
    result = tokenize(b"\xef\xbb\xbf0 HEAD\r\n1 SOUR MyHeritage")
    assert result.bom_present is True
    assert [line.tag for line in result.lines] == ["HEAD", "SOUR"]
    assert result.findings == ()


def test_file_without_bom_reports_none() -> None:
    assert _tokenize("0 HEAD").bom_present is False


def test_bom_only_payload_is_empty_but_reports_the_bom() -> None:
    result = tokenize(b"\xef\xbb\xbf")
    assert result.bom_present is True
    assert result.lines == ()
    assert result.findings == ()


def test_invalid_utf8_yields_one_error_finding_and_no_lines() -> None:
    """Strict UTF-8, never an ANSEL guess: undecodable bytes are a reportable error, not a crash."""
    result = tokenize(b"\xff\xfe0 HEAD")
    assert len(result.findings) == 1
    finding = result.findings[0]
    assert finding.code is FindingCode.ENCODING_ISSUE
    assert finding.severity is FindingSeverity.ERROR
    assert result.lines == ()


# --------------------------------------------------------------------------- line endings


def test_crlf_file_splits_into_lines_and_keeps_tricky_values() -> None:
    """Values may contain spaces, slashes and parentheses; none of them are separators."""
    text = "0 HEAD\r\n1 SOUR MyHeritage (GEDCOM 5.5.1)\r\n2 DATE 26 OCT 2026\r\n3 NOTE a/b (c) d"
    result = _tokenize(text)
    assert result.line_endings == "crlf"
    assert [(line.level, line.tag) for line in result.lines] == [
        (0, "HEAD"),
        (1, "SOUR"),
        (2, "DATE"),
        (3, "NOTE"),
    ]
    assert result.lines[1].value == "MyHeritage (GEDCOM 5.5.1)"
    assert result.lines[3].value == "a/b (c) d"


def test_bare_lf_is_tolerated() -> None:
    result = _tokenize("0 HEAD\n1 SOUR X")
    assert result.line_endings == "lf"
    assert len(result.lines) == 2


def test_bare_cr_is_tolerated() -> None:
    result = _tokenize("0 HEAD\r1 SOUR X")
    assert result.line_endings == "cr"
    assert len(result.lines) == 2


def test_mixed_line_endings_are_classified_as_mixed() -> None:
    result = _tokenize("0 HEAD\r\n1 SOUR X\n2 NOTE y")
    assert result.line_endings == "mixed"


def test_trailing_terminator_is_not_counted_as_a_blank_line() -> None:
    """A final line ending terminates the last line; it is not an empty one."""
    result = _tokenize("0 HEAD\n")
    assert result.blank_line_count == 0
    assert len(result.lines) == 1


def test_real_blank_lines_are_skipped_and_counted() -> None:
    """Blank and whitespace-only lines are skipped, never findings."""
    result = _tokenize("0 HEAD\n   \n1 NOTE x\n")
    assert result.blank_line_count == 1
    assert result.findings == ()
    assert [line.tag for line in result.lines] == ["HEAD", "NOTE"]


def test_empty_payload_yields_no_findings_and_no_lines() -> None:
    """EMPTY_FILE is a parser-level finding; the tokenizer just reports an empty model."""
    assert tokenize(b"") == TokenizedFile()


# --------------------------------------------------------------------------- grammar table


@pytest.mark.parametrize(
    ("raw", "level", "tag", "pointer", "value"),
    [
        ("0 @I1@ INDI", 0, "INDI", "@I1@", None),
        ("0 @F2@ FAM", 0, "FAM", "@F2@", None),
        ("1 NAME José /García López/", 1, "NAME", None, "José /García López/"),
        ("1 BIRT", 1, "BIRT", None, None),
        ("4 QUAY 3", 4, "QUAY", None, "3"),
    ],
)
def test_grammar_table(
    raw: str, level: int, tag: str, pointer: str | None, value: str | None
) -> None:
    """Record-start pointers, bare tags and deep levels all parse per the GEDCOM grammar."""
    line = _tokenize(raw).lines[0]
    assert (line.level, line.tag, line.pointer, line.value) == (level, tag, pointer, value)


def test_tag_with_trailing_spaces_still_parses() -> None:
    """Tag-plus-trailing-space lines must tokenize; an earlier draft's regex dropped them."""
    result = _tokenize("1 NOTE  ")
    assert len(result.lines) == 1
    line = result.lines[0]
    assert line.tag == "NOTE"
    assert line.value_tail == "  "
    assert line.render() == "1 NOTE  "


def test_value_keeps_extra_leading_spaces_verbatim() -> None:
    """GEDCOM separates tag and value with exactly one space; the rest belongs to the value."""
    line = _tokenize("1 NOTE  x").lines[0]
    assert line.value == " x"


# --------------------------------------------------------------------------- findings on damage


def test_malformed_lines_become_error_findings_with_line_numbers() -> None:
    text = "garbage without a level\n0 HEAD\n   1 NOTE indented\n1 SOUR fine"
    result = _tokenize(text)
    malformed = [f for f in result.findings if f.code is FindingCode.MALFORMED_LINE]
    assert [f.line_no for f in malformed] == [1, 3]
    assert all(f.severity is FindingSeverity.ERROR for f in malformed)
    assert "garbage without a level" in malformed[0].detail
    # the well-formed lines still tokenize around the damage
    assert [(line.level, line.tag) for line in result.lines] == [(0, "HEAD"), (1, "SOUR")]


def test_level_jump_is_a_warning_at_the_offending_line() -> None:
    result = _tokenize("0 HEAD\r\n2 NOTE x")
    jumps = [f for f in result.findings if f.code is FindingCode.LEVEL_JUMP]
    assert len(jumps) == 1
    assert jumps[0].severity is FindingSeverity.WARNING
    assert jumps[0].line_no == 2


def test_malformed_lines_do_not_update_the_level_baseline() -> None:
    """Jump detection tracks well-formed lines only; a damaged line is not a level either."""
    result = _tokenize("0 HEAD\nnot a gedcom line\n2 NOTE x")
    jumps = [f for f in result.findings if f.code is FindingCode.LEVEL_JUMP]
    assert [f.line_no for f in jumps] == [3]


# --------------------------------------------------------------------------- losslessness property


_TAG_ALPHABET = st.sampled_from(
    ["HEAD", "SOUR", "INDI", "FAM", "NAME", "NOTE", "BIRT", "DEAT", "QUAY", "_UID"]
)

_VALUE_CHOICES = [
    "",
    "x",
    "a b c",
    "Muñoz Wójcik Lefèvre",
    "/García López/",
    "(GEDCOM 5.5.1)",
    "ABT 1910",
]


@st.composite
def _well_formed_lines(draw: st.DrawFn) -> list[str]:
    """Well-formed GEDCOM line sequences with valid level chains (each step at most +1)."""
    count = draw(st.integers(min_value=1, max_value=25))
    lines: list[str] = []
    level = 0
    for _ in range(count):
        if lines:
            # GEDCOM allows staying at the same level or going one deeper; drops are free.
            level = draw(st.integers(min_value=0, max_value=min(9, level + 1)))
        pointer = ""
        if level == 0 and draw(st.booleans()):
            identifier = draw(
                st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=1, max_size=6)
            )
            pointer = f"@{identifier}@"
        tag = draw(_TAG_ALPHABET)
        value = draw(st.sampled_from(_VALUE_CHOICES))
        line = f"{level} {pointer + ' ' if pointer else ''}{tag}"
        if value:
            line += f" {value}"
        lines.append(line)
    return lines


@given(lines=_well_formed_lines())
@settings(max_examples=200, deadline=None)
def test_well_formed_files_round_trip_losslessly(lines: list[str]) -> None:
    """The heart of the losslessness contract: zero findings, and every line re-renders exactly."""
    text = "\r\n".join(lines) + "\r\n"
    result = _tokenize(text)
    assert result.findings == ()
    assert len(result.lines) == len(lines)
    assert [line.line_no for line in result.lines] == list(range(1, len(lines) + 1))
    for source, parsed in zip(lines, result.lines, strict=True):
        assert parsed.render() == source

"""Parser tests: tokenizer output to the pure intermediate model (Task 1.5, slice 3).

The parser's contract is structural losslessness plus five parser-level findings. It never
interprets tag meaning -- that belongs to domain mapping -- so these tests assert what a file is
made of, not what it means.
"""

from __future__ import annotations

from pathlib import Path

from genealogy_pro.gedcom.parse.model import ParsedGedcom
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.repair import FindingCode
from genealogy_pro.gedcom.tokenizer import TokenizedFile, tokenize

FIXTURE = (
    Path(__file__).parents[3]
    / "tests"
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)


def _parse_text(text: str) -> ParsedGedcom:
    return parse(tokenize(text.encode("utf-8")))


def _findings(parsed: ParsedGedcom, code: FindingCode):
    return [f for f in parsed.findings if f.code is code]


# --------------------------------------------------------------------- synthetic profile fixture


def test_synthetic_profile_fixture_parses_to_the_expected_shape() -> None:
    parsed = parse(tokenize(FIXTURE.read_bytes()))
    assert parsed.bom_present is True
    assert parsed.line_endings == "crlf"
    assert [record.tag for record in parsed.records] == [
        "HEAD",
        "INDI",
        "INDI",
        "INDI",
        "FAM",
        "FAM",
        "SOUR",
        "OBJE",
        "NOTE",
    ]
    assert parsed.head is not None and parsed.head.pointer is None
    assert [record.id for record in parsed.records[1:-1]] == [
        "I1",
        "I2",
        "I3",
        "F1",
        "F2",
        "S1",
        "O1",
    ]
    assert parsed.records[-1].id is None  # the level-0 NOTE carries no pointer


def test_parse_loses_no_lines_and_renders_the_file_back() -> None:
    """Parse-level round trip: every line lives in exactly one place and re-renders verbatim."""
    raw = FIXTURE.read_bytes()
    text = raw.decode("utf-8-sig")  # BOM stripped for comparison; the model records its presence
    parsed = parse(tokenize(raw))
    rendered = "\r\n".join(line.render() for line in parsed.all_lines) + "\r\n"
    assert rendered == text


def test_record_line_lists_are_complete_and_ordered() -> None:
    """Known and unknown tags alike stay under their record, in original order."""
    parsed = parse(tokenize(FIXTURE.read_bytes()))
    indi1 = parsed.records[1]
    assert indi1.lines[0].render() == "0 @I1@ INDI"
    assert len(indi1.lines) == 16
    # the SOUR reference block (TEXT + QUAY sublines) is the deepest structure in this record
    assert [line.tag for line in indi1.lines[-3:]] == ["SOUR", "TEXT", "QUAY"]


def test_identity_and_vendor_fields_are_extracted_on_top_of_the_lines() -> None:
    parsed = parse(tokenize(FIXTURE.read_bytes()))
    i1, i2, i3 = parsed.records[1], parsed.records[2], parsed.records[3]
    assert (i1.uid, i1.rin, i1.upd) == (
        "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
        "1",
        "2026-10-26T10:00:00Z",
    )
    assert i3.uid is None  # no _UID: an identity gap the importer must report later, not guess at
    assert i2.first_value("_MARNM") == "López"
    fam1 = parsed.records[4]
    assert fam1.first_value("HUSB") == "@I1@"
    marr = fam1.blocks("MARR")
    assert len(marr) == 1 and [line.tag for line in marr[0]] == ["MARR", "DATE", "PLAC"]


# --------------------------------------------------------------------------- block structure


def test_repeated_level_1_tags_yield_separate_blocks() -> None:
    parsed = _parse_text("0 @I9@ INDI\n1 NAME A /X/\n2 NPFX Dr\n1 NAME B /Y/\n1 SEX M")
    blocks = parsed.records[0].blocks("NAME")
    assert len(blocks) == 2
    assert [line.tag for line in blocks[0]] == ["NAME", "NPFX"]
    assert [line.tag for line in blocks[1]] == ["NAME"]


def test_first_value_reads_only_level_1_lines() -> None:
    parsed = _parse_text("0 @I9@ INDI\n1 BIRT\n2 DATE 5 JUN 1980")
    record = parsed.records[0]
    assert record.first_value("BIRT") is None  # the block has no value of its own
    assert record.first_value("DATE") is None  # DATE sits at level 2, not level 1


def test_head_is_none_when_the_file_has_no_head_record() -> None:
    parsed = _parse_text("0 @I9@ INDI\n1 NAME A /X/")
    assert parsed.head is None


# --------------------------------------------------------------------------- parser-level findings


def test_duplicate_record_ids_are_reported_but_both_copies_survive() -> None:
    parsed = _parse_text("0 @I1@ INDI\n1 NAME A /X/\n0 @I1@ INDI\n1 NAME B /Y/")
    dups = _findings(parsed, FindingCode.DUPLICATE_RECORD_ID)
    assert len(dups) == 1 and dups[0].severity.value == "error"
    assert "I1" in dups[0].message
    assert dups[0].line_no == 3
    assert len(parsed.records) == 2  # round-trip safe: the second copy is preserved


def test_dangling_pointer_references_are_reported_and_named() -> None:
    parsed = _parse_text("0 @I1@ INDI\n1 FAMS @F9@\n0 @F1@ FAM\n1 HUSB @IX@")
    dangling = _findings(parsed, FindingCode.DANGLING_POINTER)
    assert [f.line_no for f in dangling] == [2, 4]
    assert all(f.severity.value == "error" for f in dangling)
    assert "@F9@" in dangling[0].message and "@IX@" in dangling[1].message


def test_resolvable_pointer_references_produce_no_findings() -> None:
    parsed = _parse_text("0 @I1@ INDI\n1 FAMC @F1@\n0 @F1@ FAM\n1 CHIL @I1@")
    assert _findings(parsed, FindingCode.DANGLING_POINTER) == []


def test_unknown_top_level_tags_are_flagged_but_preserved() -> None:
    parsed = _parse_text("0 HEAD\n1 VERS 5.5.1\n0 SUBM @S9@\n1 NAME Researcher")
    unknowns = _findings(parsed, FindingCode.UNKNOWN_TOP_LEVEL_TAG)
    assert len(unknowns) == 1 and unknowns[0].severity.value == "warning"
    assert "SUBM" in unknowns[0].message
    assert parsed.records[-1].tag == "SUBM"  # preserved verbatim for the round trip


def test_vendor_tags_are_counted_in_one_info_finding() -> None:
    parsed = parse(tokenize(FIXTURE.read_bytes()))
    census = _findings(parsed, FindingCode.VENDOR_TAG_PRESERVED)
    assert len(census) == 1 and census[0].severity.value == "info"
    for tag in (
        "_UID",
        "_UPD",
        "_MARNM",
        "_RTLSAVE",
        "_PROJECT_GUID",
        "_PHOTO_RIN",
        "_PERSONALPHOTO",
    ):
        assert tag in census[0].detail


def test_files_without_vendor_tags_get_no_census() -> None:
    parsed = _parse_text("0 HEAD\n1 VERS 5.5.1")
    assert _findings(parsed, FindingCode.VENDOR_TAG_PRESERVED) == []


def test_empty_payload_gets_an_empty_file_error() -> None:
    parsed = parse(TokenizedFile())
    empties = _findings(parsed, FindingCode.EMPTY_FILE)
    assert len(empties) == 1 and empties[0].severity.value == "error"


def test_encoding_failure_does_not_double_report_as_empty() -> None:
    """The undecodable-file finding is the cause; adding empty_file on top would be noise."""
    parsed = parse(tokenize(b"\xff\xfe"))
    assert _findings(parsed, FindingCode.EMPTY_FILE) == []
    assert len(_findings(parsed, FindingCode.ENCODING_ISSUE)) == 1


def test_lines_before_any_record_are_kept_as_orphans() -> None:
    parsed = _parse_text("1 NOTE stray\n0 HEAD")
    assert len(parsed.orphan_lines) == 1
    assert parsed.orphan_lines[0].render() == "1 NOTE stray"
    jumps = [f for f in parsed.findings if f.code is FindingCode.LEVEL_JUMP]
    assert [f.line_no for f in jumps] == [1]

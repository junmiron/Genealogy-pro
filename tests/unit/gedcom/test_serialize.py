"""Byte-stable re-emission (Task 1.6, mapping doc section 10).

The property that matters is stated once and then varied: parse a file, serialize it, get the same
bytes back. The examples below pin the envelope cases the property alone would not name -- forced
BOM and line ending, a missing final terminator, a blank line between records -- and the two
documented losses.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.repair import FindingCode
from genealogy_pro.gedcom.serialize.document import serialize
from genealogy_pro.gedcom.tokenizer import tokenize

FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)


def round_trip(data: bytes) -> bytes:
    return serialize(parse(tokenize(data)))


# ------------------------------------------------------------------ the fixture and the property


def test_the_fixture_re_exports_byte_for_byte() -> None:
    """The build target in miniature: BOM, CRLF, vendor tags and record order all come back."""
    data = FIXTURE.read_bytes()

    assert data.startswith(b"\xef\xbb\xbf")
    assert round_trip(data) == data


def test_unknown_vendor_tags_survive_verbatim() -> None:
    """Preservation is a property of the line list, not of a known-tag whitelist."""
    data = (
        b"0 HEAD\r\n"
        b"1 CHAR UTF-8\r\n"
        b"0 @I1@ INDI\r\n"
        b"1 _UID 00000000-0000-4000-8000-000000000001\r\n"
        b"1 _MILT\r\n"
        b"2 _WEIRD value with  two spaces\r\n"
        b"0 TRLR\r\n"
    )

    assert round_trip(data) == data


# ------------------------------------------------------------------ the envelope


def test_a_bom_less_lf_file_keeps_its_envelope() -> None:
    """A file is re-emitted in its own shape; the MyHeritage envelope is not imposed on it."""
    data = b"0 HEAD\n1 CHAR UTF-8\n"

    assert round_trip(data) == data


def test_a_bare_cr_file_keeps_its_envelope() -> None:
    data = b"0 HEAD\r1 CHAR UTF-8\r"

    assert round_trip(data) == data


def test_the_envelope_can_be_forced() -> None:
    """A caller writing for MyHeritage asks for BOM and CRLF regardless of the source."""
    parsed = parse(tokenize(b"0 HEAD\n1 CHAR UTF-8\n"))

    assert serialize(parsed, bom=True, newline="\r\n") == b"\xef\xbb\xbf0 HEAD\r\n1 CHAR UTF-8\r\n"


def test_the_bom_can_be_dropped() -> None:
    data = FIXTURE.read_bytes()

    assert serialize(parse(tokenize(data)), bom=False) == data[len(b"\xef\xbb\xbf") :]


def test_blank_lines_keep_their_place() -> None:
    data = b"0 HEAD\r\n\r\n1 CHAR UTF-8\r\n\r\n0 TRLR\r\n"

    parsed = parse(tokenize(data))

    assert parsed.blank_lines == (2, 4)
    assert serialize(parsed) == data


def test_a_missing_final_terminator_stays_missing() -> None:
    data = b"0 HEAD\r\n1 CHAR UTF-8"

    parsed = parse(tokenize(data))

    assert parsed.final_newline is False
    assert serialize(parsed) == data


def test_an_empty_file_serializes_to_nothing() -> None:
    assert round_trip(b"") == b""


def test_a_bom_only_file_keeps_its_bom() -> None:
    assert round_trip(b"\xef\xbb\xbf") == b"\xef\xbb\xbf"


def test_a_blank_only_file_keeps_its_blank_lines() -> None:
    assert round_trip(b"\r\n\r\n") == b"\r\n\r\n"


def test_orphan_lines_stay_before_the_records() -> None:
    data = b"1 NOTE stray\r\n0 HEAD\r\n"

    parsed = parse(tokenize(data))

    assert [line.tag for line in parsed.orphan_lines] == ["NOTE"]
    assert serialize(parsed) == data


# ------------------------------------------------------------------ the two documented losses


def test_a_malformed_line_is_dropped_and_reported() -> None:
    """The parser already names the line; the serializer cannot invent it back."""
    data = b"0 HEAD\r\nnot a gedcom line\r\n1 CHAR UTF-8\r\n"

    parsed = parse(tokenize(data))

    assert any(f.code is FindingCode.MALFORMED_LINE for f in parsed.findings)
    assert serialize(parsed) == b"0 HEAD\r\n1 CHAR UTF-8\r\n"


def test_mixed_endings_come_out_uniform() -> None:
    """One ending per file: a mixed source is classified by the tokenizer and written as CRLF."""
    data = b"0 HEAD\r\n1 CHAR UTF-8\n"

    parsed = parse(tokenize(data))

    assert parsed.line_endings == "mixed"
    assert serialize(parsed) == b"0 HEAD\r\n1 CHAR UTF-8\r\n"


# ------------------------------------------------------------------ property


@st.composite
def documents(draw: st.DrawFn) -> bytes:
    """Well-formed documents: grammar-valid lines, any ending, BOM and blanks anywhere."""
    ending = draw(st.sampled_from(["\r\n", "\n", "\r"]))
    rows: list[str] = []
    for _ in range(draw(st.integers(min_value=0, max_value=10))):
        if draw(st.booleans()):
            rows.append("")
            continue
        level = draw(st.integers(min_value=0, max_value=4))
        pointer = draw(st.sampled_from(["", "@I1@ ", "@X9@ "]))
        tag = draw(st.text(alphabet="ABCXYZ_019", min_size=1, max_size=6))
        value = draw(
            st.text(
                alphabet=st.characters(exclude_characters="\r\n", exclude_categories=("Cs",)),
                max_size=10,
            )
        )
        rows.append(f"{level} {pointer}{tag}" + (f" {value}" if value else ""))

    body = ending.join(rows)
    terminated = rows and draw(st.booleans())
    data = (body + (ending if terminated else "")).encode("utf-8")
    return b"\xef\xbb\xbf" + data if draw(st.booleans()) else data


@given(data=documents())
def test_any_well_formed_document_round_trips(data: bytes) -> None:
    assert round_trip(data) == data


@pytest.mark.parametrize(
    "data",
    [
        b"0 HEAD\r\n1 SOUR x\r\n2 TEXT multi\r\n3 CONT line\r\n0 TRLR\r\n",
        b"0 @I1@ INDI\r\n1 NAME  Two  Spaces /Here/\r\n",
        b"0 HEAD\r\n1 CHAR UTF-8\r\n",
    ],
)
def test_the_property_holds_for_the_shapes_it_is_read_against(data: bytes) -> None:
    """The generated corpus is synthetic; these are the real line shapes in the target export."""
    assert round_trip(data) == data

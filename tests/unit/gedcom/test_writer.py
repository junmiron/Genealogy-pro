"""The 5.5.1 writer: bytes, line limits, and what the format can and cannot say (Task 1.16).

These tests need no database. They pin the four things a writer must not get wrong: it is a pure
function of its input (SPEC §12 determinism), it respects the 255-character line, it writes record
pointers as syntax rather than as escaped text, and it never asserts a citation quality the
researcher did not state (SPEC §12: NULL distinguishable from 1).
"""

from __future__ import annotations

from genealogy_pro.gedcom.escape import escape_value, unescape_value
from genealogy_pro.gedcom.mapping import _folded_value
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.serialize.writer import (
    MAX_LINE,
    Citation,
    EventBlock,
    ExportDocument,
    FamilyRecord,
    MediaRecord,
    PersonRecord,
    SourceRecord,
    render_document,
)
from genealogy_pro.gedcom.tokenizer import tokenize


def _document() -> ExportDocument:
    return ExportDocument(
        persons=(
            PersonRecord(
                record="I1",
                uid="PER-1",
                name="Outeiro, Aurora",
                given_name="Aurora",
                surname="Outeiro",
                sex="F",
                events=(
                    EventBlock(
                        tag="BIRT",
                        date="12 MAR 1884",
                        place="Santiago de Compostela, A Coruña, España",
                        citations=(Citation("S1", quality=None, text="baptism: 12 March 1884"),),
                    ),
                    EventBlock(tag="OCCU", value="farmer", citations=(Citation("S2", 2),)),
                ),
                married_names=("Seoane",),
            ),
            PersonRecord(
                record="I2",
                uid="PER-2",
                name="Outeiro, Jacinto",
                events=(
                    EventBlock(
                        tag="DEAT",
                        date="1930",
                        place=None,
                        citations=(Citation("S1", 1),),
                    ),
                ),
            ),
        ),
        families=(
            FamilyRecord(
                record="F1",
                husband="I1",
                wife="I2",
                children=("I3",),
                marriages=(EventBlock(tag="MARR", date="1879", place="Pontevedra"),),
                citations=(Citation("S2", 0),),
            ),
        ),
        sources=(
            SourceRecord(
                record="S1",
                uid="SRC-1",
                title="Parish register of Santiago",
                published="1884",
            ),
            SourceRecord(record="S2", uid="SRC-2", title="Civil index card"),
        ),
        media=(
            MediaRecord(
                record="O1",
                uid="MED-1",
                location="https://archive.example/scan-41.jpg",
                mime_type="image/jpeg",
            ),
        ),
    )


def test_two_exports_of_the_same_document_are_the_same_bytes() -> None:
    assert render_document(_document()) == render_document(_document())


def test_the_file_carries_no_clock_and_no_timestamp() -> None:
    data = render_document(_document())
    assert b"CHAN" not in data
    assert not any(word in data.decode() for word in ("TODAY", "NOW"))
    assert data.decode().count("2 VERS 5.5.1") == 1


def test_record_pointers_are_syntax_not_escaped_text() -> None:
    """`2 SOUR @S1@` is a pointer; `&#S1&#` is a free-text citation, and the importer
    would re-create a source from it."""
    data = render_document(_document()).decode()
    assert "SOUR @S1@" in data
    assert "HUSB @I1@" in data
    assert "CHIL @I3@" in data
    assert "&#I1&#" not in data


def test_an_unasserted_quality_writes_no_quay_and_an_asserted_one_writes_its_number() -> None:
    """SPEC §12: NULL must stay distinguishable from 1. `QUAY 1` means "data unstated"; writing it
    where nobody judged anything would put a quality on a citation that has none."""
    lines = render_document(_document()).decode().splitlines()
    assert "3 QUAY 2" in lines  # the occupation citation, quoted at level 2
    assert "2 QUAY 0" in lines  # the family citation's stated quality
    baptism = lines.index("2 SOUR @S1@")
    assert "QUAY" not in lines[baptism + 1]


def test_special_characters_survive_the_round_trip_through_the_reader() -> None:
    """The escape table has four entries; a value must come back intact through it."""
    for value in (
        "Aurora Nuñez",
        "https://archive.example/scan-41.jpg",
        "born: 1884\n died: 1930",
    ):
        assert unescape_value(escape_value(value)) == value
    assert escape_value("a@b/c") == "a&#b&/c"
    assert escape_value("a&#b") == "a&#b" and unescape_value("a&#b") == "a@b"
    # `&#` in a value is the format's own ambiguity: it can only mean `@`.


def test_every_line_fits_in_255_characters_and_long_text_continues_with_conc() -> None:
    long = "line one\n" + "x" * 400 + "\n" + "y" * 400
    document = ExportDocument(
        persons=(
            PersonRecord(
                record="I1",
                uid="PER-1",
                name="Long, Witness",
                events=(EventBlock(tag="BIRT", citations=(Citation("S1", 3, long),)),),
            ),
        ),
        sources=(SourceRecord(record="S1", uid="SRC-1", title="A register"),),
    )
    data = render_document(document)
    for line in data.decode().splitlines():
        assert len(line) <= MAX_LINE, line

    parsed = parse(tokenize(data))
    record = next(r for r in parsed.records if r.tag == "INDI")
    quoted = [line.value for line in record.lines if line.tag == "TEXT"]
    continuation = [line.value for line in record.lines if line.tag == "CONC"]
    assert len(continuation) >= 2
    # Reassembling the folded value must return the text the database held, newlines included.
    index = next(i for i, line in enumerate(record.lines) if line.tag == "TEXT")
    assert quoted[0] + _folded_value(record.lines, index) == long


def test_wrapping_never_cuts_an_escape_sequence_in_half() -> None:
    """A newline inside a long quote becomes `_X_`. If the split landed inside the sequence,
    the reader would fold back a literal `_` plus `X_` and the witness text would change shape."""
    long = ("a" * 250 + "\n") * 6
    document = ExportDocument(
        persons=(
            PersonRecord(
                record="I1",
                uid="PER-1",
                name="Wrapped, Text",
                events=(EventBlock(tag="BIRT", citations=(Citation("S1", 1, long),)),),
            ),
        ),
        sources=(SourceRecord(record="S1", uid="SRC-1", title="Register"),),
    )
    data = render_document(document)
    for line in data.decode().splitlines():
        assert len(line) <= MAX_LINE
        assert not line.rstrip().endswith(("_R", "_X", "&"))

    parsed = parse(tokenize(data))
    record = next(r for r in parsed.records if r.tag == "INDI")
    index = next(i for i, line in enumerate(record.lines) if line.tag == "TEXT")
    assert (record.lines[index].value or "") + _folded_value(record.lines, index) == long


def test_a_family_record_has_no_uid_line() -> None:
    """A family is not a row in this model, so there is no id to anchor it to (mapping doc §3)."""
    data = render_document(_document()).decode()
    family = [line for line in data.splitlines() if line.startswith("0 @F1@ FAM")]
    assert family
    assert "_UID" not in data.split("0 @F1@ FAM")[1].split("0 @S1@")[0]


def test_the_head_declares_the_producer_the_importer_reads_as_a_provider() -> None:
    """Mapping doc §1: HEAD > SOUR is the maker of the file, never a citation."""
    parsed = parse(tokenize(render_document(_document())))
    head = parsed.records[0]
    assert head.tag == "HEAD"
    assert any(line.tag == "SOUR" and (line.value or "") == "Genealogy Pro" for line in head.lines)


def test_a_tag_with_no_value_writes_the_tag_and_nothing_after_it() -> None:
    """`1 NAME` with a trailing space is not a line 5.5.1 readers should be handed."""
    document = ExportDocument(
        persons=(PersonRecord(record="I1", uid="PER-1", name="", given_name="", surname=""),),
        families=(),
        sources=(SourceRecord(record="S1", uid="SRC-1", title=""),),
        media=(),
    )
    lines = render_document(document).decode().splitlines()
    assert "1 NAME" in lines
    assert not any(line.rstrip() != line for line in lines)


def test_records_are_written_in_pointer_order_and_census_their_own_count() -> None:
    document = _document()
    data = render_document(document).decode()
    level_zero = [line for line in data.splitlines() if line.startswith("0 ")]
    assert [line.split()[1] for line in level_zero] == [
        "HEAD",
        "@I1@",
        "@I2@",
        "@F1@",
        "@S1@",
        "@S2@",
        "@O1@",
        "TRLR",
    ]
    assert document.record_count() == len(level_zero)

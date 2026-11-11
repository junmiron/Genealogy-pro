"""Redaction is a rule with a report, and both halves are tested (Task 2.1, AD-13).

The tests check three things at once: what is removed from the record, that the record still says
who it is, and that the file the writer produces actually reflects the removal — a rule that strips
fields in memory but leaves them in the bytes is no rule at all.
"""

from __future__ import annotations

from typing import Final

from genealogy_pro.domain.enums import TriState
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.serialize.writer import (
    Citation,
    EventBlock,
    ExportDocument,
    FamilyRecord,
    PersonRecord,
    render_document,
)
from genealogy_pro.gedcom.tokenizer import tokenize
from genealogy_pro.privacy.living import judgement_from_record
from genealogy_pro.privacy.redact import (
    FAMILY_NOTE,
    WITHHELD_NOTE,
    redact_document,
    redact_person,
)

UID: Final[str] = "PER-00000000-0000-7000-8000-000000000001"


def person(events: tuple[EventBlock, ...] = (), married: tuple[str, ...] = ()) -> PersonRecord:
    return PersonRecord(
        record="I1",
        uid=UID,
        name="Muñoz, Juana",
        given_name="Juana",
        surname="Muñoz",
        sex="F",
        events=events,
        married_names=married,
    )


BIRTH: Final[EventBlock] = EventBlock(
    tag="BIRT",
    date="12 MAY 1931",
    place="A Coruña",
    citations=(Citation(source_record="S1", quality=3, text="born 12 May 1931"),),
)


def test_a_living_person_keeps_name_and_key_and_loses_every_date() -> None:
    record = person((BIRTH,), ("Lions",))
    result = redact_person(record, judgement_from_record(UID, "Muñoz, Juana", TriState.YES))
    record = result.record
    assert record.events == ()
    assert record.married_names == ()
    assert record.name == "Muñoz, Juana"
    assert record.uid == UID
    assert record.record == "I1"
    assert record.note == WITHHELD_NOTE
    assert result.events == 1
    assert result.citations == 1
    assert result.applied


def test_the_note_says_what_was_withheld_and_how_to_get_it_back() -> None:
    assert "flagged living" in WITHHELD_NOTE
    assert "--include-living" in WITHHELD_NOTE


def test_a_person_the_rule_cannot_place_is_written_in_full() -> None:
    original = person((BIRTH,))
    for verdict in (TriState.NO, TriState.UNKNOWN):
        result = redact_person(original, judgement_from_record(UID, "A", verdict))
        assert result.record is original
        assert not result.applied
        assert result.withheld == ()


def test_withheld_fields_name_only_what_was_actually_there() -> None:
    only_dates = person((BIRTH,))
    result = redact_person(only_dates, judgement_from_record(UID, "A", TriState.YES))
    assert "married surnames" not in result.withheld
    assert "event dates" in result.withheld

    only_names = person((), ("Lions",))
    result = redact_person(only_names, judgement_from_record(UID, "A", TriState.YES))
    assert result.withheld == ("married surnames",)
    assert result.events == 0


def test_a_person_with_nothing_to_withhold_is_still_marked_as_living() -> None:
    result = redact_person(person(), judgement_from_record(UID, "A", TriState.YES))
    assert result.withheld == ()
    assert result.applied
    assert result.record.note == WITHHELD_NOTE


def test_redaction_is_matched_by_key_not_by_position() -> None:
    document = ExportDocument(
        persons=(
            PersonRecord(record="I1", uid="PER-a", name="First"),
            PersonRecord(record="I2", uid="PER-b", name="Second"),
        )
    )
    judgements = (
        judgement_from_record("PER-b", "Second", TriState.YES),
        judgement_from_record("PER-a", "First", TriState.NO),
    )
    redacted, applied = redact_document(document, judgements)
    assert redacted.persons[0].note is None
    assert redacted.persons[1].note == WITHHELD_NOTE
    assert len(applied) == 1
    assert applied[0].label == "Second"


def test_a_person_no_judgement_covers_is_left_alone() -> None:
    document = ExportDocument(persons=(PersonRecord(record="I1", uid="PER-a", name="First"),))
    redacted, applied = redact_document(document, ())
    assert redacted.persons == document.persons
    assert applied == ()


def test_a_living_persons_marriage_is_stripped_from_the_family_too() -> None:
    # The back door is the real one: the date sits on FAM, not on INDI.
    document = ExportDocument(
        persons=(
            PersonRecord(record="I1", uid="PER-a", name="Living, Person"),
            PersonRecord(record="I2", uid="PER-b", name="Dead, Person"),
        ),
        families=(
            FamilyRecord(
                record="F1",
                husband="I2",
                wife="I1",
                children=("I1",),
                marriages=(
                    EventBlock(
                        tag="MARR",
                        date="1955",
                        place="Cambados",
                        citations=(Citation(source_record="S1"),),
                    ),
                ),
                citations=(Citation(source_record="S1", text="the marriage register"),),
            ),
        ),
    )
    redacted, applied = redact_document(
        document, (judgement_from_record("PER-a", "Living, Person", TriState.YES),)
    )
    family = redacted.families[0]
    assert family.husband == "I2" and family.wife == "I1"
    assert family.marriages[0].date is None
    assert family.marriages[0].place is None
    assert family.marriages[0].citations == ()
    assert family.citations == ()
    assert family.note == FAMILY_NOTE
    assert len(applied) == 1


def test_a_family_of_people_who_are_not_living_is_written_in_full() -> None:
    document = ExportDocument(
        persons=(PersonRecord(record="I1", uid="PER-a", name="Dead, Person"),),
        families=(
            FamilyRecord(
                record="F1",
                husband=None,
                wife="I1",
                marriages=(EventBlock(tag="MARR", date="1901", place="Ferrol"),),
            ),
        ),
    )
    redacted, applied = redact_document(
        document, (judgement_from_record("PER-a", "Dead, Person", TriState.NO),)
    )
    assert redacted.families == document.families
    assert applied == ()


def test_the_bytes_of_a_redacted_file_say_who_and_no_more() -> None:
    record = redact_person(
        person((BIRTH,), ("Lions",)), judgement_from_record(UID, "A", TriState.YES)
    ).record
    data = render_document(ExportDocument(persons=(record,)))
    tags = [line.tag for line in tokenize(data).lines]
    assert "NOTE" in tags
    assert "BIRT" not in tags
    assert "NAME" in tags
    assert "_UID" in tags
    # A round trip proves the note is a line the importer can read, not a stray string.
    reimported = parse(tokenize(data))
    assert len(reimported.records) >= 2  # HEAD plus the person

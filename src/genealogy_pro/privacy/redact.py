"""What a living person's record may leave the machine as (Task 2.1, AD-13).

Redaction is one rule applied at one place, so that two export surfaces cannot disagree about the
same person: a record for someone flagged living keeps the name and the relationships, and loses
every dated or located detail. That is the shape a family tree survives — the structure stays, the
private particulars do not — and it is the shape MyHeritage and Ancestry exports use, so a redacted
file re-imports into the tree the relative already has.

What is withheld, exactly:

* every event on the person: birth, death, residence, migration, occupation, with their dates,
  places and quoted citations;
* married surnames (`_MARNM`), which are name variants tied to a lifetime;
* nothing else. The `_UID` stays, because a redacted file that re-imports as new people is a
  corruption event, and the family links stay, because a tree without them is not a tree.

The rule reports what it removed rather than performing it silently. A researcher who sees
"3 people redacted" and no list cannot tell whether the tool dropped a great-grandmother or a
great-grandchild.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Final

from genealogy_pro.gedcom.serialize.writer import (
    EventBlock,
    ExportDocument,
    FamilyRecord,
    PersonRecord,
)
from genealogy_pro.privacy.living import LivingJudgement

#: What any surface prints in place of a quotation AD-13 withholds. Named once, in the
#: privacy layer, so a report, a draft package and a GEDCOM file cannot drift into three
#: different explanations of the same decision.
QUOTATION_WITHHELD: Final[str] = (
    "Quotation withheld: this person is flagged living (AD-13). The document is named so the "
    "source can still be looked up; `gpro gedcom export --include-living` writes the detail."
)

#: The note the writer puts on a redacted record. Written in the file itself, so the redaction is
#: visible to whoever receives it and not only to the tool that made it.
WITHHELD_NOTE: Final[str] = (
    "Details withheld: this person is flagged living. The relationship is kept so the tree "
    "still connects; the dates, places and quoted evidence are not (AD-13). Use "
    "gpro gedcom export --include-living to write them."
)

#: The note on a family whose marriage detail a living person's privacy removed. Same reasoning as
#: the person note: an empty event block looks like a gap in the record, and a gap is something a
#: receiving tree will try to fill in from elsewhere.
FAMILY_NOTE: Final[str] = (
    "Marriage date and place withheld: a member of this family is flagged living (AD-13)."
)

#: The parts of a person record a living person does not travel with. Named here so the export
#: report and the withheld note can never list different things.
WITHHELD_FIELDS: Final[tuple[str, ...]] = (
    "event dates",
    "event places",
    "quoted citations",
    "married surnames",
)


@dataclass(frozen=True, slots=True)
class Redaction:
    """One person's record as it may be written, plus what was taken out of it."""

    record: PersonRecord
    label: str
    withheld: tuple[str, ...]
    #: How many dated events and citations the person lost, for the report's count.
    events: int
    citations: int
    #: True whenever the rule fired, even on a person with no dated events at all: the record
    # still carries the note that says why the detail is missing.
    applied: bool


def _withheld_fields(record: PersonRecord) -> tuple[str, ...]:
    """Only the parts this particular record actually had.

    A report that claims "event dates withheld" for somebody with no events is a report nobody
    can check. SPEC §6 rule 2 makes the same argument about citations: a claim a reader cannot
    verify against the record is worth nothing, whatever it is attached to.
    """
    fields: list[str] = []
    if record.events:
        fields.extend(("event dates", "event places", "quoted citations"))
    if record.married_names:
        fields.append("married surnames")
    return tuple(fields)


def redact_person(record: PersonRecord, judgement: LivingJudgement) -> Redaction:
    """Return the record a living person may travel as, and say what it lost.

    A person the rule could not place (`unknown`) is returned unchanged: withholding detail from
    somebody the records cannot date is guessing, and the export reports the undecidable people
    instead of deciding for them.
    """
    if not judgement.redact:
        return Redaction(record, judgement.label, (), 0, 0, False)

    stripped = PersonRecord(
        record=record.record,
        uid=record.uid,
        name=record.name,
        given_name=record.given_name,
        surname=record.surname,
        sex=record.sex,
        events=(),
        married_names=(),
        note=WITHHELD_NOTE,
    )
    return Redaction(
        record=stripped,
        label=judgement.label,
        withheld=_withheld_fields(record),
        events=len(record.events),
        citations=sum(len(event.citations) for event in record.events),
        applied=True,
    )


def redact_document(
    document: ExportDocument, judgements: Sequence[LivingJudgement]
) -> tuple[ExportDocument, tuple[Redaction, ...]]:
    """Apply the rule to a whole document, in the order the records were read.

    `judgements` are matched by person id, not by position: the export reads people in id order and
    the caller may have derived the flags from a different query, and pairing by index would redact
    the wrong person the moment the two orders differ.

    Families are part of the rule, not an afterthought. A living person's birth date is stripped
    from their own record, but a marriage date sits on the family record -- so a redaction that
    touched only `INDI` records would leave a living person's wedding in the file by the back door.
    """
    by_id = {judgement.person_id: judgement for judgement in judgements}

    persons: list[PersonRecord] = []
    applied: list[Redaction] = []
    living_pointers: set[str] = set()
    for record in document.persons:
        judgement = by_id.get(record.uid)
        if judgement is None or not judgement.redact:
            persons.append(record)
            continue
        result = redact_person(record, judgement)
        persons.append(result.record)
        applied.append(result)
        living_pointers.add(record.record)

    families: list[FamilyRecord] = []
    for family in document.families:
        members = {family.husband, family.wife, *family.children}
        if not members & living_pointers:
            families.append(family)
            continue
        families.append(
            FamilyRecord(
                record=family.record,
                husband=family.husband,
                wife=family.wife,
                children=family.children,
                marriages=tuple(
                    EventBlock(tag=marriage.tag, value=marriage.value)
                    for marriage in family.marriages
                ),
                citations=(),
                note=FAMILY_NOTE,
            )
        )

    return replace(document, persons=tuple(persons), families=tuple(families)), tuple(applied)

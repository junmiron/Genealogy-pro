"""Reading a database into a GEDCOM document (Task 1.16; SPEC §14 acceptance 6).

`gedcom/serialize/writer.py` turns records into bytes. This module is the reading half: it decides
what a file may say and, just as loudly, what it cannot say. SPEC §14 acceptance 6 is not satisfied
by a file that re-imports cleanly; it is satisfied by a file that re-imports cleanly *and* names
every part of the research model GEDCOM has no tag for. An export that drops the audit trail in
silence is a data-loss event dressed as a feature.

Four rules shape what gets written:

* **Only live rows.** A tombstoned person, source, extract or conclusion supports nothing (SPEC §6
  rule 4), so it is not written, and the number left out is reported: "your export has three fewer
  people than your database" has to be explainable.
* **Only what this tool can read back is claimed as carried.** A conclusion written as an event tag
  the reader does not parse yet (`OCCU`, `IMIG` -- mapping doc §11) is still written, because other
  consumers read it, but it is counted under "written, not read back" so nobody mistakes a valid
  GEDCOM event for a round trip.
* **One family record per stated couple.** A GEDCOM `FAM` is a couple and their children, and the
  importer reconstructs one parentage conclusion per child from it (mapping doc §3). Competing sets
  of parents name different couples, so they stay different records (SPEC §4). A `parent` role that
  states no position has nowhere honest to go in a format with only `HUSB` and `WIFE`: it takes the
  first free slot and is counted in the report rather than presented as a stated fact.
* **A living person travels as a name and a link, nothing else.** `privacy/redact.py` strips the
  dates, places and quoted evidence from anyone the record flags living (AD-13), and the report says
  who and how much. The flag is read from the row, never inferred from today's date: an export that
  redacted a person because of the calendar would be a different file next month.
* **Identity is explicit.** Every person, source and image carries `_UID` equal to its database id,
  and those keys are registered under the producing provider in `external_ref`, because a re-import
  can anchor only on a producer key (mapping doc §4). Without that registration, re-importing an
  export duplicates every person in the tree. Family records get no key: a GEDCOM family is not a
  row in this model, and the importer already keys a family by the people in it (mapping doc §3).
"""

from __future__ import annotations

import dataclasses
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from genealogy_pro.app.privacy_view import export_judgements
from genealogy_pro.domain.entities import Provider
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, LineageRole, ProviderKind, TriState
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.gedcom.serialize.writer import (
    PRODUCER,
    Citation,
    EventBlock,
    ExportDocument,
    FamilyRecord,
    MediaRecord,
    PersonRecord,
    SourceRecord,
    render_document,
)
from genealogy_pro.privacy.redact import Redaction, redact_document
from genealogy_pro.storage.repositories import ExternalRefRepository, ProviderRepository

#: Claim types written as event blocks on a person. The order is fixed, so the same database always
#: produces the same bytes (SPEC §12 "deterministic export").
_EVENT_TAGS: Final[dict[ClaimType, str]] = {
    ClaimType.BIRTH: "BIRT",
    ClaimType.DEATH: "DEAT",
    ClaimType.RESIDENCE: "RESI",
    ClaimType.MIGRATION: "IMIG",
    ClaimType.OCCUPATION: "OCCU",
}
#: The event tags this tool's own reader turns back into claims today (mapping doc §11).
_READ_BACK_TAGS: Final[frozenset[str]] = frozenset({"BIRT", "DEAT", "RESI"})
#: Conclusions that become a family record rather than an event on a person.
_LINEAGE_TYPES: Final[frozenset[ClaimType]] = frozenset(
    {ClaimType.PARENT_CHILD, ClaimType.MARRIAGE}
)

_LIVE_PERSONS_SQL: Final[str] = """
SELECT id, normalized_name, given_name, surname, sex, living
  FROM person
 WHERE tombstoned_at IS NULL
 ORDER BY id
"""

#: Every conclusion on record, rejected ones included: the researcher decided against a rejected
#: row (SPEC §6 rule 1), so it stays here but does not travel to another tree.
_ALL_CLAIMS_SQL: Final[str] = """
SELECT id, claim_type, subject_person_id, status, value, event_date, place_id
  FROM claim
 WHERE tombstoned_at IS NULL
 ORDER BY id
"""

#: The people a lineage or marriage conclusion names. Retired people are left out because a pointer
#: to a record that is not in the file is a dangling reference the parser reports as an error.
_CLAIM_ROLES_SQL: Final[str] = """
SELECT r.claim_id, r.person_id, r.role
  FROM claim_role r
  JOIN claim c ON c.id = r.claim_id
  JOIN person p ON p.id = r.person_id
 WHERE c.tombstoned_at IS NULL
   AND p.tombstoned_at IS NULL
 ORDER BY r.claim_id, r.person_id, r.role
"""

#: Every extract a live, still-standing conclusion rests on. Ordered by content rather than by the
#: ids minted at capture, so two databases answering the same question in a different insertion
#: order export the same file.
_SUPPORTS_SQL: Final[str] = """
SELECT cs.claim_id, s.id AS source_id, e.extracted_text, cs.quality
  FROM claim_support cs
  JOIN evidence e ON e.id = cs.evidence_id
  JOIN source s ON s.id = e.source_id
  JOIN claim c ON c.id = cs.claim_id
 WHERE cs.removed_at IS NULL
   AND e.tombstoned_at IS NULL
   AND s.tombstoned_at IS NULL
   AND c.tombstoned_at IS NULL
   AND c.status <> :rejected
 ORDER BY cs.claim_id, s.title, e.extracted_text, cs.quality
"""

_LIVE_SOURCES_SQL: Final[str] = """
SELECT id, title, created_or_published
  FROM source
 WHERE tombstoned_at IS NULL
 ORDER BY id
"""

_LIVE_MEDIA_SQL: Final[str] = """
SELECT id, path, url, mime_type
  FROM media_object
 WHERE tombstoned_at IS NULL
 ORDER BY id
"""

#: A married surname is the one name variant GEDCOM can express (mapping doc §2); the others are
#: reported as losses.
_LIVE_VARIANTS_SQL: Final[str] = """
SELECT person_id, variant_name, kind
  FROM name_variant
 WHERE tombstoned_at IS NULL
 ORDER BY person_id, variant_name
"""

#: Rows this file has no tag for: (table, where, item, why it cannot travel, where it does live).
#: Every count is of rows that exist and were not written, so each line is checkable with a query.
_LOSS_QUERIES: Final[tuple[tuple[str, str, str, str, str], ...]] = (
    (
        "person",
        "tombstoned_at IS NOT NULL",
        "retired people",
        "a retired row supports nothing, so writing it would put a dead person in somebody's tree",
        "gpro db backup keeps the whole history (SPEC §12)",
    ),
    (
        "source",
        "tombstoned_at IS NOT NULL",
        "retired documents",
        "a retired document is no longer evidence, and GEDCOM has no tag for 'withdrawn'",
        "the citation and its retirement reason stay here",
    ),
    (
        "evidence",
        "tombstoned_at IS NOT NULL",
        "retired extracts",
        "the text was quoted once and withdrawn; re-writing it would re-quote a withdrawn witness",
        "gpro chain and gpro db backup carry the quotation and the withdrawal",
    ),
    (
        "claim",
        "status = 'REJECTED' AND tombstoned_at IS NULL",
        "rejected conclusions",
        "GEDCOM has no way to say 'we checked this and decided it is wrong'",
        "gpro chain <claim> shows the decision and the reason",
    ),
    (
        "claim",
        "tombstoned_at IS NOT NULL",
        "retired conclusions",
        "a retired row supports nothing, so writing it would put a dead claim in somebody's tree",
        "gpro db backup keeps the whole history (SPEC §12)",
    ),
    (
        "claim",
        "tombstoned_at IS NULL AND subject_person_id IN"
        " (SELECT id FROM person WHERE tombstoned_at IS NOT NULL)",
        "conclusions about a retired person",
        "the conclusion still stands in this database, but the person it is about has been"
        " retired, and a GEDCOM pointer to a record this file does not contain is a broken link",
        "gpro db backup keeps both halves",
    ),
    (
        "claim",
        "tombstoned_at IS NULL AND claim_type = 'identity_match'",
        "identity-match conclusions",
        "GEDCOM has no tag for 'these two records are the same person'",
        "the person page lists them; gpro db backup carries them",
    ),
    (
        "name_variant",
        "tombstoned_at IS NULL AND kind <> 'married'",
        "name variants that are not a married surname",
        "5.5.1 carries one name variant, `_MARNM`; a nickname, an alternate spelling or a"
        " translated name has no tag to sit on",
        "the person page lists them; gpro db backup carries them",
    ),
    (
        "claim",
        "tombstoned_at IS NULL AND (score IS NOT NULL OR band IS NOT NULL)",
        "verdicts, scores and confidence bands",
        "GEDCOM carries no verdict and no gradation of confidence: a foreign consumer sees a bare"
        " statement, and this tool recovers the verdict only through its own _UID key",
        "gpro chain <claim> prints the band and the five components in words",
    ),
    (
        "claim_score_component",
        "1=1",
        "score components",
        "the five parts of a confidence score are this tool's model of proof, not GEDCOM fields",
        "gpro chain <claim> prints them in words",
    ),
    (
        "provenance_log",
        "1=1",
        "audit-trail entries",
        "GEDCOM has no audit trail; CHAN describes a record, not a research decision",
        "gpro db backup is the lossless copy of the log",
    ),
    (
        "contradiction",
        "tombstoned_at IS NULL",
        "filed contradictions",
        "GEDCOM cannot represent two sources disagreeing; both sides would land as events",
        "gpro conflicts keeps them, sided and rated by severity",
    ),
    (
        "hypothesis",
        "tombstoned_at IS NULL",
        "competing explanations",
        "there is no GEDCOM construct for 'two explanations, neither decided'",
        "gpro conflicts and the person page hold them",
    ),
    (
        "proposed_evidence",
        "1=1",
        "machine suggestions awaiting review",
        "a model's suggestion is not evidence yet (SPEC §6 rule 1), so it must not reach another"
        " tree as though it were",
        "gpro review queue is the only place a proposal may be decided",
    ),
    (
        "place",
        "tombstoned_at IS NULL",
        "resolved places and their jurisdiction chains",
        "PLAC is free text: an authority id, a dated parent jurisdiction and coordinates have no"
        " tag",
        "the place label travels as text; the chain stays here",
    ),
    (
        "place_candidate",
        "1=1",
        "unresolved place strings",
        "the resolution queue is local work, not a record",
        "the place queue works on them here",
    ),
    (
        "jurisdiction_assertion",
        "1=1",
        "dated jurisdiction assertions",
        "a PLAC line names one place at one time; a chain of parents with from/to years has no tag",
        "the chain stays here and is read by the place resolver",
    ),
    (
        "media_link",
        "tombstoned_at IS NULL",
        "photograph-to-record associations",
        "an OBJE record has no owner in 5.5.1: the link between an image and a person is not part"
        " of the format (mapping doc §11)",
        "the images travel as OBJE records; the association stays here",
    ),
    (
        "transcript_segment",
        "1=1",
        "transcript segments with per-segment confidence",
        "GEDCOM has no transcription layer; a segment is a research artefact, not a record",
        "gpro db backup carries the segments and their confidences",
    ),
    (
        "associate",
        "1=1",
        "FAN-network participants (witnesses, godparents, neighbours)",
        "no GEDCOM tag names a witness on a baptism outside the event block itself",
        "the witness extracts travel as citation text; the network stays here",
    ),
    (
        "research_question",
        "1=1",
        "research questions",
        "GEDCOM describes what is known, not what somebody is trying to find out",
        "gpro db backup",
    ),
    (
        "research_task",
        "1=1",
        "scheduled research tasks",
        "no tag for a to-do",
        "gpro db backup",
    ),
    (
        "evidence",
        "tombstoned_at IS NULL AND confidence IS NOT NULL",
        "per-extract confidence values",
        "GEDCOM has no field for how certain a quoted line is",
        "gpro chain names the band in words",
    ),
    (
        "claim_support",
        "removed_at IS NULL AND analysis_note <> ''",
        "notes on why an extract supports a conclusion",
        "a citation can carry text, not an analyst's judgement about that text",
        "the note stays with the claim here",
    ),
    (
        "source",
        "tombstoned_at IS NULL",
        "source citations, quality tiers, shelfmarks, record URLs, language and record type",
        "QUAY rates one citation, not a document's place in the evidence hierarchy (mapping doc"
        " §5), and a SOUR record carries a title and a date, not a shelfmark, a homepage or a"
        " language",
        "the citation written here is what a reader needs to find the document; the tier and the"
        " derivation chain survive only through the _UID key, in this database",
    ),
    (
        "source",
        "tombstoned_at IS NULL",
        "source retrieval timestamps",
        "GEDCOM has no field for the day a record was read",
        "gpro chain shows when each witness was retrieved",
    ),
    (
        "source_derivation",
        "removed_at IS NULL",
        "root-original links between records",
        "independence is counted in originals, and GEDCOM has no way to say one record is a copy"
        " of another",
        "gpro chain counts distinct originals from these links",
    ),
    (
        "person",
        "tombstoned_at IS NULL AND living <> 'unknown'",
        "living/not-living flags",
        "GEDCOM has no living flag; the absence of a death record is not the same as a living"
        " person",
        "the death event, when there is one, is written",
    ),
    (
        "external_ref",
        "1=1",
        "producer identity keys minted by other trees",
        "only _UID is written, and only by this tool; a key another site minted has no GEDCOM tag",
        "the original keys stay here, so that site's file still matches on the next import",
    ),
    (
        "media_object",
        "tombstoned_at IS NULL AND (url IS NOT NULL OR path IS NOT NULL)",
        "the producer's photo display tags",
        "a media record rebuilt from the model carries the file, its type and its _UID only: "
        "how the exporting site cropped, positioned, sized or linked an image (_PHOTO_RIN, "
        "_MEDI, _POSITION, _CUTOUT, _FILESIZE, _PARENTPHOTO, _PERSONALPHOTO, _PARENTRIN) is "
        "display metadata that never entered the research model (mapping doc §10)",
        "the export you imported still holds them line for line; the media viewer here shows "
        "the file, its type and its transcription",
    ),
)


@dataclass(frozen=True, slots=True)
class LossEntry:
    """One thing the database holds that this file cannot carry, and where to find it instead."""

    item: str
    count: int
    reason: str
    remedy: str


@dataclass(frozen=True, slots=True)
class ExportResult:
    """The document, what went into it, and what had to be left out."""

    document: ExportDocument
    data: bytes
    persons: int
    families: int
    sources: int
    media: int
    conclusions: int
    citations: int
    events: int
    events_not_read_back: int
    unpositioned_parents: int
    parents_left_out: int
    lineage_without_a_family: int
    families_without_marriage: int
    living_persons: int
    #: People whose detail this file withheld, with what was withheld (AD-13).
    redactions: tuple[Redaction, ...]
    #: Families stripped of their marriage detail because a member is living.
    redacted_families: int
    #: People the living rule could not place: exported in full, and named in the report.
    undecidable_persons: int
    identity_keys: int
    losses: tuple[LossEntry, ...]

    def lines(self) -> int:
        """Physical lines in the file: the number a researcher can count on screen."""
        return self.data.count(b"\n")

    def held_back(self) -> int:
        """Rows the database has and the file does not."""
        return sum(entry.count for entry in self.losses if entry.count)


@dataclass(slots=True)
class _Couple:
    """A stated pair of parents or spouses, with the children and marriages attributed to it."""

    husband: str | None
    wife: str | None
    children: list[str]
    marriages: list[EventBlock]
    citations: list[Citation]
    unpositioned: int = 0
    extra_people: int = 0


@dataclass(frozen=True, slots=True)
class _Corpus:
    """The live rows, with a record pointer assigned to every one of them."""

    persons: tuple[sqlite3.Row, ...]
    sources: tuple[sqlite3.Row, ...]
    media: tuple[sqlite3.Row, ...]
    live: tuple[sqlite3.Row, ...]
    pointers: dict[str, str]
    supports: dict[str, tuple[Citation, ...]]
    roles: dict[str, tuple[tuple[str, str], ...]]
    place_labels: dict[str, str]
    married: dict[str, tuple[str, ...]]


def read_corpus(conn: sqlite3.Connection) -> _Corpus:
    """Read the live half of the database and mint the pointers the file will use.

    Pointers are assigned in sorted-id order, which is why two exports of the same database are the
    same bytes: nothing here depends on insertion order or on the clock.
    """
    persons = tuple(conn.execute(_LIVE_PERSONS_SQL))
    sources = tuple(conn.execute(_LIVE_SOURCES_SQL))
    media = tuple(row for row in conn.execute(_LIVE_MEDIA_SQL) if row["url"] or row["path"])
    pointers: dict[str, str] = {}
    for index, person in enumerate(persons, start=1):
        pointers[person["id"]] = f"I{index}"
    for index, source in enumerate(sources, start=1):
        pointers[source["id"]] = f"S{index}"
    for index, object_row in enumerate(media, start=1):
        pointers[object_row["id"]] = f"O{index}"

    live = tuple(
        claim
        for claim in conn.execute(_ALL_CLAIMS_SQL)
        if claim["status"] != ClaimStatus.REJECTED.value
    )
    live_ids = {claim["id"] for claim in live}

    # The query already drops retired and rejected conclusions, so every row here belongs to a
    # conclusion that is in the file.
    supports: dict[str, list[Citation]] = defaultdict(list)
    for row in conn.execute(_SUPPORTS_SQL, {"rejected": ClaimStatus.REJECTED.value}):
        supports[row["claim_id"]].append(
            Citation(
                source_record=pointers[row["source_id"]],
                quality=row["quality"],
                text=row["extracted_text"],
            )
        )

    roles: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for row in conn.execute(_CLAIM_ROLES_SQL):
        if row["claim_id"] in live_ids:
            roles[row["claim_id"]].append((pointers[row["person_id"]], row["role"]))

    place_labels = {
        row["id"]: row["label"]
        for row in conn.execute(
            "SELECT id, label FROM place WHERE tombstoned_at IS NULL ORDER BY id"
        )
    }
    married: dict[str, list[str]] = defaultdict(list)
    for row in conn.execute(_LIVE_VARIANTS_SQL):
        if row["kind"] == "married" and row["person_id"] in pointers:
            married[row["person_id"]].append(row["variant_name"])

    return _Corpus(
        persons=persons,
        sources=sources,
        media=media,
        live=live,
        pointers=pointers,
        supports={key: tuple(value) for key, value in supports.items()},
        roles={key: tuple(value) for key, value in roles.items()},
        place_labels=place_labels,
        married={key: tuple(value) for key, value in married.items()},
    )


def _event_block(
    event_date: str | None,
    claim_type: ClaimType,
    value: str,
    place: str,
    citations: tuple[Citation, ...],
) -> EventBlock:
    """An event as GEDCOM writes it: the job on the tag, the place under PLAC.

    `OCCU` describes the job, not where it was done. Putting an occupation under `PLAC` would tell
    a reader somebody farmed a field called "farmer", and dropping the place would lose the one
    half of the claim GEDCOM can carry.
    """
    if claim_type is ClaimType.OCCUPATION:
        return EventBlock(
            tag="OCCU",
            date=event_date,
            value=value or None,
            place=place or None,
            citations=citations,
        )
    return EventBlock(
        tag=_EVENT_TAGS[claim_type],
        date=event_date,
        place=(value or place) or None,
        citations=citations,
    )


def _parents_from_roles(claim_id: str, corpus: _Corpus) -> tuple[str | None, str | None, list[str]]:
    """The couple a lineage conclusion states, and the people it names with no position."""
    husband: str | None = None
    wife: str | None = None
    spare: list[str] = []
    for pointer, role in corpus.roles.get(claim_id, ()):
        if role == LineageRole.FATHER.value:
            husband = pointer
        elif role == LineageRole.MOTHER.value:
            wife = pointer
        elif role != LineageRole.CHILD.value:
            spare.append(pointer)
    return husband, wife, spare


def _couple_for(
    claim: sqlite3.Row,
    couples: dict[frozenset[str], _Couple],
    corpus: _Corpus,
) -> tuple[_Couple | None, int, int]:
    """The family record this lineage conclusion belongs to.

    Returns (couple, roles given a slot they did not state, people named with nowhere to go). A
    `parent` role has no position to state, and a GEDCOM family has only `HUSB` and `WIFE`: it
    takes the first free slot and is counted for the report rather than presented as a stated
    fact (SPEC §12, mapping doc §6). A third parent has no slot at all and is not written.

    A couple is keyed by the *set* of its two people, not by which one landed in which tag, so a
    marriage conclusion and a parentage conclusion about the same pair end up in one record no
    matter what order the rows arrive in.
    """
    claim_id = claim["id"]
    husband, wife, spare = _parents_from_roles(claim_id, corpus)

    if claim["claim_type"] == ClaimType.MARRIAGE.value:
        subject = corpus.pointers[claim["subject_person_id"]]
        partners = [pointer for pointer in (husband, wife, *spare) if pointer]
        if len(partners) < 2 and subject not in partners:
            partners.append(subject)
        if len(partners) >= 2:
            key = frozenset(partners[:2])
            couple = couples.get(key)
            if couple is None:
                couple = _Couple(
                    husband=partners[0], wife=partners[1], children=[], marriages=[], citations=[]
                )
                couples[key] = couple
            return couple, 0, len(partners[2:])
        # No spouse named: the marriage belongs to a family this person is already in, if any.
        for couple in couples.values():
            if subject in (couple.husband, couple.wife):
                return couple, 0, 0
        return None, 0, 0

    placed = 0
    if wife is None and spare:
        wife = spare.pop(0)
        placed += 1
    if husband is None and spare:
        husband = spare.pop(0)
        placed += 1
    if husband is None and wife is None:
        return None, 0, 0

    key = frozenset(p for p in (husband, wife) if p is not None)
    couple = couples.get(key)
    if couple is None:
        couple = _Couple(husband=husband, wife=wife, children=[], marriages=[], citations=[])
        couples[key] = couple
    return couple, placed, len(spare)


def _event_pair(claim: sqlite3.Row, corpus: _Corpus) -> tuple[str, str]:
    """The claim's own text and the place it names, kept apart so each lands on its own tag."""
    return (claim["value"] or "", corpus.place_labels.get(claim["place_id"] or "", ""))


def _attach_lineage(
    claim: sqlite3.Row,
    claim_type: ClaimType,
    couples: dict[frozenset[str], _Couple],
    corpus: _Corpus,
) -> bool:
    """Write one lineage conclusion into a family. False when no family can hold it.

    Returns False when the conclusion names nobody who is in the file: a GEDCOM family needs two
    people, and the exporter will not invent the second one.
    """
    claim_id = claim["id"]
    if claim["subject_person_id"] not in corpus.pointers:
        return False
    couple, placed, extra = _couple_for(claim, couples, corpus)
    if couple is None:
        return False
    couple.unpositioned += placed
    couple.extra_people += extra
    citations = corpus.supports.get(claim_id, ())
    if claim_type is ClaimType.PARENT_CHILD:
        # Record level, because a lineage conclusion has no event to hang a citation on. Writing a
        # marriage's citations here too would put the same source twice in one file: once on the
        # family and once inside its MARR block.
        couple.citations.extend(
            citation for citation in citations if citation not in couple.citations
        )
        # A lineage conclusion names its child two ways: as its subject, and, when the writer
        # recorded one, as a `child` role. Both belong in the family's CHIL lines.
        child_pointers = [corpus.pointers[claim["subject_person_id"]]] + [
            named
            for named, role in corpus.roles.get(claim_id, ())
            if role == LineageRole.CHILD.value
        ]
        for pointer in child_pointers:
            if pointer not in couple.children:
                couple.children.append(pointer)
    else:
        value, place = _event_pair(claim, corpus)
        couple.marriages.append(
            EventBlock(
                tag="MARR",
                date=claim["event_date"],
                # A marriage's place is either its own claim value or the place row it points at;
                # 5.5.1 has one tag for both, and `PLAC` is where a reader looks.
                place=place or value or None,
                citations=citations,
            )
        )
    return True


def build_document(
    corpus: _Corpus, producer: str = PRODUCER
) -> tuple[ExportDocument, tuple[_Couple, ...], int]:
    """Assemble the records, the couples they came from, and the lineage claims with no family.

    Lineage is built in two passes: parentage first, because a marriage stated without a spouse
    ("Jacinto married in 1879") has nowhere to go until the family that person belongs to exists.
    """
    events: dict[str, list[EventBlock]] = defaultdict(list)
    couples: dict[frozenset[str], _Couple] = {}
    orphan_lineages = 0

    for claim in corpus.live:
        claim_id = claim["id"]
        if claim["subject_person_id"] not in corpus.pointers:
            continue
        claim_type = ClaimType(claim["claim_type"])
        if claim_type in _LINEAGE_TYPES:
            continue
        if claim_type in _EVENT_TAGS:
            events[corpus.pointers[claim["subject_person_id"]]].append(
                _event_block(
                    claim["event_date"],
                    claim_type,
                    *_event_pair(claim, corpus),
                    corpus.supports.get(claim_id, ()),
                )
            )

    for claim_type in (ClaimType.PARENT_CHILD, ClaimType.MARRIAGE):
        for claim in corpus.live:
            if ClaimType(claim["claim_type"]) is claim_type and not _attach_lineage(
                claim, claim_type, couples, corpus
            ):
                orphan_lineages += 1

    document = ExportDocument(
        persons=tuple(
            PersonRecord(
                record=corpus.pointers[person["id"]],
                uid=person["id"],
                name=person["normalized_name"],
                given_name=person["given_name"],
                surname=person["surname"],
                sex=person["sex"],
                events=tuple(events.get(corpus.pointers[person["id"]], ())),
                married_names=corpus.married.get(person["id"], ()),
            )
            for person in corpus.persons
        ),
        families=tuple(
            FamilyRecord(
                record=f"F{index}",
                husband=couple.husband,
                wife=couple.wife,
                children=tuple(couple.children),
                marriages=tuple(couple.marriages),
                citations=tuple(couple.citations),
            )
            for index, couple in enumerate(couples.values(), start=1)
        ),
        sources=tuple(
            SourceRecord(
                record=corpus.pointers[source["id"]],
                uid=source["id"],
                title=source["title"],
                published=source["created_or_published"],
            )
            for source in corpus.sources
        ),
        media=tuple(
            MediaRecord(
                record=corpus.pointers[object_row["id"]],
                uid=object_row["id"],
                location=object_row["url"] or object_row["path"],
                mime_type=object_row["mime_type"],
            )
            for object_row in corpus.media
        ),
        producer=producer,
    )
    return document, tuple(couples.values()), orphan_lineages


def _scalar(conn: sqlite3.Connection, sql: str) -> int:
    row = conn.execute(sql).fetchone()
    return int(row[0]) if row is not None else 0


def _losses(conn: sqlite3.Connection) -> tuple[LossEntry, ...]:
    return tuple(
        LossEntry(
            item=item,
            count=_scalar(conn, f"SELECT COUNT(*) FROM {table} WHERE {where}"),
            reason=reason,
            remedy=remedy,
        )
        for table, where, item, reason, remedy in _LOSS_QUERIES
    )


def _database_name(conn: sqlite3.Connection) -> str:
    """The file this export came from, for the HEAD the specification asks for (SPEC 12).

    Read from SQLite itself rather than passed in: a caller cannot forget to pass it, and the
    name is a property of the connection, not of the invocation.
    """
    row = conn.execute("PRAGMA database_list").fetchone()
    #: column 2 is the file path; column 1 is the connection name, which is
    #: always "main" and tells a reader nothing.
    return Path(str(row[2])).name if row and row[2] else "unnamed database"


def build_export(
    conn: sqlite3.Connection,
    *,
    producer: str = PRODUCER,
    redact_living: bool = True,
) -> ExportResult:
    """Assemble the live corpus as a document plus its loss report. Writes nothing.

    `redact_living` is on by default because AD-13 makes redaction the behaviour, not the option:
    the file a researcher emails to a relative is the one that must not carry living people's dates.
    A caller who wants the full record -- an archive snapshot, a round-trip test -- says so.
    """
    corpus = read_corpus(conn)
    document, couples, orphan_lineages = build_document(corpus, producer)
    document = dataclasses.replace(
        document,
        database=_database_name(conn),
        rule_note=(
            "AD-13: dates, events, places and quotations for people flagged living are "
            "withheld from this file; `gpro gedcom export --include-living` writes them."
            if redact_living
            else "AD-13 redaction was not applied: living people are written in full."
        ),
    )
    judgements = export_judgements(conn)
    if redact_living:
        document, redactions = redact_document(document, judgements)
    else:
        redactions = ()
    written_events = [block for person in document.persons for block in person.events]
    redacted_families = sum(1 for family in document.families if family.note)
    return ExportResult(
        document=document,
        data=render_document(document),
        persons=len(document.persons),
        families=len(document.families),
        sources=len(document.sources),
        media=len(document.media),
        conclusions=len(corpus.live),
        citations=sum(len(items) for items in corpus.supports.values()),
        events=len(written_events),
        events_not_read_back=sum(1 for block in written_events if block.tag not in _READ_BACK_TAGS),
        unpositioned_parents=sum(couple.unpositioned for couple in couples),
        parents_left_out=sum(couple.extra_people for couple in couples),
        lineage_without_a_family=orphan_lineages,
        families_without_marriage=sum(1 for family in document.families if not family.marriages),
        living_persons=sum(1 for person in corpus.persons if person["living"] == "yes"),
        redactions=redactions,
        redacted_families=redacted_families,
        undecidable_persons=sum(
            1 for judgement in judgements if judgement.effective is TriState.UNKNOWN
        ),
        identity_keys=len(identity_keys(document)),
        losses=_losses(conn),
    )


def identity_keys(document: ExportDocument) -> tuple[tuple[str, str], ...]:
    """(record pointer, database id) for every record the writer put a `_UID` on."""
    return tuple(
        (record.record, record.uid)
        for group in (document.persons, document.sources, document.media)
        for record in group
    )


def register_identity_keys(
    conn: sqlite3.Connection, document: ExportDocument, producer: str
) -> int:
    """Anchor each record's `_UID` to its row, so a re-import matches instead of duplicating.

    Returns the number of keys already present. Registering is a mutation, so it is recorded in the
    provenance log like any other (SPEC §11). A `_UID` written into a file with no matching key is a
    promise the importer cannot keep: it would re-mint the person every time the file is read.
    """
    providers = ProviderRepository(conn)
    provider = providers.find_by_name(producer)
    if provider is None:
        provider = Provider(id=new_id(IdPrefix.PROVIDER), name=producer, kind=ProviderKind.MANUAL)
        providers.create(provider, reason="GEDCOM export")
    refs = ExternalRefRepository(conn)
    already = 0
    for _pointer, entity_id in identity_keys(document):
        if refs.find(provider.id, "_UID", entity_id) is not None:
            already += 1
        else:
            refs.link(provider.id, "_UID", entity_id, entity_id)
    return already


def write_export(
    conn: sqlite3.Connection,
    path: Path,
    *,
    producer: str = PRODUCER,
    dry_run: bool = False,
    redact_living: bool = True,
) -> ExportResult:
    """Build, register identity keys and write the file -- or build only, for a dry run.

    The keys and the file are one transaction: an export whose keys were never registered looks like
    working software and then duplicates the tree the next time it is read. A dry run writes
    nothing, exactly like `gedcom import --dry-run`.

    A transaction the exporter did not open is not the exporter's to end. Inside a caller's
    transaction the registration joins it, so it commits or rolls back with the caller -- and since
    the bytes are already on disk, a caller who rolls back has to re-export.
    """
    result = build_export(conn, producer=producer, redact_living=redact_living)
    if dry_run:
        return result
    owns = not conn.in_transaction
    if owns:
        conn.execute("BEGIN IMMEDIATE")
    try:
        register_identity_keys(conn, result.document, producer)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(result.data)
    except Exception:
        if owns:
            conn.rollback()
        raise
    if owns:
        conn.commit()
    return result


def _privacy_lines(result: ExportResult) -> list[str]:
    """What the redaction did, or what it was asked not to do (AD-13).

    Kept apart from the format losses because it is a different kind of admission: a loss says the
    format cannot carry a field, a redaction says the tool chose not to write one it could have.
    """
    if not result.redactions:
        if result.living_persons:
            return [
                f"  {result.living_persons} person(s) flagged living are in this file in full: the"
                " export was asked not to redact, and SPEC §12 forbids committing a file like this"
            ]
        return []

    lines = [
        f"  {len(result.redactions)} person(s) flagged living: dates, places and quoted evidence"
        " are withheld from this file (AD-13). `--include-living` writes them"
    ]
    for redaction in result.redactions[:10]:
        detail = f"{redaction.events} event(s), {redaction.citations} citation(s)"
        lines.append(f"    {redaction.label}: {detail} withheld")
    if len(result.redactions) > 10:
        lines.append(f"    ... and {len(result.redactions) - 10} more")
    if result.redacted_families:
        lines.append(
            f"  {result.redacted_families} family record(s) also lost their marriage date and"
            " place, because a member is living"
        )
    return lines


def render_export_report(result: ExportResult, destination: str | None) -> str:
    """What was written, and everything the format could not carry, in reading order."""
    head = (
        f"{result.persons} {'person' if result.persons == 1 else 'people'}, "
        f"{result.families} family record{'' if result.families == 1 else 's'}, "
        f"{result.sources} source{'' if result.sources == 1 else 's'}, "
        f"{result.media} media object{'' if result.media == 1 else 's'}; "
        f"{result.conclusions} conclusion{'' if result.conclusions == 1 else 's'} with "
        f"{result.citations} citation{'' if result.citations == 1 else 's'} across "
        f"{result.lines()} lines"
    )
    lines = [f"{destination}: {head}" if destination else head]
    if result.events_not_read_back:
        lines.append(
            f"  {result.events_not_read_back} event(s) written with tags this reader does not"
            " parse yet (OCCU, IMIG): the file is valid GEDCOM, the round trip is not"
        )
    if result.unpositioned_parents:
        lines.append(
            f"  {result.unpositioned_parents} parent role(s) state no position; a GEDCOM family has"
            " only HUSB and WIFE, so the first free slot was used and the role is flagged here"
        )
    if result.parents_left_out:
        lines.append(
            f"  {result.parents_left_out} person(s) named as a parent beyond the two a GEDCOM"
            " family can hold: the extra parent is not in the file, and the conclusion is still"
            " here in the database"
        )
    if result.lineage_without_a_family:
        lines.append(
            f"  {result.lineage_without_a_family} lineage conclusion(s) name no couple at all: a"
            " GEDCOM family needs two people, and the exporter will not invent the second one"
        )
    if result.families_without_marriage:
        lines.append(
            f"  {result.families_without_marriage} family record(s) state no marriage; re-importing"
            " this file adds a marriage conclusion for each, because a GEDCOM family is always read"
            " as one (mapping doc §3)"
        )
    lines.extend(_privacy_lines(result))
    if result.undecidable_persons:
        lines.append(
            f"  {result.undecidable_persons} person(s) the living rule could not place: written in"
            " full, and listed by `gpro privacy living`"
        )
    held_back = [entry for entry in result.losses if entry.count]
    if held_back:
        lines.append("not in the file, and why:")
        for entry in held_back:
            lines.append(f"  {entry.count} {entry.item}: {entry.reason} -- {entry.remedy}")
    lines.append(
        f"coming back: {result.identity_keys} _UID keys, so re-importing this file finds the "
        "records it came from instead of minting new ones"
    )
    lines.append(
        "  the reader counts a record's own lines as one extract and every SOUR block as another, "
        "so a conclusion re-imported from this file arrives with two witnesses where the database "
        "had one (mapping doc §3)"
    )
    return "\n".join(lines)

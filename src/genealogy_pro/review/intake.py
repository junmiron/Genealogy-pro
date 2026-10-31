"""Where a model's extraction becomes a queue entry (Task 1.12, SPEC §6 rules 1 and 2).

Task 1.11 built the extractor and its validator; Task 1.12 built the door. This module is the short
corridor between them, and it is deliberately boring: it copies the extractor's own values and
quotes into proposals, and it refuses anything the queue could never adjudicate.

Two rules shape every mapping here:

* A **lineage relationship** is a genealogical argument, not a transcription. SPEC §4 rule 3 says
  lineage enters the graph through role edges and identity merges only, and ``review.queue.accept``
  already refuses parent/child and identity-match proposals. Queueing a suggestion that can never
  be accepted would train a reviewer to click a button that always fails, so the relationship is
  dropped in the corridor, with the reason reported rather than swallowed.
* A **date is not a claim until somebody says which event it dates.** "3 January 1884" in a
  baptism book is a birth date; the same string in a burial register is a death date. The pack's
  record type supplies that context. When it is missing or unknown the date is not proposed — the
  extractor's job was to find the string, not to decide what it means.

Nothing here writes to the database. The caller records the returned proposals through
``ProposalRepository``, the component that refuses to insert anything not pending.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from genealogy_pro.ai.extraction import ExtractedRecord
from genealogy_pro.domain.entities import ProposedEvidence
from genealogy_pro.domain.enums import ClaimType
from genealogy_pro.domain.ids import IdPrefix, new_id

#: Record types the shipped packs declare, mapped to the event a date inside them dates. Keys are
#: the pack `record_types[].id` values (packs/es-ES/galicia/pack.yaml, packs/ar/pack.yaml); a type
#: not listed here is reported as untyped rather than guessed. Every value is a claim type the
#: door can judge — `test_every_declared_record_type_maps_to_a_judgeable_claim` pins that against
#: `DEFAULT_EVIDENCE_TYPE`, the same table `review.queue.accept` consults, so the corridor can
#: never queue what the door would refuse.
RECORD_EVENT_TYPES: Final[dict[str, ClaimType]] = {
    "parish_baptism": ClaimType.BIRTH,
    "civil_birth": ClaimType.BIRTH,
    "parish_marriage": ClaimType.MARRIAGE,
    "civil_marriage": ClaimType.MARRIAGE,
    "parish_burial": ClaimType.DEATH,
    "civil_death": ClaimType.DEATH,
}


@dataclass(frozen=True, slots=True)
class IntakeContext:
    """The provenance every proposal from one extraction shares.

    One object rather than ten keyword arguments, because these values travel together: a proposal
    that cites the wrong source, or fails to say which prompt produced it, is exactly what SPEC
    §12's reproducibility trail exists to prevent, and a frozen bundle makes a partial one hard to
    assemble quietly.
    """

    source_id: str
    subject_person_id: str
    record_type: str
    model_id: str
    prompt_hash: str
    confidence: int | None = None
    media_id: str | None = None
    transcript_segment_ids: tuple[str, ...] = ()
    page_number: int | None = None


@dataclass(frozen=True, slots=True)
class IntakeReport:
    """What arrived in the queue, and what was refused on the way in.

    `skipped` is not a warning list: every dropped field carries the reason it never became a
    proposal, because a reviewer who cannot see what the corridor threw away cannot audit the
    corridor.
    """

    proposals: tuple[ProposedEvidence, ...]
    skipped: tuple[str, ...]


def proposals_from_extraction(record: ExtractedRecord, context: IntakeContext) -> IntakeReport:
    """Turn one validated extraction into pending proposals.

    Raises:
        ValueError: If the context names no source or no subject, or maps its record type to a
            claim the queue could never judge.
    """
    if not context.source_id.strip():
        raise ValueError("a proposal has to cite a source; an empty source id cites nothing")
    if not context.subject_person_id.strip():
        raise ValueError("a proposal has to be about somebody; an empty subject is not a claim")

    proposals: list[ProposedEvidence] = []
    skipped: list[str] = []

    def propose(claim_type: ClaimType, value: str, quote: str, event_date: str | None) -> None:
        proposals.append(
            ProposedEvidence(
                id=new_id(IdPrefix.PROPOSAL),
                source_id=context.source_id,
                subject_person_id=context.subject_person_id,
                claim_type=claim_type.value,
                extracted_text=quote,
                model_id=context.model_id,
                prompt_hash=context.prompt_hash,
                value=value,
                event_date=event_date,
                media_id=context.media_id,
                transcript_segment_ids=context.transcript_segment_ids,
                page_number=context.page_number,
                confidence=context.confidence,
            )
        )

    event_type = RECORD_EVENT_TYPES.get(context.record_type.strip().lower())
    if event_type is None:
        skipped.append(
            f"dates: record type {context.record_type!r} is not in a region pack, so a bare date "
            "has no event to belong to — nothing was proposed"
        )
    else:
        for date in record.dates:
            propose(event_type, date.value, date.quote, date.value)

    for occupation in record.occupations:
        propose(ClaimType.OCCUPATION, occupation.name, occupation.quote, None)

    for place in record.places:
        propose(ClaimType.RESIDENCE, place.name, place.quote, None)

    if record.relationships:
        skipped.append(
            f"relationships: {len(record.relationships)} lineage suggestion(s) dropped — parent "
            "and child enter through role edges and identity merges, never through the queue "
            "(SPEC 4 rule 3)"
        )
    if record.persons:
        skipped.append(
            f"persons: {len(record.persons)} name(s) found with no event to attach them to; "
            "a name on a page is not yet a claim"
        )
    if record.witnesses:
        skipped.append(
            f"witnesses: {len(record.witnesses)} witness(es) the extractor listed; a witness is a "
            "role in an event, and this corridor does not invent the event"
        )

    return IntakeReport(proposals=tuple(proposals), skipped=tuple(skipped))

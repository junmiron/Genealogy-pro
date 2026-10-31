"""JSON boundary for the API (Task 1.12; SPEC §10: Pydantic v2 models at boundaries).

These models are deliberately a *projection* of the domain, not the domain. The domain types are
frozen dataclasses whose invariants are enforced at the repository layer; the API's job is to show
a reviewer what is pending and to carry a decision back in. Duplicating the validation here would
give two places for the same rule to drift, so the models only shape what is already known to be
true and let the repository refuse anything that is not.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ProposalModel(BaseModel):
    """One machine suggestion, as the queue stores it."""

    id: str
    source_id: str
    subject_person_id: str
    claim_type: str
    extracted_text: str
    model_id: str
    prompt_hash: str
    status: str
    value: str | None
    event_date: str | None
    media_id: str | None
    transcript_segment_ids: list[str]
    page_number: int | None
    confidence: int | None
    decision_note: str | None
    result_claim_id: str | None
    created_at: datetime
    decided_at: datetime | None


class PersonModel(BaseModel):
    """Enough of a person to identify the suggestion's subject without a second lookup.

    The years and sex are optional because a queue entry only needs the name, while a person page
    (SPEC §9) is read by someone deciding whether this is the person they are looking for -- and
    "two Auroras born ten years apart" is exactly what a bare name cannot tell them apart.
    """

    id: str
    label: str
    normalized_name: str
    birth_year: int | None = None
    death_year: int | None = None
    sex: str | None = None


class SourceModel(BaseModel):
    """The citation and tier of the record the model was shown."""

    id: str
    citation: str
    title: str
    tier: str
    record_date: str | None


class QueueEntryModel(BaseModel):
    """A pending suggestion together with the context a reviewer needs to judge it."""

    proposal: ProposalModel
    person: PersonModel
    source: SourceModel


class DecisionModel(BaseModel):
    """What a decision wrote, so the caller can report exactly what now exists."""

    proposal_id: str
    outcome: str
    evidence_id: str | None
    claim_id: str | None
    note: str


class AcceptRequest(BaseModel):
    """A reviewer's acceptance, with the corrections they made before endorsing it."""

    note: str = Field(min_length=1, description="why this is accepted, in your own words")
    value: str | None = None
    event_date: str | None = None


class RejectRequest(BaseModel):
    """A reviewer's refusal and the reason for it."""

    note: str = Field(min_length=1, description="why this is wrong, in your own words")


class TreeNodeModel(BaseModel):
    """One person in a tree, with where the walk reached them from."""

    person_id: str
    label: str
    generation: int
    relation: str
    birth_year: int | None
    death_year: int | None
    contested: bool
    caveat: str


class TreeLinkModel(BaseModel):
    """One drawn parent-child line: the band it earned and how many witnesses stand behind it."""

    child_id: str
    parent_id: str
    slot: str
    band: str | None
    score: int | None
    evidence_count: int
    claim_ids: list[str]
    conflict_reasons: list[str]
    dashed: bool


class UnprovenLinkModel(BaseModel):
    """A link the claims assert and the evidence does not support (SPEC §4's gap report)."""

    child_id: str
    child_label: str
    parent_id: str
    parent_label: str
    band: str | None
    score: int | None
    reason_code: str
    detail: str
    evidence_count: int
    claim_ids: list[str]


class TreeModel(BaseModel):
    """A person-rooted tree, plus what the walk found but could not draw."""

    root_id: str
    root_label: str
    generations: int
    band_floor: str
    nodes: list[TreeNodeModel]
    links: list[TreeLinkModel]
    unproven: list[UnprovenLinkModel]
    truncated: bool
    omitted_nodes: int
    discovered_nodes: int
    retired_endpoints: list[str]


class TimelineEntryModel(BaseModel):
    """One dated conclusion, with its band and witness count — never a percentage."""

    claim_id: str
    event: str
    as_written: str
    anchor_year: int | None
    value: str | None
    status: str
    band: str | None
    score: int | None
    evidence_count: int


class TimelineModel(BaseModel):
    """The chronology, plus what cannot sit on it."""

    person_id: str
    entries: list[TimelineEntryModel]
    undated: list[TimelineEntryModel]
    rejected: list[TimelineEntryModel]
    witness_count: int


class PersonPageModel(BaseModel):
    """Everything one page shows about one person."""

    person: PersonModel
    tree: TreeModel
    timeline: TimelineModel

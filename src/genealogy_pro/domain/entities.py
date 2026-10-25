"""Domain entities (SPEC.md §4).

Evidence-first, never lineage-first: ``Source -> Evidence -> Claim -> Person``. Conclusions derive
from evidence; they are never primary objects. That is why :class:`Claim` carries role edges rather
than a direct parent-child link — competing parentage must stay representable, not destructive.

Every entity here is frozen. Mutation means writing a new version plus a provenance event; nothing
is edited in place and nothing is deleted (Task 0.7).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from genealogy_pro.domain.enums import (
    ActorKind,
    ClaimStatus,
    ClaimType,
    EventType,
    EvidenceType,
    ProvenanceAction,
    ProviderKind,
    SourceTier,
    TriState,
)
from genealogy_pro.domain.places import JurisdictionAssertion


def _require_text(value: str, field_name: str, what: str) -> str:
    """Reject blank mandatory text at construction time.

    This lives here, not in the UI: every write path — capture form, GEDCOM import, review queue,
    future MCP tool — must be held to the same standard.
    """
    if not value or not value.strip():
        raise ValueError(f"{field_name} must not be empty: {what}")
    return value.strip()


def utcnow() -> datetime:
    """Timezone-aware UTC now; every timestamp in this system is stored aware and in UTC."""
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class Person:
    """A human individual. Names are never identifiers (SPEC.md §4)."""

    id: str
    normalized_name: str
    given_name: str | None = None
    surname: str | None = None
    sex: str | None = None
    birth_year: int | None = None
    death_year: int | None = None
    living: TriState = TriState.UNKNOWN

    def __post_init__(self) -> None:
        _require_text(self.normalized_name, "normalized_name", "a person needs a searchable name")


@dataclass(frozen=True, slots=True)
class Provider:
    """A source of records: an archive, a tree site, or the researcher's own capture."""

    id: str
    name: str
    kind: ProviderKind
    country: str | None = None
    url: str | None = None


@dataclass(frozen=True, slots=True)
class Source:
    """A document. Provenance is mandatory: a source nobody can cite is not a source."""

    id: str
    provider_id: str
    title: str
    citation: str
    retrieved_at: datetime
    tier: SourceTier
    #: When the document itself was created or published, as written ("1884", "ABT 1852"). This is
    #: what `event_proximity` measures -- how close the record stands to the event it reports. NULL
    #: means nobody has stated it: scoring treats that as unknown (SPEC §5), never as the day the
    #: file was downloaded, which would score a 2026 scan of an 1884 register as perfectly
    #: contemporary.
    created_or_published: str | None = None
    source_type: str | None = None
    repository_reference: str | None = None
    image_path: str | None = None
    language: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.citation, "citation", "every source must be citable")
        _require_text(self.provider_id, "provider_id", "every source comes from somewhere")
        if self.retrieved_at.tzinfo is None:
            raise ValueError("retrieved_at must be timezone-aware UTC; naive times are ambiguous")


@dataclass(frozen=True, slots=True)
class Evidence:
    """One extracted assertion from one source (SPEC.md §4)."""

    id: str
    source_id: str
    evidence_type: EvidenceType
    extracted_text: str
    created_at: datetime
    confidence: int | None = None
    transcript_segment_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_text(
            self.source_id, "source_id", "evidence without a source is an orphan and is rejected"
        )
        _require_text(self.extracted_text, "extracted_text", "evidence must quote the record")
        if self.confidence is not None and not 0 <= self.confidence <= 100:
            raise ValueError(f"confidence must be 0-100, got {self.confidence}")


@dataclass(frozen=True, slots=True)
class ClaimRole:
    """How a person participates in a claim.

    Roles replace direct lineage edges, so two competing sets of parents can both exist against one
    child (SPEC.md §4).
    """

    claim_id: str
    person_id: str
    role: str


@dataclass(frozen=True, slots=True)
class Claim:
    """A genealogical assertion awaiting or receiving adjudication."""

    id: str
    claim_type: ClaimType
    subject_person_id: str
    status: ClaimStatus = ClaimStatus.HYPOTHESIS
    value: str | None = None
    event_date: str | None = None
    place_id: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.subject_person_id, "subject_person_id", "a claim must be about somebody")


@dataclass(frozen=True, slots=True)
class Event:
    """A dated occurrence. `date` is the raw genealogical string; parsing lives in normalization."""

    id: str
    type: EventType
    date: str | None = None
    place_id: str | None = None
    description: str | None = None


@dataclass(frozen=True, slots=True)
class Place:
    """A resolved place in a jurisdiction chain; authority id is normally a Wikidata QID.

    `chain` holds the dated parent assertions (SPEC §4 requires `jurisdiction_chain[]`,
    `from_year`, `to_year`) because containment can only be decided at a year: a parish that moved
    municipalities in 1936 has two correct parents. Unresolved text is *not* a Place row: it stays
    :class:`~genealogy_pro.domain.places.PlaceCandidate` until someone resolves it.
    """

    id: str
    label: str
    authority_id: str | None = None
    country: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    chain: tuple[JurisdictionAssertion, ...] = ()
    from_year: int | None = None
    to_year: int | None = None


@dataclass(frozen=True, slots=True)
class Associate:
    """FAN-network participant: witness, godparent, neighbour, travel companion."""

    id: str
    name: str
    role: str


@dataclass(frozen=True, slots=True)
class Hypothesis:
    """An unresolved competing explanation. Never deleted (SPEC.md §4)."""

    id: str
    statement: str
    status: str = "active"

    def __post_init__(self) -> None:
        _require_text(self.statement, "statement", "a hypothesis has to say something")


@dataclass(frozen=True, slots=True)
class Contradiction:
    """Two pieces of evidence that cannot both hold. Both sides persist (SPEC.md §4)."""

    id: str
    subject_kind: str
    subject_id: str
    field_name: str
    explanation: str


@dataclass(frozen=True, slots=True)
class MediaObject:
    """A photograph, scan or PDF held in the local media library."""

    id: str
    path: str
    mime_type: str
    sha256: str
    captured_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class TranscriptSegment:
    """A span of transcription with its own confidence, never one blended number per page."""

    id: str
    media_id: str
    text: str
    confidence: int
    model_id: str | None = None
    prompt_hash: str | None = None


@dataclass(frozen=True, slots=True)
class ProvenanceEvent:
    """One append-only entry in the audit log. Nothing is ever edited or removed here."""

    id: str
    at: datetime
    actor_kind: ActorKind
    action: ProvenanceAction
    entity_id: str
    reason: str = ""
    before_hash: str | None = None
    after_hash: str | None = None


@dataclass(frozen=True, slots=True)
class ResearchQuestion:
    """What the researcher is trying to find out (M4)."""

    id: str
    question: str
    created_at: datetime = field(default_factory=utcnow)

    def __post_init__(self) -> None:
        _require_text(self.question, "question", "a research question has to ask something")


@dataclass(frozen=True, slots=True)
class ResearchTask:
    """A deterministic unit of investigation produced by the planner (M4)."""

    id: str
    description: str
    priority: int = 50
    status: str = "open"

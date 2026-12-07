"""Domain entities (SPEC.md §4).

Evidence-first, never lineage-first: ``Source -> Evidence -> Claim -> Person``. Conclusions derive
from evidence; they are never primary objects. That is why :class:`Claim` carries role edges
rather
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
    ConflictSeverity,
    EventType,
    EvidenceType,
    ProposalStatus,
    ProvenanceAction,
    ProviderKind,
    ResolutionOutcome,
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

    @property
    def display_name(self) -> str:
        """The name as a researcher would write it, not the indexed search key.

        `normalized_name` is what comparison and FTS use; showing it to a person reads like a
        catalogue entry. When either part of the name is unknown, fall back rather than invent one.
        """
        if self.given_name and self.surname:
            return f"{self.given_name} {self.surname}"
        return self.given_name or self.surname or self.normalized_name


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
class ProposedEvidence:
    """Something a model suggested, waiting for a person to decide (SPEC §6 rule 1).

    This is the only thing a machine is allowed to put in the database, and it is not evidence:
    it has no place in the scoring chain until a human accepts it, at which point an *evidence*
    row is created citing the source the model was shown. Keeping the two apart is what makes
    "the AI never wrote a conclusion" checkable rather than a claim of good intentions.

    `extracted_text` is the span the model pointed at, and the acceptance inherits it verbatim
    unless the reviewer edited the value — in which case the original words still stay here, so
    a later reader can see what the model actually claimed.
    """

    id: str
    source_id: str
    subject_person_id: str
    claim_type: str
    extracted_text: str
    model_id: str
    prompt_hash: str
    status: ProposalStatus = ProposalStatus.PENDING
    value: str | None = None
    event_date: str | None = None
    media_id: str | None = None
    transcript_segment_ids: tuple[str, ...] = ()
    #: Which page of the record the model was shown, when a page was identified. A reviewer
    #: judging a transcription needs to know where to look.
    page_number: int | None = None
    #: Confidence of the transcription the quote came from, or None when the text was never
    #: transcribed. A model's own self-reported certainty is not stored: it is not comparable
    # across models and it is not a probability anyone can audit.
    confidence: int | None = None
    decision_note: str | None = None
    result_claim_id: str | None = None
    created_at: datetime = field(default_factory=utcnow)
    decided_at: datetime | None = None
    batch_run_id: str | None = None
    match_group_id: str | None = None
    match_status: str | None = None
    match_reason: str | None = None

    def __post_init__(self) -> None:
        _require_text(
            self.extracted_text, "extracted_text", "a proposal with no text is not reviewable"
        )
        _require_text(self.model_id, "model_id", "a proposal has to name the model that made it")
        if self.confidence is not None and not 0 <= int(self.confidence) <= 100:
            raise ValueError(
                f"confidence must be 0..100, got {self.confidence!r}; a band outside that range "
                "cannot be shown to a reviewer as a percentage"
            )
        if self.status != ProposalStatus.PENDING and self.decided_at is None:
            raise ValueError(
                f"a {self.status} proposal needs a decision timestamp; a decision with no time "
                "cannot be placed in the audit trail"
            )
        if self.status == ProposalStatus.ACCEPTED and self.result_claim_id is None:
            raise ValueError(
                "an accepted proposal must name the claim it created; acceptance without an "
                "outcome is how an untraceable conclusion is born"
            )


@dataclass(frozen=True, slots=True)
class ContradictionSide:
    """One of the two alternatives that cannot both hold (SPEC.md §4: "Both sides persist").

    `side` is a number rather than an ordering because storage points at the winner by number
    (`contradiction.preferred_side`), and "first" would silently mean "preferred" whenever a
    pair was entered in the other order. Side 1 is not the better claim; it is whichever one
    arrived first.

    Both references are optional on purpose. A side may be asserted by an extract, a conclusion,
    both, or neither — an oral tradition in a notebook contradicts a parish entry just as well as
    another document does, and refusing to record it would lose the contradiction entirely.
    What scoring cannot do is credit such a resolution *to a particular claim* (see
    :func:`genealogy_pro.evidence.contradictions.resolved_in_favour_of`).
    """

    side: int
    #: What was asserted, as written in the record. Text rather than a parsed value: comparison
    #: happens once in Python, and a second parse stored here could only ever disagree with it.
    assertion: str
    evidence_id: str | None = None
    claim_id: str | None = None

    def __post_init__(self) -> None:
        if self.side not in (1, 2):
            raise ValueError(
                f"side must be 1 or 2, got {self.side!r}; a contradiction has exactly two "
                "alternatives, and a third would mean the pair was never really one disagreement"
            )
        _require_text(
            self.assertion, "assertion", "a side that asserts nothing is not an alternative"
        )


@dataclass(frozen=True, slots=True)
class ContradictionResolution:
    """How a contradiction stopped blocking (SPEC.md §5's fourth `consistency` state).

    Construction refuses the two shapes that would leave scoring guessing: "resolved in favour"
    with no side named, and "reconciled" with one — the second contradicts itself, since naming
    a winner means somebody lost. Storage mirrors both as CHECK constraints so a hand-edited or
    restored row cannot bypass this; SQL has to hold for rows that never pass through Python
    construction, while this holds for objects in memory.
    """

    outcome: ResolutionOutcome
    preferred_side: int | None = None

    def __post_init__(self) -> None:
        try:
            outcome = ResolutionOutcome(self.outcome)
        except ValueError as exc:
            raise ValueError(
                f"{self.outcome!r} is not a ResolutionOutcome; the vocabulary is "
                f"{', '.join(item.value for item in ResolutionOutcome)}"
            ) from exc
        object.__setattr__(self, "outcome", outcome)

        if outcome is ResolutionOutcome.RESOLVED_IN_FAVOUR and self.preferred_side is None:
            raise ValueError(
                "resolved_in_favour must name preferred_side; 'in favour' with no winner recorded "
                "is indistinguishable from a conflict nobody settled"
            )
        if outcome is ResolutionOutcome.RECONCILED and self.preferred_side is not None:
            raise ValueError(
                f"reconciled cannot prefer side {self.preferred_side}: reconciled means both "
                "statements stand, so naming a winner contradicts the outcome"
            )
        if self.preferred_side is not None and self.preferred_side not in (1, 2):
            raise ValueError(f"preferred_side must be 1 or 2, got {self.preferred_side!r}")


@dataclass(frozen=True, slots=True)
class Contradiction:
    """Two assertions that cannot both hold, with both alternatives kept (SPEC.md §4).

    `severity` defaults to :attr:`~genealogy_pro.domain.enums.ConflictSeverity.MAJOR`, which
    fails closed: an unclassified disagreement blocks proof rather than passing for harmless.
    Detection is expected to supply it from the comparison that found the conflict
    (:func:`genealogy_pro.evidence.contradictions.classify_severity`), never from a guess.

    `sides` has no default because §4 makes both alternatives part of what a contradiction
    *is*: a row holding only prose can be read but not re-scored, which is how a disagreement
    quietly becomes an annotation nobody acts on. A defaulted empty pair would be worse than
    required — each construction site would look valid, and every one would fail at runtime.
    """

    id: str
    subject_kind: str
    subject_id: str
    field_name: str
    explanation: str
    sides: tuple[ContradictionSide, ...]
    severity: ConflictSeverity = ConflictSeverity.MAJOR
    resolution: ContradictionResolution | None = None

    def __post_init__(self) -> None:
        _require_text(self.subject_kind, "subject_kind", "a contradiction must be about something")
        _require_text(self.subject_id, "subject_id", "a contradiction must belong to a record")
        _require_text(self.field_name, "field_name", "say which field disagrees")
        _require_text(self.explanation, "explanation", "state why these two cannot both hold")
        try:
            severity = ConflictSeverity(self.severity)
        except ValueError as exc:
            raise ValueError(
                f"{self.severity!r} is not a ConflictSeverity; the vocabulary is "
                f"{', '.join(item.value for item in ConflictSeverity)}"
            ) from exc
        object.__setattr__(self, "severity", severity)

        numbered = [side.side for side in self.sides]
        if sorted(numbered) != [1, 2]:
            raise ValueError(
                f"a contradiction needs exactly the two sides 1 and 2, got {numbered or 'none'}; "
                "SPEC §4 keeps both alternatives; one side alone is a note, not a conflict"
            )
        if self.resolution is not None and self.resolution.preferred_side is not None:
            winner = next(
                side for side in self.sides if side.side == self.resolution.preferred_side
            )
            if winner.claim_id is None and winner.evidence_id is None:
                # Not a schema complaint: a winner nobody can cite makes every claim touching this
                # conflict look adjudicated, which is the opposite of what resolution means.
                raise ValueError(
                    f"preferred side {winner.side} cites neither extract nor conclusion, so no "
                    "claim can be shown to have won; record who asserts the winning side"
                )


@dataclass(frozen=True, slots=True)
class MediaObject:
    """A photograph, scan or PDF, either held locally or still remote (SPEC.md §4).

    A row points at a file, a URL, or both: the URL is provenance and survives local caching, so a
    fetched object keeps the address it came from. ``sha256`` is the content address of local bytes
    and stays NULL for an object nobody has fetched yet. A placeholder hash in that column would
    claim to identify content that was never seen (ADR-014).
    """

    id: str
    mime_type: str
    path: str | None = None
    url: str | None = None
    sha256: str | None = None
    captured_at: datetime | None = None

    def __post_init__(self) -> None:
        _require_text(self.mime_type, "mime_type", "a media object needs a content type")
        if self.path is None and self.url is None:
            raise ValueError(
                "a media object must point at a file or a URL: a row with neither describes nothing"
            )
        if self.path is not None:
            _require_text(self.path, "path", "a blank path is not a file")
        if self.url is not None:
            _require_text(self.url, "url", "a blank URL is not a location")
        if self.sha256 is not None and len(self.sha256) != 64:
            raise ValueError(
                f"sha256 must be 64 characters when local bytes exist, got {len(self.sha256)}; "
                "NULL is how an unfetched object says it has no hash yet (ADR-014)"
            )


@dataclass(frozen=True, slots=True)
class MediaLink:
    """Which person or conclusion a media object belongs to (Task 1.7, ADR-015).

    One owner, never two, and never none: a photograph legitimately belongs to two people at
    once, so that is two links — not one ambiguous row. The owner is a ``Person`` or a ``Claim``
    (a marriage photograph attaches to the marriage conclusion), which is everything a record
    in this corpus can point at; a new owner kind must arrive as a schema decision, not as a
    string in an untyped column that no foreign key can check.
    """

    id: str
    media_id: str
    role: str
    person_id: str | None = None
    claim_id: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.media_id, "media_id", "a link must name the media it connects")
        _require_text(self.role, "role", "a link must say how the media relates to its owner")
        if (self.person_id is None) == (self.claim_id is None):
            raise ValueError(
                "a media link has exactly one owner: person_id or claim_id, never both and "
                "never neither — one ambiguous row cannot say whose photograph it is"
            )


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
    evidence_type: str | None = None
    budget_hint: int = 512
    priority: int = 50
    status: str = "open"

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

    #: How an arrival row was matched to its person, and why. Additive: other proposals send
    #: null, and the browser only decides how to *show* them -- never which rows are proposed.
    match_status: str | None = None

    match_reason: str | None = None

    decision_note: str | None

    result_claim_id: str | None

    created_at: datetime

    decided_at: datetime | None


class PersonDirectoryEntryModel(BaseModel):
    """One choice in the people directory: a stable id and the label a researcher reads."""

    id: str

    label: str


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


class ArchiveSearchRequest(BaseModel):
    """Typed search surface for the free archive provider registry."""

    name: str = Field(min_length=1)
    birth_year: int | None = None
    death_year: int | None = None
    event_place: str | None = None
    birth_place: str | None = None
    country_code: str | None = None
    archive_code: str | None = None
    record_type: str | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=25, ge=1, le=100)


class ArchiveSearchHitModel(BaseModel):
    """One normalized result from a registered public archive."""

    provider_id: str
    reference: str
    person_name: str
    role: str | None
    event_type: str | None
    event_date: str | None
    event_place: str | None
    source_type: str | None
    url: str
    archive: str


class ArchiveSearchResultModel(BaseModel):
    """The provider response and source references for a researcher to review."""

    provider_id: str
    total_found: int
    hits: list[ArchiveSearchHitModel]
    fetched_at: datetime


class ArchiveProviderModel(BaseModel):
    """Terms and capabilities for one provider available in v1."""

    provider_id: str
    display_name: str
    search_fields: list[str]
    supports_fetch: bool
    requires_credentials: bool
    provider_tier: str
    terms_url: str
    terms_checked_on: str
    terms_notes: str


class IdentityCandidateRequest(BaseModel):
    """Source reference and observed deterministic signals for a proposed local-person match."""

    person_a_id: str
    person_b_id: str
    provider_id: str = Field(min_length=1)
    source_reference: str = Field(min_length=1)
    signals: dict[str, float]
    reason: str = Field(min_length=1)


class IdentityCandidateModel(BaseModel):
    """A source-backed identity suggestion shown in the merge review UI."""

    id: str
    person_a_id: str
    person_b_id: str
    provider_id: str
    source_reference: str
    score: int
    band: str
    signals: dict[str, float]
    reason: str
    status: str
    created_at: datetime


class IdentityQueueEntryModel(BaseModel):
    """A candidate with both live people and the source record reference."""

    candidate: IdentityCandidateModel
    person_a: PersonModel
    person_b: PersonModel


class IdentityDecisionRequest(BaseModel):
    """Human rationale for confirming/rejecting an identity suggestion."""

    note: str = Field(min_length=1, description="why this identity decision was made")


class IdentityDecisionModel(BaseModel):
    """The human decision recorded; physical person merging is never automatic."""

    candidate_id: str
    outcome: str
    note: str
    people_merged: bool = False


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


class LivingStatusModel(BaseModel):
    """What the tool knows about whether a person is living, and how it knows it (AD-13).

    `status` is the word a reader uses: `living`, `not living`, `undecidable`. `source` says who
    made the call. The UI never gets a bare boolean, because a redaction a researcher cannot
    question is a redaction they cannot trust.
    """

    status: str

    source: str

    reason: str


class PersonPageModel(BaseModel):
    """Everything one page shows about one person, disagreements included (§14, accept 5)."""

    person: PersonModel

    living: LivingStatusModel

    tree: TreeModel

    timeline: TimelineModel

    conflicts: list[ConflictModel]


class ChainWitnessModel(BaseModel):
    """One extract and the document behind it: source, provider, tier, record date, repository.



    SPEC §1 story 5's chain legs are all here so a click answers them in one response. `quality`

    is the researcher's own citation assertion; `analysis_note` says what the projection did.

    """

    evidence_id: str

    evidence_type: str

    extracted_text: str

    confidence: int | None

    source_id: str

    source_title: str

    citation: str

    tier: str

    record_date: str | None

    repository_reference: str | None

    retrieved_at: str

    provider_name: str

    provider_kind: str

    root_original_ids: list[str]

    root_original_labels: list[str]

    quality: int | None

    analysis_note: str


class ChainSegmentModel(BaseModel):
    """One transcribed line of one page, carrying the confidence of that line alone (SPEC §5)."""

    segment_id: str

    text: str

    confidence: int

    model_id: str | None


class ChainMediaModel(BaseModel):
    """The file an extract came from, and whatever has been transcribed off it."""

    media_id: str

    role: str

    locator: str

    mime_type: str

    sha256: str | None

    captured_at: str | None

    segments: list[ChainSegmentModel]

    evidence_ids: list[str]


class ChainConflictModel(BaseModel):
    """A disagreement, both sides of it, open or settled (SPEC §4: both alternatives persist)."""

    contradiction_id: str

    field_name: str

    severity: str

    explanation: str

    sides: list[str]

    resolved: bool

    outcome: str | None


class ChainComponentModel(BaseModel):
    """One part of a score with the weight actually applied to it (SPEC §10)."""

    component: str

    value: float

    weight: int


class ChainStepModel(BaseModel):
    """One audit entry in the reasoning path, oldest first."""

    at: str

    actor: str

    action: str

    reason: str


class ChainModel(BaseModel):
    """The whole chain behind one conclusion (SPEC §1 story 5, §14 acceptance 4).



    `verdict` is the gate's answer recomputed at read time, not the stored status (ADR-019);

    `gaps` names the legs the chain does not have (ADR-020). No field here is a percentage.

    """

    claim_id: str

    claim_type: str

    subject_person_id: str

    subject_label: str | None

    status: str

    band: str | None

    score: int | None

    policy_version: int | None

    verdict: str

    proven: bool

    failed_conditions: list[str]

    witnesses: list[ChainWitnessModel]

    media: list[ChainMediaModel]

    conflicts: list[ChainConflictModel]

    calculation: list[ChainComponentModel]

    trail: list[ChainStepModel]

    gaps: list[str]

    integrity: list[str]


class ConflictSideModel(BaseModel):
    """One alternative, and the documents standing behind it (SPEC §4: both sides persist)."""

    side: int

    assertion: str

    claim_id: str | None

    evidence_id: str | None

    owner: str

    sources: list[str]


class ConflictModel(BaseModel):
    """A disagreement as a screen shows it: subject, field, severity, sides, what settled it."""

    id: str

    subject_label: str

    field_name: str

    severity: str

    explanation: str

    sides: list[ConflictSideModel]

    resolved: bool

    outcome: str | None

    outcome_label: str | None

    preferred_side: int | None


class ConflictSweepModel(BaseModel):
    """What a sweep read, found, filed and refused to file twice (SPEC §14 acceptance 5)."""

    claims_swept: int

    statements: int

    conflicts_found: int

    filed: int

    already_on_file: int

    notes: list[str]


class CoverageGapModel(BaseModel):
    """One person's missing evidence, in the fixed gap vocabulary (mapping doc §9)."""

    person_id: str

    label: str

    gaps: list[str]

    advice: list[str]


class CoverageModel(BaseModel):
    """The dashboard headline plus the ranked list behind it (SPEC §14 acceptance 1a).



    `headline` is source coverage, never a person count, and it carries no percentage: SPEC §4

    bars confidence expressed as a percent, and a coverage ratio rendered as one reads the same way.

    """

    headline: str

    total_people: int

    people_with_any_source: int

    people_with_authority_source: int

    unsourced_people: int

    people_with_gaps: int

    gaps: list[CoverageGapModel]


class AiModelModel(BaseModel):
    """A model the server demonstrated: only what the probe proved (SPEC §6 rule 1)."""

    model_id: str

    loaded: bool

    context_length: int | None

    vision: bool

    embeddings: bool


class AiStatusModel(BaseModel):
    """The AI situation at the moment of asking, in the same words the CLI prints.



    `off` is the list of affordances SPEC §14 acceptance 7 requires to be visibly disabled rather

    than erroring: a screen that simply omits a button tells the researcher nothing, while a

    sentence that names what is off and why tells them everything. No percentage, and no

    capability inferred from a field the server never reported.

    """

    backend: str

    base_url: str

    available: bool

    reason: str | None

    guidance: str | None

    note: str | None

    models: list[AiModelModel]

    off: list[str]

    #: Whether this answer came from the probe or from the cached probe of an earlier request.

    cached: bool


class GraphragQuery(BaseModel):
    """Request payload for the GraphRAG query endpoint."""

    question: str = Field(min_length=1)
    max_results: int = Field(default=20, ge=1)
    token_budget: int | None = Field(default=None, ge=1)
    use_embeddings: bool = Field(default=True)


class GraphragQueryResult(BaseModel):
    """A single result item emitted by the retrieval engine."""

    id: str
    kind: str
    title: str | None = None
    citation: str | None = None
    text: str = ""
    score: float = 0.0


class GraphragQueryResponse(BaseModel):
    """Response payload for the GraphRAG query endpoint."""

    question: str
    results: list[GraphragQueryResult]
    #: How many tokens the returned items actually cost, beside the budget they were cut to.
    token_count: int
    token_budget: int
    omitted_evidence: dict[str, int | str | None]
    refusal_reason: str | None = None


class ResearchPlanRequest(BaseModel):
    """Request payload for the research planner endpoint."""

    question: str = Field(min_length=1)


class ResearchTaskResponse(BaseModel):
    """One task from a generated research plan."""

    id: str
    description: str
    evidence_type: str | None = None
    budget_hint: int = 512
    priority: int = 50
    status: str = "open"


class ResearchPlanResponse(BaseModel):
    """Response payload for the research planner endpoint."""

    question: str
    tasks: list[ResearchTaskResponse]
    #: Evidence kinds a retrieval for this question actually returned, so the gap report's
    #: "missing" list is a statement about the corpus rather than a tautology.
    observed_evidence: list[str]
    gap_report: dict[str, object] = Field(default_factory=dict)


class ConsistencyFindingModel(BaseModel):
    """One finding from the family tree coherence checker."""

    severity: str
    code: str
    person_id: str
    person_name: str
    message: str
    relative_id: str | None = None
    relative_name: str | None = None


class ConsistencyReportModel(BaseModel):
    """Aggregated consistency and coherence report for the family tree."""

    findings: list[ConsistencyFindingModel]
    error_count: int
    warning_count: int
    info_count: int
    total_count: int


class OpenRegisterSourceModel(BaseModel):
    """An open register source from a country pack or custom addition."""

    id: str
    name: str
    country: str
    category: str
    base_url: str
    search_url_template: str
    description: str
    tier: int
    record_types: list[str]
    is_custom: bool = False
    search_url: str | None = None
    #: Derived from the source's access profile: how it may be searched, and why.
    access_method: str = "manual"
    access_reason: str = ""


class OpenRegisterSearchRequest(BaseModel):
    """Search parameters across multi-country open registers."""

    surname: str = ""
    given_name: str = ""
    country: str | None = None
    category: str | None = None
    year: int | None = None


class ResearchLeadModel(BaseModel):
    """A prioritized archival lead targeting an open register."""

    source_id: str
    source_name: str
    country: str
    category: str
    lead_description: str
    search_url: str
    tier: int
    priority: int
    #: Derived from the source's access profile: how it may be searched, and why.
    access_method: str = "manual"
    access_reason: str = ""


class DeepResearchDossierModel(BaseModel):
    """Investigation dossier compiled by the Deep Research Agent."""

    person_id: str
    person_name: str
    birth_year: int | None = None
    death_year: int | None = None
    identified_gaps: list[str]
    leads: list[ResearchLeadModel]
    local_findings: list[str]
    recommended_strategy: str
    backend_used: str | None = None
    model_used: str | None = None


class CreateResearchRunRequest(BaseModel):
    """The people one run works for, and whether an already answered search is queued again."""

    person_ids: list[str] = Field(min_length=1)
    note: str = ""
    force: bool = False
    reference_year: int | None = None


class ResearchRunModel(BaseModel):
    """One working session over chosen people."""

    id: str
    note: str
    created_at: str


class ResearchItemModel(BaseModel):
    """One queued search: its identity, the people it serves and where it sits."""

    id: str
    run_id: str
    search_key: str
    source_id: str
    surnames: list[str]
    year_from: int | None
    year_to: int | None
    person_ids: list[str]
    state: str
    state_reason: str
    created_at: str
    updated_at: str


class ResearchRunCreatedModel(BaseModel):
    """The run and every item written with it, skipped people included with their reason."""

    run: ResearchRunModel
    items: list[ResearchItemModel]


class ResearchLogEntryModel(BaseModel):
    """One search as it was recorded, kept even when it found nothing."""

    id: str
    search_key: str
    source_id: str
    terms: str
    outcome: str
    note: str
    searched_at: str


class PasteResearchResultsRequest(BaseModel):
    """A pasted results page for one item, and the model choices used to read it."""

    text: str = Field(min_length=1)
    document_type: str = "immigration_record"
    ai_backend: str | None = None
    model_id: str | None = None


class PasteResearchResultsModel(BaseModel):
    """What the pasted page produced: every candidate row, the outcome and the proposals."""

    item_id: str
    outcome: str
    state: str
    rows: list[str]
    reasons: list[str]
    warning: str | None
    proposal_ids: list[str]


class AssistedChallengeModel(BaseModel):
    """The challenge as the browser drew it: a relayed picture, or a kind that needs a window."""

    kind: str
    image: str | None = None
    note: str = ""


class AssistedRunModel(BaseModel):
    """One step of an assisted search: the page, the challenge, or what was recorded."""

    item_id: str
    kind: str
    message: str
    session_id: str | None = None
    challenge: AssistedChallengeModel | None = None
    pasted: PasteResearchResultsModel | None = None
    state: str | None = None


class AssistedAnswerRequest(BaseModel):
    """The user's captcha answer, typed into the open session."""

    answer: str = Field(min_length=1)


class DocumentIntakeRequest(BaseModel):
    """Request to ingest and analyze a local document."""

    file_path: str | None = None
    file_content_base64: str | None = None
    file_name: str | None = None
    document_type: str = "certificate"
    subject_person_id: str | None = None
    title: str | None = None
    raw_text: str | None = None
    ai_backend: str | None = None
    ai_base_url: str | None = None
    model_id: str | None = None


class DocumentIntakeResponse(BaseModel):
    """Result of analyzing and proposing evidence from a document."""

    media_id: str
    source_id: str
    file_path: str
    document_type: str
    transcription: str
    segments_count: int
    proposals_created: int
    proposal_ids: list[str]
    ai_backend: str | None = None
    model_id: str | None = None
    #: Arrival records: the passenger rows read, one reason per row not queued, and the page's
    #: own warning when it stated more results than were read. Additive: other types send none.
    arrival_rows: list[str] = []
    arrival_reasons: list[str] = []
    arrival_warning: str | None = None


class BulkImportRequest(BaseModel):
    folder_path: str
    mode: str = "selected_person"
    subject_person_id: str | None = None
    ai_backend: str | None = None
    ai_base_url: str | None = None
    model_id: str | None = None


class BulkImportResponse(BaseModel):
    run_id: str
    mode: str
    folder_path: str
    files_discovered: int
    files_processed: int
    proposals_created: int
    unmatched: int
    duplicates_skipped: int
    failed: int
    details: list[dict[str, object]]

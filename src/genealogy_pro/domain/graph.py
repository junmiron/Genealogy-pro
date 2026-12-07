"""The graph traversal port (openspec/specs AD-2, openspec/config.yaml `domain-model`).

Lineage here is *derived*, never stored: there is no child-of edge anywhere in this application. A
parent-child relationship exists because a claim says so, which is what lets two competing sets of
parents coexist for one child (SPEC §4). So traversal asks claims who their witnesses are, rather
than walking a tree that would have already chosen an answer.

The port lives in `domain` and the SQLite implementation in `storage`, because everything
downstream -- projection, reports, FAN analysis, the MCP tools -- consumes traversals without being
allowed to know which engine answers. Neo4j remains an optional adapter (AD-2), and a second one
must not force a change of vocabulary on its consumers.

Two rules every implementation owes the caller:

**Depth is capped.** An ancestor walk over a mis-entered adoption loop, or simply over a very deep
aristocratic pedigree, must terminate at a stated depth rather than exhaust memory.

**Cycles must not hang.** Claim data can assert that A descends from B and B from A. Recursive SQL
with no visited set would spin forever on that, so traversal carries where it has been and refuses
to return to it. A cycle is bad data, not a reason for the application to stop responding.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    EvidenceType,
    LineageRole,
    ProviderKind,
    SourceTier,
)

#: Ceiling on any single traversal. Well beyond any real pedigree (about 10 generations per
#: century), and low enough that a mistake in the caller cannot ask for an unbounded walk.
MAX_TRAVERSAL_DEPTH: int = 25


@dataclass(frozen=True, slots=True)
class LineageEdge:
    """One parent-child link, as asserted by one claim at one generation distance.

    The claim id travels with the edge because a relationship that cannot be traced to its evidence
    is not a fact -- it is a guess with a line drawn through it. `role` carries what the record
    stated about the *parent* end of this link (`mother`, `father` or plain `parent`), so projection
    never has to re-guess a position the source already gave (ADR-012).
    """

    child_id: str
    parent_id: str
    claim_id: str
    role: LineageRole
    status: ClaimStatus
    score: int | None
    depth: int


@dataclass(frozen=True, slots=True)
class SupportedBy:
    """One piece of evidence and the whole chain behind it.

    Every field exists so a conclusion can be audited without a second query: the quotation, the
    document that carries it, who issued that document, and which original record this copy descends
    from (`root_original_ids` holds the source itself when no lineage has been attributed). SPEC
    §10 wants evidence visible beside conclusions, not one click away.

    Plural because a derivative can legitimately descend from several originals -- a baptismal
    *index* transcribed from a run of entries is one copy of many records. Naming one of them as
    "the" original would be an invention, so all attributed ancestors are reported and the caller
    decides how to display them.
    """

    claim_id: str
    evidence_id: str
    evidence_type: EvidenceType
    extracted_text: str
    confidence: int | None
    transcript_segment_ids: tuple[str, ...]
    source_id: str
    source_title: str
    citation: str
    #: When the document itself was created or published, as written (SPEC §5's chain leg). NULL
    #: means nobody stated it, which the chain reports rather than guessing (SPEC §4).
    record_date: str | None
    #: Where the document is held: SPEC §1 story 5's "repository". NULL means nobody named one.
    repository_reference: str | None
    #: The day this copy was seen, exactly as stored.
    retrieved_at: str
    tier: SourceTier
    provider_id: str
    provider_name: str
    provider_kind: ProviderKind
    root_original_ids: tuple[str, ...]
    quality: int | None
    analysis_note: str


@dataclass(frozen=True, slots=True)
class ClaimExplanation:
    """A claim with every supporting chain attached -- SPEC §13's single-call explainability path.

    Empty `supported_by` means nothing stands behind the conclusion. The repositories will not let
    a live claim reach that state (SPEC §4), so arriving here means rows written around them --
    which is precisely when a researcher must be shown the emptiness rather than be told there is
    nothing to see.
    """

    claim_id: str
    claim_type: ClaimType
    subject_person_id: str
    status: ClaimStatus
    score: int | None
    supported_by: tuple[SupportedBy, ...]

    @property
    def source_ids(self) -> frozenset[str]:
        return frozenset(record.source_id for record in self.supported_by)

    @property
    def root_original_ids(self) -> frozenset[str]:
        """Distinct original records behind the supports -- what independence counts (SPEC §5)."""
        return frozenset(root for record in self.supported_by for root in record.root_original_ids)


@runtime_checkable
class GraphStore(Protocol):
    """Read-only traversal over claims-as-edges.

    Implementations must not invent statuses: `statuses` says which claims count as asserting a
    link, and it is required rather than defaulted so that "which conclusions draw the tree" is
    always an explicit decision of the caller (SPEC §5's thresholds belong to the policy module).
    """

    def ancestors(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...], max_depth: int
    ) -> tuple[LineageEdge, ...]:
        """Every ancestor link within `max_depth` generations, with the claim asserting it."""

    def descendants(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...], max_depth: int
    ) -> tuple[LineageEdge, ...]:
        """Every descendant link within `max_depth` generations."""

    def relatives(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...], max_depth: int
    ) -> tuple[LineageEdge, ...]:
        """Every link within `max_depth` hops, in both directions from `person_id`.

        A sibling is neither an ancestor nor a descendant of the root: it is reached by climbing to
        a shared parent and coming back down. Collateral relatives (SPEC §4) therefore need a walk
        that turns around, and it has to be one query -- two walks is two round trips for one view.
        """

    def parents_of(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...]
    ) -> tuple[LineageEdge, ...]:
        """Direct parent links only -- the claim-role query a person page needs first.

        Two edges here with different parents is not an error to resolve: it is competing evidence
        and must be shown as such (SPEC §4).
        """

    def children_of(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...]
    ) -> tuple[LineageEdge, ...]:
        """Direct child links only."""

    def explain_claim(self, claim_id: str) -> ClaimExplanation | None:
        """The full provenance path for one conclusion in a single call (SPEC §13)."""

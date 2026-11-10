"""Hand-entered evidence: citation, extract, conclusion (Task 1.7; SPEC §4).

A fact typed from a record page is treated exactly like a document the file brought in: it
gets a provider (the researcher), a citation (mandatory — a source nobody can cite is not a
source), an extract quoting the record, and a conclusion that cites it and waits in the
review queue as HYPOTHESIS. The researcher's own keyboard is not exempt from the demand the
project makes of tree sites; exempting it is how unsourced lineages come back.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from genealogy_pro.capture.media import CaptureError
from genealogy_pro.domain.entities import Claim, Evidence, Provider, Source
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    EvidenceType,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.evidence.rescoring import rescore_claim
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    EvidenceRepository,
    PersonRepository,
    ProviderRepository,
    RepositoryError,
    SourceRepository,
)

#: The provider row every hand-entered fact hangs off. One row, found by exact name: the
#: researcher is a single producer, and inventing a new provider per session would scatter
#: every manual citation across identical rows nobody can deduplicate later.
MANUAL_PROVIDER_NAME: Final[str] = "Manual capture (researcher)"

#: Claims a single typed fact can honestly make. Lineage and identity claims need role edges
#: or a merge decision — entering one here would write a conclusion without the edges that
#: make it traversable, so the command refuses and names the flow that owns them.
DEFAULT_EVIDENCE_TYPE: Final[dict[ClaimType, EvidenceType]] = {
    ClaimType.BIRTH: EvidenceType.BIRTH_DATE,
    ClaimType.DEATH: EvidenceType.DEATH_DATE,
    ClaimType.MARRIAGE: EvidenceType.MARRIAGE_RELATIONSHIP,
    ClaimType.OCCUPATION: EvidenceType.OCCUPATION,
    ClaimType.RESIDENCE: EvidenceType.RESIDENCE,
    ClaimType.MIGRATION: EvidenceType.IMMIGRATION,
}

#: Default tier for a typed transcription. SECONDARY, not PRIMARY: what the researcher
#: transcribed is one person's copy of a record seen once, and letting the keyboard hand
#: itself the top source weight (SPEC §5) would inflate every hand-entered fact by default.
DEFAULT_TIER: Final[SourceTier] = SourceTier.SECONDARY


@dataclass(frozen=True, slots=True)
class EvidenceOptions:
    """The researcher's statements while entering one fact: what, about whom, from where."""

    person_id: str
    claim_type: ClaimType
    extracted_text: str
    citation: str
    title: str
    value: str | None = None
    date: str | None = None
    url: str | None = None
    tier: SourceTier = DEFAULT_TIER
    evidence_type: EvidenceType | None = None
    created_or_published: str | None = None
    language: str | None = None


@dataclass(frozen=True, slots=True)
class CapturedEvidence:
    """The ids one capture wrote, so the caller can name what now exists."""

    provider_id: str
    source_id: str
    evidence_id: str
    claim_id: str
    reused_source: bool


def add_evidence(
    conn: sqlite3.Connection, options: EvidenceOptions, *, at: datetime | None = None
) -> CapturedEvidence:
    """Write provider, source, extract and conclusion as one honest unit.

    Citing the same document again (same provider, title, citation, tier) reuses the source
    row — a second extract from one act is evidence, not a second act. Everything commits
    together or nothing does: a conclusion that lost its citation on the way in is the exact
    orphan the schema was built to make impossible.
    """
    if options.claim_type not in DEFAULT_EVIDENCE_TYPE:
        raise CaptureError(
            f"{options.claim_type.value} is not a fact one typed line can settle; lineage and "
            "identity claims enter through role edges, which this command never writes"
        )
    evidence_type = options.evidence_type or DEFAULT_EVIDENCE_TYPE[options.claim_type]

    if PersonRepository(conn).get(options.person_id) is None:
        raise CaptureError(
            f"no live person {options.person_id}: a conclusion has to be about somebody who exists"
        )

    moment = at or datetime.now(UTC)
    citation = options.citation
    if options.url is not None and options.url not in citation:
        # There is no url column on `source` because a source's address lives in its citation,
        # where a reader will find it; storing it in a hidden second field is where URLs go to
        # be forgotten. The access date travels with it — an archive page changes behind a URL.
        citation = f"{citation}. {options.url} (accessed {moment.strftime('%Y-%m-%d')})"

    if conn.in_transaction:
        raise RepositoryError(
            "capture needs its own transaction: finish or roll back the open one first"
        )
    conn.execute("BEGIN IMMEDIATE")
    try:
        provider_repo = ProviderRepository(conn)
        provider = provider_repo.find_by_name(MANUAL_PROVIDER_NAME)
        if provider is None:
            provider = Provider(
                id=new_id(IdPrefix.PROVIDER), name=MANUAL_PROVIDER_NAME, kind=ProviderKind.MANUAL
            )
            provider_repo.create(provider, reason="manual capture entry point", at=at)

        source_repo = SourceRepository(conn)
        source = Source(
            id=new_id(IdPrefix.SOURCE),
            provider_id=provider.id,
            title=options.title,
            citation=citation,
            retrieved_at=moment,
            tier=options.tier,
            created_or_published=options.created_or_published,
            language=options.language,
        )
        identical = source_repo.find_identical(source)
        reused_source = identical is not None
        if identical is not None:
            source = identical
        else:
            source_repo.create(source, reason="citation typed by hand", at=at)

        evidence = Evidence(
            id=new_id(IdPrefix.EVIDENCE),
            source_id=source.id,
            evidence_type=evidence_type,
            extracted_text=options.extracted_text,
            created_at=moment,
        )
        EvidenceRepository(conn).create(evidence, reason="extract typed by hand", at=at)

        claim = Claim(
            id=new_id(IdPrefix.CLAIM),
            claim_type=options.claim_type,
            subject_person_id=options.person_id,
            status=ClaimStatus.HYPOTHESIS,
            value=options.value,
            event_date=options.date,
        )
        ClaimRepository(conn).create(
            claim,
            [evidence.id],
            reason="manual capture awaiting review",
            at=at,
        )
        #: The number and its explanation are written in the same transaction as the conclusion:
        #: a claim that exists on disk without a score is a claim the tree cannot band and the
        #: proof gate can never admit (SPEC §5, §14 acceptance 3).
        rescore_claim(conn, claim.id, reason="scored at capture", at=at)
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")

    return CapturedEvidence(
        provider_id=provider.id,
        source_id=source.id,
        evidence_id=evidence.id,
        claim_id=claim.id,
        reused_source=reused_source,
    )

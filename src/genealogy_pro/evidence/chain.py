"""The reasoning path behind one conclusion (Task 1.14; SPEC §1 story 5, §14 acceptance 4).

Pure on purpose. Nothing here opens a database, reads a policy pack, or looks at a clock: it takes
the legs somebody else read and says what they add up to. That is what makes "not proven" testable
without a database, and what stops the CLI, the API and the browser from each inventing their own
wording for the same verdict (ADR-019).

Two lists come out of this module and they mean different things:

- `failed_conditions` — SPEC §5's gate, in §5's order. A condition failed, and the chain names it.
- `gaps` — legs the chain does not have. Absence is reported as a fact about the data (SPEC §4:
  "absence is a value, never a lie by omission"), never as a verdict (ADR-020).

Neither is a percentage. A score is points against a policy's own budget; presenting it as a
probability is the defect this project was built to remove.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from genealogy_pro.domain.entities import Contradiction, ProvenanceEvent
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, ConfidenceBand
from genealogy_pro.domain.graph import SupportedBy
from genealogy_pro.domain.scoring import ComponentScore

#: A rejected conclusion is still on the record (SPEC §12), but it is not a claim the chain is
#: defending: the verdict says so before any of the legs are read.
_WITHDRAWN: Final[frozenset[ClaimStatus]] = frozenset({ClaimStatus.REJECTED})

#: Bands read as a working lead rather than a finding (SPEC §5's gradation).
_LEADS: Final[frozenset[ConfidenceBand]] = frozenset(
    {ConfidenceBand.SPECULATIVE, ConfidenceBand.POSSIBLE, ConfidenceBand.PROBABLE}
)


@dataclass(frozen=True, slots=True)
class ChainSegment:
    """One transcribed span of one media object, carrying its own confidence (SPEC §5's chain).

    Segment-level confidence is what makes a legible line and a scrawl distinguishable; a page with
    one blended number would let the legible part vouch for the unreadable one.
    """

    segment_id: str
    text: str
    confidence: int
    model_id: str | None


@dataclass(frozen=True, slots=True)
class ChainMedia:
    """The file behind an extract: where it is, what it is, and what has been read off it.

    `evidence_ids` names the extracts that quote this media's segments, so the chain can say which
    quotation came from which page rather than dumping a pile of transcription beside the claim.
    """

    media_id: str
    role: str
    locator: str
    mime_type: str
    sha256: str | None = None
    captured_at: str | None = None
    segments: tuple[ChainSegment, ...] = ()
    evidence_ids: tuple[str, ...] = ()

    @property
    def is_local(self) -> bool:
        """True when the bytes are on this machine, false when only an address is known."""
        return not self.locator.startswith(("http://", "https://"))


@dataclass(frozen=True, slots=True)
class ChainClaim:
    """The conclusion itself: what it asserts, who it is about, and the stamp it carries.

    The band and the pack version come from the claim row rather than being recomputed here: SPEC
    §10 requires a stored conclusion to survive a later threshold change, so the chain reports the
    verdict and the pack that produced it, side by side.
    """

    claim_id: str
    claim_type: ClaimType
    subject_person_id: str
    status: ClaimStatus
    band: ConfidenceBand | None
    score: int | None
    policy_version: int | None
    #: The name the person record carries, if it carries one: a chain that prints `PER-...` where a
    #: name exists is a chain that made the researcher go looking (SPEC §1 story 5).
    subject_label: str | None = None


@dataclass(frozen=True, slots=True)
class ChainLegs:
    """The legs a traversal cannot express (ADR-018): arithmetic, conflicts, media, trail.

    A bundle rather than six arguments because every reader -- CLI, API, report -- reads the same
    set, and a bundle cannot hand over five of them and call the chain complete.
    """

    media: tuple[ChainMedia, ...] = ()
    conflicts: tuple[Contradiction, ...] = ()
    calculation: tuple[ComponentScore, ...] = ()
    #: The audit trail, oldest first: SPEC §1 story 5's "reasoning path".
    trail: tuple[ProvenanceEvent, ...] = ()
    #: SPEC §5's gate conditions that failed, in §5's order. Empty means the gate passes.
    gate_failures: tuple[str, ...] = ()
    #: Breaks in the append-only log, reported rather than papered over (ADR-020).
    integrity: tuple[str, ...] = ()
    #: Title of every source the chain names, including the root originals a witness descends from.
    #: Traversal returns root *ids*; printing `SRC-...` where a title exists makes the reader
    #: look the document up (SPEC §4).
    source_titles: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProvenanceChain:
    """Everything SPEC §1 story 5 asks for when a researcher clicks a conclusion."""

    claim_id: str
    claim_type: ClaimType
    subject_person_id: str
    subject_label: str | None
    status: ClaimStatus
    band: ConfidenceBand | None
    score: int | None
    policy_version: int | None
    verdict: str
    #: The gate's own answer (ADR-019), separate from the wording so a report can test it.
    proven: bool
    failed_conditions: tuple[str, ...]
    witnesses: tuple[SupportedBy, ...]
    media: tuple[ChainMedia, ...]
    conflicts: tuple[Contradiction, ...]
    calculation: tuple[ComponentScore, ...]
    trail: tuple[ProvenanceEvent, ...]
    gaps: tuple[str, ...]
    #: Breaks in the append-only log, reported rather than papered over (ADR-020).
    integrity: tuple[str, ...] = ()
    #: Title of every source the chain names, including the root originals a witness descends from.
    source_titles: Mapping[str, str] = field(default_factory=dict)

    def source_count(self) -> int:
        """Distinct documents standing behind the conclusion, not extract rows.

        Two quotations from one register page are one source with two witnesses (SPEC §4).
        """
        return len({witness.source_id for witness in self.witnesses})

    def segments(self) -> tuple[ChainSegment, ...]:
        """Every transcription recorded for this chain's media, in media order."""
        return tuple(segment for item in self.media for segment in item.segments)

    def open_conflicts(self) -> tuple[Contradiction, ...]:
        """Disagreements still blocking proof; resolved ones stay in `conflicts` (SPEC §4)."""
        return tuple(conflict for conflict in self.conflicts if conflict.resolution is None)

    def original_labels(self, witness: SupportedBy) -> tuple[str, ...]:
        """The root originals a witness descends from, named where a name exists.

        A root the chain cannot name keeps its id: the read has no title for it, and inventing one
        would be supplying a value the database never recorded (SPEC §4).
        """
        return tuple(
            self.source_titles.get(source_id) or source_id
            for source_id in witness.root_original_ids
        )


#: Claim types in the words a researcher uses, never the column name (SPEC §4: the reader is a
#: person, not a schema). An unknown type is echoed, never invented.
_CLAIM_WORDS: Final[dict[ClaimType, str]] = {
    ClaimType.PARENT_CHILD: "parentage",
    ClaimType.MARRIAGE: "marriage",
    ClaimType.BIRTH: "birth",
    ClaimType.DEATH: "death",
    ClaimType.OCCUPATION: "occupation",
    ClaimType.RESIDENCE: "residence",
    ClaimType.MIGRATION: "migration",
    ClaimType.IDENTITY_MATCH: "identity match",
    ClaimType.NAME_VARIANT: "name variant",
}


def claim_word(claim_type: ClaimType) -> str:
    """One claim type as a phrase, so a chain reads as a sentence rather than a table dump."""
    return _CLAIM_WORDS.get(claim_type, str(claim_type.value).replace("_", " "))


def _band_word(band: ConfidenceBand | None) -> str:
    """A band as a phrase a researcher reads, never as an enum name."""
    return "unscored" if band is None else str(band.value).replace("_", " ")


def _verdict(status: ClaimStatus, band: ConfidenceBand | None, failures: Sequence[str]) -> str:
    """The sentence SPEC §5 wants, with the reason beside it rather than inside it.

    `status` is what a researcher decided; this is what the evidence supports now. A claim decided
    `PROVEN` in January whose best witness was retired in March reads "not proven" here, and the
    chain shows which condition broke (ADR-019).
    """
    if status in _WITHDRAWN:
        return "withdrawn -- decided against, and kept on the record"
    if not failures:
        return "proven"
    if band is None:
        return "not proven -- no score has ever been recorded for this conclusion"
    if band in _LEADS:
        return f"not proven -- {_band_word(band)} is as far as this evidence goes"
    return "not proven"


def _gaps(
    witnesses: Sequence[SupportedBy],
    media: Sequence[ChainMedia],
    calculation: Sequence[ComponentScore],
    trail: Sequence[ProvenanceEvent],
) -> tuple[str, ...]:
    """Legs the chain does not have, phrased as what the data says rather than what is missing.

    A settled disagreement is not a gap, and neither is the absence of a conflict: reporting "no
    disagreement recorded" as a missing leg would make every clean conclusion look incomplete.
    """
    gaps: list[str] = []
    if not witnesses:
        gaps.append("no extract is quoted for this conclusion")
    else:
        sources = {witness.source_id: witness for witness in witnesses}
        unanchored = sum(1 for witness in sources.values() if not witness.repository_reference)
        if unanchored:
            gaps.append(f"{unanchored} of {len(sources)} sources name no repository")
        if not media:
            gaps.append("no scan, photograph or pdf attached to this conclusion")
        elif not any(item.segments for item in media):
            gaps.append("no transcription recorded for the attached media")
    if not calculation:
        gaps.append("no confidence calculation stored: the total has no parts to show")
    if not trail:
        gaps.append("no audit trail recorded for this conclusion")
    return tuple(gaps)


def build_chain(
    claim: ChainClaim, witnesses: Sequence[SupportedBy], legs: ChainLegs
) -> ProvenanceChain:
    """Assemble the chain and state plainly what it does not have.

    `gate_failures` comes from `ClaimRepository.proof_check`, the only place SPEC §5's gate is
    evaluated: a builder that computed its own verdict would be a second gate, and two gates that
    can disagree is how one conclusion reads proven and unproven in the same screen (ADR-019).
    """
    failures = legs.gate_failures
    return ProvenanceChain(
        claim_id=claim.claim_id,
        claim_type=claim.claim_type,
        subject_person_id=claim.subject_person_id,
        subject_label=claim.subject_label,
        status=claim.status,
        band=claim.band,
        score=claim.score,
        policy_version=claim.policy_version,
        verdict=_verdict(claim.status, claim.band, failures),
        proven=not failures and claim.status is not ClaimStatus.REJECTED,
        failed_conditions=failures,
        witnesses=tuple(witnesses),
        media=legs.media,
        conflicts=legs.conflicts,
        calculation=legs.calculation,
        trail=legs.trail,
        gaps=_gaps(witnesses, legs.media, legs.calculation, legs.trail),
        integrity=legs.integrity,
        source_titles=legs.source_titles,
    )

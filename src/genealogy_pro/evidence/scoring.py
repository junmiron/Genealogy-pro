"""Deterministic scoring of a claim from its supporting evidence (SPEC §5).

Pure: no clock, no database, no model. Given the same records and the same policy, the same number
comes out -- in 2026 or in 2036, on any machine. That is what lets a conclusion be re-derived after
a model change, an import, or a decade of other edits, and it is why every constant lives in
:mod:`genealogy_pro.evidence.policy` rather than here: this module composes numbers, it does not own
them. The result type is the domain's :class:`~genealogy_pro.domain.scoring.ComponentScores`, so
storage can persist a score without importing anything from this package (openspec/config.yaml).

The gate that turns a score into `PROVEN` status is *not* here either. It needs counts only storage
has -- distinct sources, distinct root originals, provenance completeness -- and lives in
``ClaimRepository.proof_check``, which refuses the write (ADR-004). Scoring produces a number and an
explanation; storage decides whether a conclusion may be labelled proven.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.enums import ScoreComponent, SourceTier
from genealogy_pro.domain.scoring import ComponentScore, ComponentScores, round_half_up
from genealogy_pro.evidence.policy import DEFAULT_POLICY, ConfidencePolicy, PolicyError

#: Every source whose record type was never stated shares this bucket. An unstated type is a gap in
#: what we recorded, not a second genre of document: counting each unknown separately would hand
#: independence points for missing metadata.
_UNKNOWN_RECORD_TYPE: Final[str] = ""


@dataclass(frozen=True, slots=True)
class SupportingRecord:
    """One piece of evidence supporting one claim, reduced to what scoring reads.

    Deliberately not the ORM row: scoring must be runnable on a hypothetical evidence set ("what if
    this citation were primary?") and on rows read from any store, without dragging SQL along.
    """

    evidence_id: str
    tier: SourceTier
    provider_id: str
    #: The pack's record type (`parish_baptism`, `civil_birth`). Distinct types are what make two
    #: documents independent rather than two copies of one story.
    record_type: str | None = None
    #: GEDCOM `QUALITY_OF_DATA` asserted on the SUPPORTS edge. None means nothing was asserted -- a
    #: different claim from an asserted 0 (SPEC §5).
    asserted_quality: int | None = None
    #: Whole years between the document's own creation or publication date and the event it reports;
    #: None when either date is unknown. See migration 0004 / ADR-007 -- this is not `retrieved_at`.
    years_since_event: int | None = None


@dataclass(frozen=True, slots=True)
class Conflicts:
    """The conflict picture of one claim, as scoring needs it (Task 1.3 produces these).

    Three counts rather than a richer object because SPEC §5's `consistency` component has exactly
    four states, and precedence between them is the only judgement scoring makes here.
    """

    unresolved_major: int = 0
    unresolved_minor: int = 0
    resolved_in_favour: bool = False

    def __post_init__(self) -> None:
        for field_name in ("unresolved_major", "unresolved_minor"):
            count = getattr(self, field_name)
            if count < 0:
                raise ValueError(f"{field_name} must not be negative, got {count}")


def record_strength(record: SupportingRecord, policy: ConfidencePolicy = DEFAULT_POLICY) -> float:
    """What one document is worth as evidence -- the yardstick for ranking as well as scoring.

    Public because ranking two competing alternatives has to use *this* number and not a second
    formula beside it (`evidence/validation.py`). A recommendation computed from a different scale
    could favour the side the score then disagrees with, which is v3's four-definitions-of-proven
    defect wearing a smaller hat.

    An asserted citation quality governs (SPEC §5): a source's tier describes the document while
    QUAY describes this particular statement inside it -- primary information for the baptism the
    register records, hearsay for the grandparent named in passing. The one exception is
    user-generated or oral material: §5 says those never establish proof on their own, so typing
    "3" into a citation field may demote what a tree contributes but never promote it to primary.
    """
    tier_score = policy.tier_score(record.tier)
    if record.asserted_quality is None:
        return tier_score

    asserted = policy.asserted_quality_score(record.asserted_quality)
    if record.tier.user_generated:
        return min(asserted, tier_score)
    return asserted


def _independence(evidence: Sequence[SupportingRecord], policy: ConfidencePolicy) -> float:
    """Breadth of coverage on a graded scale (SPEC §5).

    Distinct *kinds* of document and distinct providers, because two entries copied from the same
    register into two websites are one story told twice. The binary safety rule -- two independent
    root originals -- is the proof gate's job and counts lineage instead; the two are computed on
    different rules deliberately.
    """
    kinds = {
        record.record_type if record.record_type is not None else _UNKNOWN_RECORD_TYPE
        for record in evidence
    }
    providers = {record.provider_id for record in evidence}
    raw = (len(kinds) - 1) * policy.independence_per_extra_record_type + (
        len(providers) - 1
    ) * policy.independence_per_extra_provider
    return min(max(raw, 0.0), 1.0)


def _consistency(conflicts: Conflicts, policy: ConfidencePolicy) -> float:
    """Precedence between SPEC §5's four consistency states.

    An unresolved major conflict dominates everything else: one contradiction the researcher has not
    resolved is not diluted by a pile of otherwise-agreeing documents, which is why its value is an
    exact zero rather than a small number.
    """
    if conflicts.unresolved_major > 0:
        return policy.consistency_unresolved_major
    if conflicts.unresolved_minor > 0:
        return policy.consistency_unresolved_minor
    if conflicts.resolved_in_favour:
        return policy.consistency_resolved_in_favour
    return policy.consistency_no_conflict


def _gaps(evidence: Sequence[SupportingRecord]) -> tuple[str, ...]:
    """What is missing from the evidence set, phrased so a low score is actionable.

    A number without reasons teaches a researcher nothing; these strings are what M1's coverage-gap
    dashboard lists next to each claim. They travel with the score and are never stored -- see
    :attr:`ComponentScores.gaps`.
    """
    total = len(evidence)
    gaps: list[str] = []

    untyped = sum(1 for record in evidence if record.record_type is None)
    if untyped:
        gaps.append(
            f"{untyped} of {total} supporting records state no record type, so independence cannot "
            "count them as separate kinds of document"
        )

    undated = sum(1 for record in evidence if record.years_since_event is None)
    if undated:
        gaps.append(
            f"{undated} of {total} documents have no recorded creation date, so event proximity "
            "scores them as unknown"
        )

    return tuple(gaps)


def score_claim(
    evidence: Sequence[SupportingRecord],
    conflicts: Conflicts | None = None,
    *,
    policy: ConfidencePolicy = DEFAULT_POLICY,
) -> ComponentScores:
    """Score a claim from its supporting evidence -- closed form, deterministic (SPEC §5).

    ``score = round(sum(weight_i * value_i))`` over the five components, each value in [0, 1]:

    ``source_quality``
        The best document governs (`max`, not `mean`): a primary certificate is not diluted by weak
        citations beside it, though those still count toward corroboration and breadth.
    ``independence``
        Distinct record types and providers; see :func:`_independence`.
    ``corroboration``
        A step function of how many pieces of evidence stand behind the claim.
    ``consistency``
        The conflict picture, with unresolved major conflicts dominating.
    ``event_proximity``
        Mean contemporaneity with the event; unknown dates count as 0.40 and pull the mean down
        rather than being skipped.

    Raises:
        PolicyError: an empty evidence set (nothing to explain), or a value outside what policy
            knows -- an out-of-range asserted quality, a negative distance. Each is refused loudly
            because any of them would otherwise arrive as a plausible-looking number.
    """
    if not evidence:
        raise PolicyError(
            "a claim needs at least one piece of supporting evidence to be scored; unscored and "
            "worthless must never share the same number"
        )

    no_conflicts = Conflicts()
    values = {
        ScoreComponent.SOURCE_QUALITY: max(record_strength(record, policy) for record in evidence),
        ScoreComponent.INDEPENDENCE: _independence(evidence, policy),
        ScoreComponent.CORROBORATION: policy.corroboration_value(len(evidence)),
        ScoreComponent.CONSISTENCY: _consistency(conflicts or no_conflicts, policy),
        ScoreComponent.EVENT_PROXIMITY: sum(
            policy.proximity_value(record.years_since_event) for record in evidence
        )
        / len(evidence),
    }

    components = tuple(
        ComponentScore(
            component=component,
            value=values[component],
            weight=policy.weight_for(component),
        )
        for component in ScoreComponent
    )
    total = round_half_up(sum(item.points for item in components))

    return ComponentScores(
        policy_version=policy.policy_version,
        components=components,
        total=total,
        gaps=_gaps(evidence),
    )

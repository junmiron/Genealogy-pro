"""The single versioned confidence policy (SPEC §5).

v3 wrote the numbers that decide "proven" into four different places and defined `PROVEN` four
incompatible ways, so one claim could be proven and not-proven at the same time. v4 keeps them here:
one frozen object, one version stamp, read by everything that scores or explains a conclusion.

Two deliberate limits on what this module contains.

**Numbers and tables only.** The arithmetic that combines them is `evidence/scoring.py` (Task 1.2).
Separating the constants from the formula is what lets a stored score be re-derived after that
formula changes, and it keeps a constant nothing reads from becoming code nothing tests.

**Band boundaries are not here.** They live in :mod:`genealogy_pro.domain.enums`, which storage also
reads, and openspec/config.yaml forbids `storage-sqlite` importing this package. So policy *consumes* the
boundaries -- :attr:`min_proven_score` asks ``ConfidenceBand.PROVEN`` for its own floor rather than
writing 95 down a second time (ADR-004).

Thresholds no module needs yet are absent on purpose: merge-candidate bands arrive with identity
resolution in M3, transcription review bands with Task 1.10. A constant nobody reads is a number
nobody tests.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Final

from genealogy_pro.domain.enums import (
    PROOF_GATE,
    ConfidenceBand,
    ProofGate,
    ScoreComponent,
    SourceTier,
)

#: Which ruleset produced a score. Persisted in `claim.policy_version` and
#: `claim_score_component.policy_version`, so a conclusion written under one policy stays readable
#: after the numbers move (SPEC §5). Bump it only together with a SPEC §5 edit.
POLICY_VERSION: Final[int] = 1

#: The weights are a percentage split of one score, so they must sum to the scale itself.
_WEIGHT_TOTAL: Final[int] = 100


class PolicyError(ValueError):
    """A policy was asked for a number it does not hold, or built from numbers that cannot work.

    Callers that already guard bad values keep working because this is a :class:`ValueError`. The
    distinct type is what lets a pack loader tell "this pack asks for a weight that does not exist"
    from a genealogical date error on the same call stack.
    """


# --- tables: total functions over their domain, declared once -------------------

#: SPEC §5 `source_quality`. The best document governs, so scoring takes the maximum of these.
_TIER_SCORES: Final[Mapping[SourceTier, float]] = MappingProxyType(
    {
        SourceTier.PRIMARY: 1.00,
        SourceTier.SECONDARY: 0.80,
        SourceTier.CONTEMPORARY_NARRATIVE: 0.60,
        SourceTier.USER_GENERATED_TREE: 0.25,
        SourceTier.ORAL_HISTORY: 0.10,
    }
)

#: GEDCOM 5.5.1 `QUALITY_OF_DATA` (QUAY) as a fraction, for the citation-level assertion that SPEC
#: §5 says outranks a source's tier. QUAY 3 ("direct evidence") and 2 ("indirect") line up with T1
#: and T2, so an explicit assertion agrees with the tier scale where both are stated. QUAY 1 is
#: "weak data": below a contemporary narrative, but not nothing. QUAY 0 is "data of dubious
#: quality", which adds nothing to `source_quality` while still counting as one witness toward
#: corroboration and breadth -- a worthless statement is still a statement someone made.
_ASSERTED_QUALITY_SCORES: Final[Mapping[int, float]] = MappingProxyType(
    {3: 1.00, 2: 0.80, 1: 0.40, 0: 0.00}
)

#: SPEC §5 `corroboration`, as a step function of how many pieces of evidence support a claim. Four
#: or more all score the same: beyond that, extra copies of the same story corroborate nothing.
_CORROBORATION_STEPS: Final[Mapping[int, float]] = MappingProxyType({1: 0.20, 2: 0.60, 3: 0.85})
_CORROBORATION_CEILING: Final[float] = 1.00

#: SPEC §5 `event_proximity`, ascending by distance so the first match wins. The upper edge is
#: inclusive ("<=" in the spec table): a record created exactly one year after the event is a
#: contemporary source, not a later one.
_PROXIMITY_STEPS: Final[tuple[tuple[int, float], ...]] = (
    (1, 1.00),
    (5, 0.85),
    (15, 0.70),
    (40, 0.60),
)

#: An unknown creation date scores alongside ">40 years", not zero: incomplete metadata is a gap in
#: what we know about the document, not evidence that it says something else.
_PROXIMITY_UNKNOWN: Final[float] = 0.40


def _default_weights() -> Mapping[ScoreComponent, int]:
    """v3's split, carried over unchanged (SPEC §5): 30 / 25 / 20 / 15 / 10."""
    return MappingProxyType(
        {
            ScoreComponent.SOURCE_QUALITY: 30,
            ScoreComponent.INDEPENDENCE: 25,
            ScoreComponent.CORROBORATION: 20,
            ScoreComponent.CONSISTENCY: 15,
            ScoreComponent.EVENT_PROXIMITY: 10,
        }
    )


@dataclass(frozen=True, slots=True)
class ConfidencePolicy:
    """Every number that decides how strongly a claim is supported.

    Frozen and validated at construction because it *is* the explanation of a stored score: a policy
    that could be edited in place would silently rewrite what an old conclusion meant. Overrides go
    through :meth:`with_weights`, which returns a new policy and leaves the original alone.

    The consistency values are named fields rather than a new enum on purpose -- Task 1.3 owns the
    conflict vocabulary, and minting a second word for "unresolved minor" here is exactly the drift
    SPEC §5 exists to prevent.
    """

    policy_version: int = POLICY_VERSION

    #: Pack-overridable emphasis per component. A mapping rather than five fields so that adding a
    #: sixth component cannot leave one weight unassigned: construction requires every key, once.
    weights: Mapping[ScoreComponent, int] = field(default_factory=_default_weights)

    # `consistency` (SPEC §5). Exact zero for an unresolved major conflict: it zeroes the component
    # outright instead of being diluted by a strong average across the other four.
    consistency_no_conflict: float = 1.00
    consistency_resolved_in_favour: float = 0.70
    consistency_unresolved_minor: float = 0.40
    consistency_unresolved_major: float = 0.00

    # `independence` (SPEC §5): the two multipliers of its formula, kept here so the formula in
    # scoring.py carries no literal of its own. Breadth is measured on record types *and* providers;
    # the proof gate counts root originals separately and deliberately (ADR-004).
    independence_per_extra_record_type: float = 0.50
    independence_per_extra_provider: float = 0.30

    #: SPEC §4's tree rule in machine-readable form: a parent link draws a line in the displayed
    #: tree when the strongest live claim on that pair reaches this band. It is a *display* floor,
    #: not a scoring rule -- it decides what a tree shows, never what a stored score means, which is
    #: why it does not move `policy_version`. A pack that wants stricter trees changes this one
    #: field and every reader (CLI, API, UI, report) follows; no display module writes a band down
    #: (ADR-017).
    tree_band_floor: ConfidenceBand = ConfidenceBand.HIGHLY_LIKELY

    def __post_init__(self) -> None:
        if self.policy_version < 1:
            raise PolicyError(
                f"policy_version must be >= 1 so a score can cite it, got {self.policy_version}"
            )
        if not isinstance(self.tree_band_floor, ConfidenceBand):
            raise PolicyError(
                f"tree_band_floor must be a confidence band, got {self.tree_band_floor!r}"
            )
        # Copy before anything else: the caller may still hold this mapping and change it later, and
        # `Mapping` only promises not to mutate it through *this* reference.
        object.__setattr__(self, "weights", MappingProxyType(dict(self.weights)))
        self._validate_weights()

    def _validate_weights(self) -> None:
        """Enforce the three properties that make the weights a percentage split of one score."""
        missing = [component.value for component in ScoreComponent if component not in self.weights]
        if missing:
            raise PolicyError(
                "confidence weights must name every score component exactly once; missing "
                + ", ".join(missing)
            )

        for component, weight in self.weights.items():
            if weight <= 0:
                raise PolicyError(
                    f"weight for {component.value} must be greater than zero, got {weight}"
                )

        total = sum(self.weights.values())
        if total != _WEIGHT_TOTAL:
            breakdown = ", ".join(f"{c.value}={w}" for c, w in self.weights.items())
            raise PolicyError(
                f"confidence weights must total {_WEIGHT_TOTAL}, got {total}: {breakdown}"
            )

    # --- lookups ---------------------------------------------------------------

    def weight_for(self, component: ScoreComponent) -> int:
        """The weight in force for one component.

        No default and no ``KeyError`` guard: construction guarantees all five keys are there, so a
        miss would mean that invariant had already been broken.
        """
        return self.weights[component]

    def tier_score(self, tier: SourceTier) -> float:
        """How much a source of this tier is worth toward `source_quality`."""
        try:
            return _TIER_SCORES[tier]
        except KeyError as exc:
            covered = ", ".join(known.name for known in _TIER_SCORES)
            raise PolicyError(
                f"the policy holds no source_quality score for {tier.name}; it covers {covered}. "
                "A new tier is a change to SPEC §5, not a one-line addition here."
            ) from exc

    def asserted_quality_score(self, quality: int) -> float:
        """What an asserted `QUALITY_OF_DATA` is worth toward `source_quality`.

        SPEC §5 makes the assertion govern where one was made and leaves the tier in force where
        none was -- so this answers only the first case. `None` never reaches here: it means
        "nothing was stated", which is not the same claim as an asserted 0 (SPEC §5).

        Raises:
            PolicyError: outside GEDCOM's 0-3. Clamping a typo into a confidence level would let a
                stray digit move a conclusion.
        """
        try:
            return _ASSERTED_QUALITY_SCORES[quality]
        except KeyError as exc:
            raise PolicyError(
                f"QUALITY_OF_DATA must be 0-3 (GEDCOM 5.5.1), got {quality}; refused rather than "
                "clamped, because a clamped typo becomes a confidence level"
            ) from exc

    def corroboration_value(self, evidence_count: int) -> float:
        """How much having *evidence_count* pieces of evidence is worth.

        Raises:
            PolicyError: zero documents is unscored, not weakly corroborated. Returning the single-
                source step for an empty set would give an unsupported claim the same floor as a
                documented one.
        """
        if evidence_count < 1:
            raise PolicyError(
                f"corroboration needs at least one piece of evidence, got {evidence_count}"
            )
        return _CORROBORATION_STEPS.get(evidence_count, _CORROBORATION_CEILING)

    def proximity_value(self, years_since_event: int | None) -> float:
        """How contemporary a document is with the event it records. ``None`` means unknown.

        Raises:
            PolicyError: a negative distance is somebody's arithmetic error. Scored as submitted it
                would land in the "<= 1 year" step and be rewarded as maximally contemporary.
        """
        if years_since_event is None:
            return _PROXIMITY_UNKNOWN
        if years_since_event < 0:
            raise PolicyError(
                f"event-proximity distance must not be negative, got {years_since_event}; "
                "distance is a magnitude -- take the absolute difference between the dates"
            )
        for limit, value in _PROXIMITY_STEPS:
            if years_since_event <= limit:
                return value
        return _PROXIMITY_UNKNOWN

    # --- bands and the proof gate ---------------------------------------------

    @property
    def min_proven_score(self) -> int:
        """The score a claim needs before `PROVEN` is even discussable.

        This is SPEC §5's 95, read off the band table instead of written here. Storage enforces the
        same boundary and may not import this module, so a second copy would be free to drift -- and
        the two halves of one rule disagreeing is precisely v3's bug.
        """
        return ConfidenceBand.PROVEN.lower_bound

    @property
    def proof_gate(self) -> ProofGate:
        """The counts required alongside the score (SPEC §5, ADR-004). Domains' instance, shared."""
        return PROOF_GATE

    def band_for(self, score: int) -> ConfidenceBand:
        """Which band a score falls in -- delegated to domain's table, the only copy of the edges.

        Raises:
            ValueError: a score outside 0-100 is a scoring bug, and saying so beats clamping it into
                `proven` or `speculative`.
        """
        return ConfidenceBand.from_score(score)

    # --- overrides -------------------------------------------------------------

    def with_weights(self, **overrides: int) -> ConfidencePolicy:
        """This policy with some weights replaced, still totalling 100. Returns a new policy.

        Region packs (Task 1.8) are the only expected caller: Galicia may weigh source quality above
        record breadth. The version is deliberately *not* bumped -- the rules did not change, only
        their emphasis. What makes an override reproducible is that scoring
        stores the weight actually used per component row (`claim_score_component.weight`), while
        :attr:`is_default` records that a tuned policy was in force at all.

        Raises:
            PolicyError: on a component name that does not exist (a misspelling would otherwise be
                ignored and the score would look entirely normal), or when the result no longer sums
                to 100 -- which names the total it did reach, because two edited numbers are not
                something anyone can add up correctly by eye.
        """
        names = [component.value for component in ScoreComponent]
        unknown = sorted(set(overrides) - set(names))
        if unknown:
            raise PolicyError(
                f"unknown weight {', '.join(unknown)}; the components are {', '.join(names)}"
            )

        merged = dict(self.weights)
        for name, weight in overrides.items():
            merged[ScoreComponent(name)] = weight
        return replace(self, weights=merged)

    @property
    def is_default(self) -> bool:
        """Whether these are the unmodified v4 numbers.

        Equality is by value, so a policy rebuilt from stored component rows compares equal to
        :data:`DEFAULT_POLICY`: an explanation can then say "scored under the default policy"
        without carrying a flag alongside it.
        """
        return self == DEFAULT_POLICY


#: The policy every module reads unless a region pack says otherwise.
DEFAULT_POLICY: Final[ConfidencePolicy] = ConfidencePolicy()

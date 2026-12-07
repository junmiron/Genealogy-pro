"""A confidence score together with the explanation attached to it (SPEC §5, §10).

The shape lives in the domain rather than in `evidence/` because both ends of a score need it and
those ends may not meet: :func:`genealogy_pro.evidence.scoring.score_claim` computes one while
``ClaimRepository.set_score`` persists one, and openspec/config.yaml forbids storage importing the
evidence engine. SPEC §10 names this type `ComponentScores` and imports it from `domain` for that
reason.

It is a value object with teeth, not a bag of fields. An explanation whose parts do not add up to
its total cannot be constructed at all, so "the panel says 97 while the number beside it says 84" --
v3's defect, and the reason this project exists -- is unrepresentable rather than merely
discouraged. The checks sit on construction instead of at the database door because a score also
arrives from other places: an explanation panel rebuilding one from JSON, a recorded model
suggestion being replayed, a researcher comparing two hypotheses that were never stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from genealogy_pro.domain.enums import ConfidenceBand, ScoreComponent


def round_half_up(amount: float) -> int:
    """Nearest integer, halves away from zero.

    Python's :func:`round` is banker's rounding: 48.5 becomes 48 while 95.5 becomes 96, so two
    claims one point apart would be rounded by opposite rules and "why is that one proven and this
    one not?" would have an answer no researcher could reproduce in a spreadsheet. Decimal keeps the
    half exact rather than trusting a float's binary shadow of it -- a score is built from sums of
    exactly the kind where `0.1 + 0.2` is not `0.3`.
    """
    return int(Decimal(str(amount)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True, slots=True)
class ComponentScore:
    """One component's value and the weight actually applied to it (SPEC §5).

    The weight travels with the row because weights are pack-overridable: a stored
    `policy_version` alone would not pin down what 20 meant in whichever region pack scored this
    claim, and an explanation has to stay readable years after other packs were installed.
    """

    component: ScoreComponent
    value: float
    weight: int

    def __post_init__(self) -> None:
        # Coercion is the guard, and it runs on every path -- including a score rebuilt from JSON by
        # an explanation panel, where no type checker was ever in the room. The column carries no
        # CHECK on purpose (SPEC §10 keeps vocabularies in `enums.py`), so this is where a word gets
        # refused before it lands and is read back years later as nonsense.
        try:
            component = ScoreComponent(self.component)
        except ValueError as exc:
            raise ValueError(
                f"{self.component!r} is not a ScoreComponent; the vocabulary is "
                f"{', '.join(item.value for item in ScoreComponent)}"
            ) from exc
        object.__setattr__(self, "component", component)

        if not 0.0 <= self.value <= 1.0:
            raise ValueError(
                f"{component.value} scores {self.value}; every component value is a fraction of "
                "its weight, so anything outside [0, 1] is a scoring bug, not strong evidence"
            )
        if self.weight <= 0:
            raise ValueError(
                f"{component.value} carries weight {self.weight}; weights come from the policy and "
                "sum to 100, so a zero or negative weight means a component was silently dropped"
            )

    @property
    def points(self) -> float:
        """What this component contributed to the total, before rounding."""
        return self.weight * self.value


@dataclass(frozen=True, slots=True)
class ComponentScores:
    """A score with its components -- SPEC §5's "show how 97 was reached", as one object.

    `total` is a field rather than a property because SPEC §10 stores it, and because storage must
    still hold a number that has no explanation yet (see :meth:`without_explanation`). What makes
    that safe is the check below: once an explanation exists, the total must agree with it.

    `gaps` says in words what the evidence set was missing. It is advice for the researcher and is
    deliberately **not** persisted -- a gap list describes the question asked, not the claim, and
    storing it would let stale advice outlive the evidence that prompted it.
    """

    policy_version: int
    components: tuple[ComponentScore, ...]
    total: int
    gaps: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.policy_version < 1:
            raise ValueError(
                f"policy_version {self.policy_version}: a score must name the rules that produced "
                "it, or its explanation cannot be reproduced later"
            )
        if self.components:
            self._check_explanation()

        # Last, and deliberately. The range lives in the band table (SPEC §5), so this reuses that
        # one declaration instead of restating 0-100; doing it on construction rather than at write
        # time means an impossible score cannot be held at all, including one rebuilt from JSON by a
        # panel that never goes near a database. It sits after the shape checks so a caller who
        # supplied six components hears "supplied twice" rather than the more confusing thing their
        # total implies.
        ConfidenceBand.from_score(self.total)

    def _check_explanation(self) -> None:
        """Refuse an explanation that cannot account for the number it explains.

        Two ways to fail, both silent if allowed through: a missing axis means the total is short by
        weight nobody knows the reason for, and a duplicated one collides on the primary key of
        `claim_score_component`, so whichever row survived would be an explanation nobody scored.
        """
        named = [item.component for item in self.components]
        missing = sorted(item.value for item in ScoreComponent if item not in named)
        duplicated = sorted({item.value for item in named if named.count(item) > 1})
        if missing or duplicated:
            problems = ", ".join(
                filter(
                    None,
                    [
                        f"missing {', '.join(missing)}" if missing else "",
                        f"{', '.join(duplicated)} supplied twice" if duplicated else "",
                    ],
                )
            )
            raise ValueError(
                f"an explanation needs each of the {len(ScoreComponent)} components exactly once "
                f"({problems}); a partial one adds up to less than the score beside it"
            )

        expected = round_half_up(sum(item.points for item in self.components))
        if self.total != expected:
            raise ValueError(
                f"the components add up to {expected}, not {self.total}; an explanation that "
                "disagrees with its own score is the v3 defect and cannot be stored"
            )

    @classmethod
    def without_explanation(cls, *, total: int, policy_version: int) -> ComponentScores:
        """A number that has no components behind it yet.

        A claim can be scored before anyone assembled its evidence: storage is exercised that way,
        and an import may carry a vendor's own rating with no breakdown attached. The constructor
        name is spelled out rather than defaulted because an unexplained score must be visible at
        every call site -- the screen showing it can only say "no explanation recorded", which is
        precisely the state SPEC §5 treats as not yet research. Retire this once nothing produces
        one.
        """
        return cls(policy_version=policy_version, components=(), total=total)

    @property
    def band(self) -> ConfidenceBand:
        """The band this score falls in -- derived here and nowhere else.

        No caller supplies a band. That is the difference from v3, where one conclusion could be
        proven and not-proven at the same time because two places recorded gradation independently.
        The total was already range-checked against the same table on construction.
        """
        return ConfidenceBand.from_score(self.total)

    def value_for(self, component: ScoreComponent) -> float:
        """One component's value, for a panel that names what it is showing.

        Raises:
            StopIteration: this score has no such component -- in practice, an explanation-less
                score was asked to explain itself. Callers that may hold one check `components`
                first.
        """
        return next(item.value for item in self.components if item.component is component)

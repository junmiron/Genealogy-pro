"""Contradiction detection and severity, derived from comparison not opinion (SPEC §4, §5).

Pure: no database, no clock, no model. Given two assertions it says whether they disagree, how much
that costs the conclusion underneath them, or that nothing can be said yet.

**Severity comes from what the comparison returned, never from how a discrepancy looks to whoever
recorded it.** SPEC §5 makes that choice consequential: an unresolved major scores `consistency` at
0.0 and blocks `PROVEN`, a minor scores 0.4 and does not. If a researcher — or a model — could pick
the word, "proven" would depend on how confident somebody felt about a difference of opinion, which
is the same defect v3 shipped with four definitions of `PROVEN`.

So severity is a function of :class:`~genealogy_pro.domain.enums.ComparisonResult`:

* ``CONFLICTING`` → ``MAJOR`` — both cannot be true, so the conclusion is at risk.
* ``CONSISTENT`` with the surfaces written differently → ``MINOR``. A coarser place or an alternate
  spelling: real, worth showing, not fatal.
* ``CONSISTENT`` with the same text → nothing. Recording agreement would bury conflicts in noise.
* ``INDETERMINATE`` → **nothing**, which is the case that needed thinking about.

``INDETERMINATE`` producing no conflict is the load-bearing line, and the reason this module
exists at all rather than being a two-line mapping. ``ABT 1884`` against ``12 MAR 1884`` cannot
be decided: :func:`~genealogy_pro.domain.dates.compare_dates` says so because "about" has no
extent to compare. If that counted as a conflict, every approximate date in a Galician register
would block proof on its own claim forever, and the rational response would be to delete
contradictions — which SPEC §12 forbids. If it counted as agreement, missing information would
quietly raise a score. It is recorded as a gap instead: something to look for, not something to
adjudicate.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import cast

from genealogy_pro.domain.dates import GenealogicalDate, compare_dates
from genealogy_pro.domain.entities import Contradiction
from genealogy_pro.domain.enums import (
    ComparisonResult,
    ConflictSeverity,
    ResolutionOutcome,
)
from genealogy_pro.domain.places import JurisdictionAssertion
from genealogy_pro.domain.text import canonical_token


class AssertionKind(StrEnum):
    """What sort of fact two assertions disagree about.

    Deliberately local to this module and never persisted: `contradiction.field_name` stores
    the field ("event_date", "mother"), which is data with a lifetime, while this is an
    internal discriminator that decides which comparison to run. Minting it into
    `domain/enums.py` would put a second, narrower vocabulary beside `field_name` for no reader
    to reconcile.
    """

    DATE = "date"
    PLACE = "place"
    PERSON = "person"


@dataclass(frozen=True, slots=True)
class PlaceFacts:
    """What is known about one place reference, enough to compare it with another.

    `unresolved` is explicit rather than inferred from a missing qid, because "we have not
    resolved this string yet" and "this place has no Wikidata entry" are different statements —
    the first is a task, the second is a fact about the gazetteer. SPEC §4 forbids unresolved
    places taking part in joins; comparing them as though they were resolved would be the same
    error on a different path.
    """

    label: str
    authority_id: str | None = None
    chain: tuple[JurisdictionAssertion, ...] = ()
    unresolved: bool = False

    def __post_init__(self) -> None:
        if not self.label or not self.label.strip():
            raise ValueError("a place reference must carry the label as written")


@dataclass(frozen=True, slots=True)
class Assertion:
    """One stated value of one field, attributed to whoever states it.

    `stated_as` is kept verbatim so the winning side can be quoted rather than paraphrased, and
    so a reader can tell "12 MAR 1884" from "13/03/1884" — same day, different clerical
    tradition.
    """

    holder_id: str
    kind: AssertionKind
    stated_as: str
    date: GenealogicalDate | None = None
    place: PlaceFacts | None = None
    person_id: str | None = None

    def __post_init__(self) -> None:
        if not self.holder_id or not self.holder_id.strip():
            raise ValueError("an assertion must be attributed to a record")
        if not self.stated_as or not self.stated_as.strip():
            raise ValueError(
                "stated_as must hold the text as written; an empty claim compares to nothing"
            )

        payload = {
            AssertionKind.DATE: self.date is not None,
            AssertionKind.PLACE: self.place is not None,
            AssertionKind.PERSON: self.person_id is not None,
        }[self.kind]
        if not payload:
            raise ValueError(
                f"a {self.kind.value} assertion needs its parsed {self.kind.value}; pass "
                "UnparsedDate(raw) when the text will not parse — that is what makes the "
                "comparison answer INDETERMINATE instead of guessing"
            )


@dataclass(frozen=True, slots=True)
class DetectedConflict:
    """A disagreement between two assertions, with its severity already decided by comparison.

    Carries both sides because SPEC §4 requires it and because the alternative — a conflict
    that knows only that something is wrong — cannot be resolved in anybody's favour later.
    """

    field_name: str
    severity: ConflictSeverity
    comparison: ComparisonResult
    left: Assertion
    right: Assertion
    explanation: str


def classify_severity(
    comparison: ComparisonResult, *, surface_difference: bool = False
) -> ConflictSeverity | None:
    """What a comparison result costs the conclusion it sits on, or nothing at all.

    ``None`` means "no contradiction to record", which is a different answer from ``MINOR`` and
    the reason this returns an option instead of defaulting to the gentler word. Defaulting
    would turn every undecidable pair into a logged conflict, and a queue full of noise gets
    cleared by ignoring it — including the real ones.

    Args:
        comparison: what the three-valued comparison said about the two values.
        surface_difference: whether agreeing values were *written* differently — same place at a
            coarser level, same name in another spelling. Only consulted for ``CONSISTENT``; a
            conflict is a conflict however it is spelled.

    Raises:
        ValueError: `comparison` is not in the vocabulary. Silently treating an unknown word as "no
            conflict" would let a new comparison result mean "harmless" to code written before it
            existed.
    """
    try:
        verdict = ComparisonResult(comparison)
    except ValueError as exc:
        raise ValueError(
            f"{comparison!r} is not a ComparisonResult; refusing to grade an unknown verdict, "
            "because guessing 'no conflict' would silently award consistency points"
        ) from exc

    if verdict is ComparisonResult.CONFLICTING:
        return ConflictSeverity.MAJOR
    if verdict is ComparisonResult.INDETERMINATE:
        # Unknown is not contradictory. See the module docstring — this single line is what stops
        # "we have no idea" from being scored as either evidence for or against a conclusion.
        return None
    return ConflictSeverity.MINOR if surface_difference else None


def _places(left: PlaceFacts, right: PlaceFacts) -> tuple[ComparisonResult, bool]:
    """Compare two place references, and say whether any agreement was merely clerical.

    Containment is decided level by level through the jurisdiction chains rather than by string
    prefix, because "Ourense" is inside both a province and a diocese of the same name, and a
    substring test cannot tell those apart from each other or from `Ourense, Florida`.
    """
    if left.unresolved or right.unresolved:
        # SPEC §4: an unresolved place must not participate in joins. Comparing one as though
        # it were resolved would resolve it by assertion, which is how a wrong village ends up
        # in a tree.
        return ComparisonResult.INDETERMINATE, False

    if left.authority_id is not None and right.authority_id is not None:
        if left.authority_id == right.authority_id:
            same_place = canonical_token(left.label) != canonical_token(right.label)
            return ComparisonResult.CONSISTENT, same_place
        if _contains(left, right.authority_id) or _contains(right, left.authority_id):
            # One names the village, the other the parish around it. Both are true, so this is
            # not a contradiction; recording it as minor keeps it visible without letting it
            # block proof.
            return ComparisonResult.CONSISTENT, True
        return ComparisonResult.CONFLICTING, False

    # At most one side carries authority. Two bare labels that differ may be two spellings of one
    # hamlet or two hamlets; saying which needs the catalog, so this says nothing instead.
    if canonical_token(left.label) == canonical_token(right.label):
        return ComparisonResult.CONSISTENT, False
    return ComparisonResult.INDETERMINATE, False


def _contains(inner: PlaceFacts, outer_authority_id: str) -> bool:
    """Does `inner`'s own chain name a place with this authority id, in any period?

    Deliberately ignores years here: a parish that moved province in 1936 was inside both, so a
    date-blind containment test is the right question for "could both statements be true".
    Whether they held *at the time* is `jurisdiction_conflict`'s question, and answering it
    wrongly would turn a boundary change into an error.

    Takes the id rather than the place: the only caller reaches here once both sides carry one,
    and asking for `PlaceFacts` back would mean a guard against `None` that nothing can ever hit
    -- an untestable branch pretending to be safety.
    """
    return any(link.parent_authority_id == outer_authority_id for link in inner.chain)


def _persons(left: Assertion, right: Assertion) -> ComparisonResult:
    """Two identity assertions. Different ids conflict; the same id is the same person."""
    # cast rather than a runtime check, as in `compare_assertions`: __post_init__ already refused
    # a PERSON assertion with no id, so re-testing it here adds branches no test can reach.
    left_id = cast("str", left.person_id)
    right_id = cast("str", right.person_id)
    # Until M3's identity resolution, one id means one person and two ids mean two people. A
    # merge candidate found later softens this — which is why the verdict comes from here
    # rather than being written into a CHECK somewhere nobody will remember to revisit.
    return ComparisonResult.CONSISTENT if left_id == right_id else ComparisonResult.CONFLICTING


def compare_assertions(
    field_name: str, left: Assertion, right: Assertion
) -> DetectedConflict | None:
    """Do these two assertions of the same field disagree?

    Returns ``None`` when they agree in substance or cannot be compared — never a conflict with a
    severity nobody justified.
    """
    if left.kind is not right.kind:
        raise ValueError(
            f"cannot compare a {left.kind.value} against a {right.kind.value} for {field_name!r}; "
            "two records describing different sorts of fact have not contradicted each other"
        )

    surface_difference = False
    if left.kind is AssertionKind.DATE:
        # cast rather than a runtime check: __post_init__ already refused an assertion whose
        # payload is missing, and re-testing it here would add two branches that no test can
        # ever reach -- the one kind of defensive code that lowers branch coverage while
        # looking like safety.
        comparison = compare_dates(
            cast("GenealogicalDate", left.date), cast("GenealogicalDate", right.date)
        )
    elif left.kind is AssertionKind.PLACE:
        comparison, surface_difference = _places(
            cast("PlaceFacts", left.place), cast("PlaceFacts", right.place)
        )
    else:
        comparison = _persons(left, right)

    severity = classify_severity(comparison, surface_difference=surface_difference)
    if severity is None:
        return None

    return DetectedConflict(
        field_name=field_name,
        severity=severity,
        comparison=comparison,
        left=left,
        right=right,
        explanation=_explain(field_name, left, right, severity),
    )


def _explain(field_name: str, left: Assertion, right: Assertion, severity: ConflictSeverity) -> str:
    """One sentence a researcher can act on, written from the two texts rather than a template id.

    Stored in `contradiction.explanation`, where it has to outlive this code: an explanation
    that says "see rule 7" is worth nothing once rule 7 has been renamed.
    """
    shared = (
        f"{field_name}: {left.holder_id} states {left.stated_as!r}, "
        f"while {right.holder_id} states {right.stated_as!r}; "
    )
    if severity is ConflictSeverity.MAJOR:
        return (
            shared
            + f"both cannot be true of one {field_name.replace('_', ' ')}, so this needs resolving "
            "before the conclusion can be called proven"
        )
    return shared + "both can stand, so this is a discrepancy rather than a conflict"


def resolved_in_favour_of(contradiction: Contradiction, claim_id: str) -> bool:
    """Was this contradiction closed in favour of `claim_id`? (SPEC §5's 0.7 state.)

    Only an explicit `resolved_in_favour` counts. An open conflict obviously does not, and
    neither does a `reconciled` one: reconciling means both statements stand, so no claim won
    anything, and crediting the conclusion anyway would award 0.7 for work that produced no
    adjudication.

    A side whose winner names no conclusion cannot favour anybody — see
    :class:`~genealogy_pro.domain.entities.ContradictionSide`, which refuses such a resolution at
    construction when the preferred side cites nothing at all.
    """
    resolution = contradiction.resolution
    if resolution is None or resolution.outcome is not ResolutionOutcome.RESOLVED_IN_FAVOUR:
        return False
    winner = next(side for side in contradiction.sides if side.side == resolution.preferred_side)
    return winner.claim_id is not None and winner.claim_id == claim_id

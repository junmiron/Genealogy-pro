"""The displayed tree, derived from claims (SPEC §4; Task 1.4).

Nothing here writes, queries or decides. The projection is a pure function over rows a
traversal already produced -- no database, no clock, no locale-dependent formatting -- for the
same reason scoring is: the tree on screen must be reproducible years later from stored claims
alone, and a display layer that quietly resolved a disagreement would put v3's defect where people
actually read their family.

SPEC §4 gives one rule whose two halves pull against each other. An edge exists when a claim
is strong enough to draw it -- which sounds like a licence to drop the weak ones -- and yet "where
two *different* parents are both `PROVEN` for the same child, mark `unresolved_conflict` and render
**both** with a warning badge: never silently pick one". Both halves hold here by *reporting* what
is not drawn (`TreeProjection.unshown`) instead of omitting it, and by keeping every alternative in
the output whatever the verdict.

**The ambiguity §4 leaves, and how it is read.** Taken literally, "two different parents both
proven" describes an ordinary child with a mother and a father -- so a literal implementation would
flag every well-documented family as conflicted, which trains a researcher to ignore the badge. The
rule is about *candidates competing for one position*, and a position comes from what was recorded,
in this order (ADR-012): first the position the claim itself stated -- `mother`/`father` role edges
come straight from a family record's HUSB/WIFE; second, for plain `parent` edges, the person's
recorded sex as mapped by whoever read the record. Hence four rules:

* two or more candidates **in the same known slot** -- a conflict, whether the slots were stated or
  inferred;
* one candidate named **both** mother and father by different records is placed nowhere and flagged
  on that edge alone -- never silently resolved to whichever position its recorded sex suggests;
* more than two distinct parents for one child -- a conflict whatever their sexes, because that
  is the most a person can have;
* candidates with neither stated position nor recorded sex are **not** placed. They stay visible and
  unflagged, with the ambiguity named in `ProjectedParentSet.caveat`. Guessing they are mother and
  father would be wrong for competing candidates; guessing they compete would flag every family
  a register omitted sex -- and neither guess is what §12's "never delete, never invent" asks for.

Ordering carries the same discipline: parents come back sorted by person id, **not** by score,
because a list ordered by strength picks a winner presentationally while claiming to show
alternatives.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from genealogy_pro.domain.enums import (
    ClaimStatus,
    ConfidenceBand,
    LineageRole,
    ParentSlot,
)
from genealogy_pro.domain.graph import LineageEdge


@dataclass(frozen=True, slots=True)
class ProjectedParent:
    """One parent link, with every conclusion that asserts it.

    `claim_ids` is plural and sorted because a relationship asserted by three documents is one
    edge with three witnesses; keeping only the strongest would leave an edge that cannot be audited
    -- SPEC §4's provenance chain runs through exactly these claims.
    """

    child_id: str
    parent_id: str
    slot: ParentSlot
    #: Best score of the live claims on this pair -- SPEC §4's "max over those claims".
    score: int | None
    band: ConfidenceBand | None
    claim_ids: tuple[str, ...]
    conflict_reasons: tuple[str, ...]

    @property
    def unresolved_conflict(self) -> bool:
        """Derived from the reasons, so a flag cannot exist without one behind it."""
        return bool(self.conflict_reasons)


@dataclass(frozen=True, slots=True)
class ProjectedParentSet:
    """Everything the evidence says about one person's parents.

    `caveat` is neither a conflict nor silence: it names what the records could not settle
    (candidate sexes unrecorded) so a reviewer sees an open question instead of a tidy answer that
    nobody gave.
    """

    child_id: str
    parents: tuple[ProjectedParent, ...]
    caveat: str

    @property
    def contested(self) -> bool:
        return any(parent.unresolved_conflict for parent in self.parents)


class UnshownReason(StrEnum):
    """Why a link the evidence mentions does not draw an edge. Groupable, and never persisted."""

    BELOW_FLOOR = "below_floor"
    UNSCORED = "unscored"


@dataclass(frozen=True, slots=True)
class UnshownLink:
    """A parent link that exists in the claims but does not draw a line (SPEC §4's floor)."""

    child_id: str
    parent_id: str
    score: int | None
    band: ConfidenceBand | None
    claim_ids: tuple[str, ...]
    reason_code: UnshownReason
    detail: str
    #: Rivalry is detected over every asserted candidate, not only the ones strong enough to draw,
    #: so a contest between two speculative mothers is reported as a contest (SPEC §4).
    conflict_reasons: tuple[str, ...] = ()

    @property
    def unresolved_conflict(self) -> bool:
        return bool(self.conflict_reasons)


@dataclass(frozen=True, slots=True)
class TreeProjection:
    """The derived tree: parent sets that draw edges, and the links reported as not drawing one.

    Equality covers both fields, which is what makes "the same claims in a different order give
    the same tree" an assertion a test can check rather than a hope.
    """

    parent_sets: tuple[ProjectedParentSet, ...]
    unshown: tuple[UnshownLink, ...]


def project_parent_sets(
    edges: Iterable[LineageEdge],
    *,
    slots: Mapping[str, ParentSlot] | None = None,
    min_band: ConfidenceBand = ConfidenceBand.HIGHLY_LIKELY,
) -> TreeProjection:
    """Group lineage edges into per-child parent sets, marking competition instead of settling it.

    Only non-`REJECTED` claims count: a conclusion somebody rejected cannot draw a lineage edge
    however high it scored, and its claims stay out of `claim_ids` rather than being counted as
    support. A child whose every link was rejected appears nowhere in the projection -- "nothing
    stands" is a different answer from "no parents", and only the claim list can tell them apart.

    Args:
        edges: output of a :class:`~genealogy_pro.domain.graph.GraphStore` walk, or `parents_of`.
            Self-parent links are already excluded by traversal (Task 0.8), and depth is ignored
            because layout belongs to the caller, who knows which root the walk started from.
        slots: fallback for edges that stated only parenthood -- candidate person id to
            :class:`~genealogy_pro.domain.enums.ParentSlot`, as recorded by whoever read the
            record. A claim that named its parent `mother` or `father` does not consult this at all;
            a missing entry means unknown, never a guess; pass nothing when sexes are not in hand
            and every plain-parent candidate stays unplaced.
        min_band: weakest band allowed to draw an edge. The default is SPEC §4's own words
            ("`PROVEN` or `HIGHLY_LIKELY`"), read off §5's band table through
            :attr:`~genealogy_pro.domain.enums.ConfidenceBand.lower_bound`. Lowering it for a person
            page that shows weak links is a display choice and moves no policy number.
    """
    pairs = _collect_pairs(edges)
    asserted: dict[str, list[_Candidate]] = {}
    for (child_id, parent_id), pair in pairs.items():
        asserted.setdefault(child_id, []).append(
            _Candidate(
                parent_id=parent_id,
                score=max(pair.scores) if pair.scores else None,
                band=_band_of(pair.scores),
                pair=pair,
            )
        )

    parent_sets: list[ProjectedParentSet] = []
    unshown: list[UnshownLink] = []
    for child_id in sorted(asserted):
        candidates = sorted(asserted[child_id], key=lambda item: item.parent_id)
        drawn, gaps = _project_one_child(child_id, candidates, slots or {}, min_band)
        if drawn:
            parent_sets.append(ProjectedParentSet(child_id, drawn, _caveat(drawn)))
        unshown.extend(gaps)

    return TreeProjection(
        parent_sets=tuple(parent_sets),
        unshown=tuple(sorted(unshown, key=lambda link: (link.child_id, link.parent_id))),
    )


@dataclass(frozen=True, slots=True)
class _PairEvidence:
    """What several claim rows said about one (child, parent) pair, before any judgement.

    `roles` is the set of positions the records stated for the parent end: two claims on one pair
    that disagree there (`mother` in one, `father` in the other) merge into both, and projection
    reports the disagreement instead of letting either row win by arriving first.
    """

    claim_ids: tuple[str, ...]
    scores: tuple[int, ...]
    roles: frozenset[LineageRole]


@dataclass(frozen=True, slots=True)
class _Candidate:
    """One asserted candidate parent, carried forward to conflict detection.

    Every asserted pair is a candidate, whether or not it clears the drawing floor: rivalry is a
    property of what the records assert, not of how strongly one side of it happens to score.
    """

    parent_id: str
    score: int | None
    band: ConfidenceBand | None
    pair: _PairEvidence


def _collect_pairs(edges: Iterable[LineageEdge]) -> dict[tuple[str, str], _PairEvidence]:
    """Merge rows by (child, parent), keeping every live claim id, score and stated role.

    Order-free by construction: ids go into a set, scores into a list that is only ever read through
    `max`, and roles into a set -- so no row can arrive "first" and win the merge.
    """
    claims: dict[tuple[str, str], set[str]] = {}
    scores: dict[tuple[str, str], list[int]] = {}
    roles: dict[tuple[str, str], set[LineageRole]] = {}
    for edge in edges:
        if edge.status is ClaimStatus.REJECTED:
            continue
        key = (edge.child_id, edge.parent_id)
        claims.setdefault(key, set()).add(edge.claim_id)
        roles.setdefault(key, set()).add(edge.role)
        if edge.score is not None:
            scores.setdefault(key, []).append(edge.score)

    return {
        key: _PairEvidence(
            claim_ids=tuple(sorted(claims[key])),
            scores=tuple(scores.get(key, ())),
            roles=frozenset(roles[key]),
        )
        for key in claims
    }


def _band_of(scores: tuple[int, ...]) -> ConfidenceBand | None:
    """The band of the strongest score, or ``None`` when nothing was ever scored.

    ``None`` is not "weak": it means unknown, and the caller treats it as unable to draw an edge
    rather than as the bottom band -- a claim nobody has scored has not failed the floor, it has
    never met it.
    """
    if not scores:
        return None
    return ConfidenceBand.from_score(max(scores))


def _unscored_link(
    child_id: str,
    candidate: _Candidate,
    min_band: ConfidenceBand,
    conflict_reasons: tuple[str, ...],
) -> UnshownLink:
    """Report a link whose claims carry no score at all."""
    return UnshownLink(
        child_id=child_id,
        parent_id=candidate.parent_id,
        score=None,
        band=None,
        claim_ids=candidate.pair.claim_ids,
        reason_code=UnshownReason.UNSCORED,
        detail=(
            "this link was never scored -- no claim behind it carries a score, so its strength is "
            f"unknown and cannot clear the {min_band.value} floor (SPEC §5)"
        ),
        conflict_reasons=conflict_reasons,
    )


def _below_floor_link(
    child_id: str,
    candidate: _Candidate,
    band: ConfidenceBand,
    min_band: ConfidenceBand,
    conflict_reasons: tuple[str, ...],
) -> UnshownLink:
    """Report a link too weak to draw a line, naming the number and the floor it missed."""
    return UnshownLink(
        child_id=child_id,
        parent_id=candidate.parent_id,
        score=candidate.score,
        band=band,
        claim_ids=candidate.pair.claim_ids,
        reason_code=UnshownReason.BELOW_FLOOR,
        detail=(
            f"the strongest claim on this link scores {candidate.score} ({band.value}), below the "
            f"{min_band.value} floor SPEC §4 draws the tree at -- a gap to fill, not a link to hide"
        ),
        conflict_reasons=conflict_reasons,
    )


def _slot_of(candidate: _Candidate, slots: Mapping[str, ParentSlot]) -> ParentSlot:
    """The position this candidate occupies -- stated first, recorded sex second (ADR-012).

    A claim that named the parent `mother` or `father` settles it without consulting `slots`,
    because what a record stated outranks what was inferred from the person's sex. Named in *both*
    positions by different records, the candidate is placed nowhere: choosing one would be exactly
    the silent pick §4 forbids, and `_reasons_for` names the disagreement on that edge alone.
    """
    roles = candidate.pair.roles
    mother_stated = LineageRole.MOTHER in roles
    father_stated = LineageRole.FATHER in roles
    if mother_stated and not father_stated:
        return ParentSlot.MOTHER
    if father_stated and not mother_stated:
        return ParentSlot.FATHER
    if mother_stated and father_stated:
        return ParentSlot.UNKNOWN
    return slots.get(candidate.parent_id, ParentSlot.UNKNOWN)


def _project_one_child(
    child_id: str,
    candidates: list[_Candidate],
    slots: Mapping[str, ParentSlot],
    min_band: ConfidenceBand,
) -> tuple[tuple[ProjectedParent, ...], list[UnshownLink]]:
    """One child's candidates: those that draw a line, and those reported as gaps.

    Rivalry is computed over *all* asserted candidates, before the floor is applied. Two
    speculative mothers make the mother position disputed whether or not either of them is strong
    enough to draw (SPEC §4: "never silently pick one"); deciding the contest only among the strong
    ones would make a weak alternative vanish without a reason.
    """
    rivals = _rival_slots(candidates, slots)
    too_many = len(candidates) > 2

    drawn: list[ProjectedParent] = []
    gaps: list[UnshownLink] = []
    for candidate in candidates:
        reasons = _reasons_for(candidate, candidates, slots, rivals, too_many)
        if candidate.band is None:
            gaps.append(_unscored_link(child_id, candidate, min_band, reasons))
        elif candidate.band is not None and candidate.band.lower_bound < min_band.lower_bound:
            gaps.append(_below_floor_link(child_id, candidate, candidate.band, min_band, reasons))
        else:
            drawn.append(
                ProjectedParent(
                    child_id=child_id,
                    parent_id=candidate.parent_id,
                    slot=_slot_of(candidate, slots),
                    score=candidate.score,
                    band=candidate.band,
                    claim_ids=candidate.pair.claim_ids,
                    conflict_reasons=reasons,
                )
            )
    return tuple(drawn), gaps


def _rival_slots(
    candidates: list[_Candidate], slots: Mapping[str, ParentSlot]
) -> dict[ParentSlot, tuple[str, ...]]:
    """Slots held by two or more candidates -- the case §4 calls a conflict.

    A slot is whatever `_slot_of` resolves to, stated position first and recorded sex second, so a
    record that named one candidate mother rivals another whose motherhood was only inferred from
    sex. `ParentSlot.UNKNOWN` is excluded on purpose: an unplaced candidate has no position to
    compete for, so grouping unknowns together would manufacture rivalry out of missing metadata.
    """
    by_slot: dict[ParentSlot, set[str]] = {}
    for candidate in candidates:
        slot = _slot_of(candidate, slots)
        if slot is ParentSlot.UNKNOWN:
            continue
        by_slot.setdefault(slot, set()).add(candidate.parent_id)
    return {slot: tuple(sorted(ids)) for slot, ids in by_slot.items() if len(ids) > 1}


def _reasons_for(
    candidate: _Candidate,
    candidates: list[_Candidate],
    slots: Mapping[str, ParentSlot],
    rivals: dict[ParentSlot, tuple[str, ...]],
    too_many: bool,
) -> tuple[str, ...]:
    """Why this link is contested -- in a fixed order, so two identical trees state it identically.

    The records' own disagreement about this candidate's position first, because it is a defect of
    the evidence naming them rather than of their standing against other candidates; slot rivalry
    second, since it names the position at stake; the arithmetic impossibility last, since three
    candidates usually *are* one disputed slot plus what the records left ambiguous.
    """
    reasons: list[str] = []
    roles = candidate.pair.roles
    if LineageRole.MOTHER in roles and LineageRole.FATHER in roles:
        reasons.append(
            "one record names this person the child's mother, another the father; the records "
            "disagree about which position they held, so neither is assumed"
        )
    slot = _slot_of(candidate, slots)
    competing = rivals.get(slot)
    if competing is not None:
        others = ", ".join(pid for pid in competing if pid != candidate.parent_id)
        reasons.append(
            f"{len(competing)} candidates occupy the {slot.value} position; this one and {others} "
            "disagree about who that parent was, and SPEC §4 keeps both visible until someone "
            "adjudicates"
        )
    if too_many:
        everyone = ", ".join(sorted(item.parent_id for item in candidates))
        reasons.append(
            f"a person has at most two biological parents and {len(candidates)} are asserted here "
            f"({everyone}); the excess is a disagreement to resolve, not a line to delete"
        )
    return tuple(reasons)


def _caveat(parents: tuple[ProjectedParent, ...]) -> str:
    """Name what the records could not settle, without calling it a conflict.

    Candidates already flagged with a conflict reason are excluded: their unplaced state has a name
    of its own (the records disagree about them), and listing them again as an open question would
    report one disagreement twice. What remains is exactly the plain-parent candidates whose sex was
    never recorded, which is what the wording below says.
    """
    unplaced = [
        parent.parent_id
        for parent in parents
        if parent.slot is ParentSlot.UNKNOWN and not parent.unresolved_conflict
    ]
    if len(parents) >= 2 and unplaced:
        return (
            f"{len(unplaced)} of {len(parents)} candidate(s) have no recorded sex "
            f"({', '.join(sorted(unplaced))}), so their position cannot be determined: each may be "
            "the other parent, or a rival for one already named. Left as an open question rather "
            "than guessed"
        )
    return ""

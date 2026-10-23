"""Places, jurisdiction chains and the unresolved-place boundary (SPEC.md §4 "Place authority").

A place written in a record is an *assertion about governance*, not a coordinate. "Ribeira, Galicia"
meant something different in 1750 than in 1927: provinces were redrawn, and Galician parishes moved
between municipalities well into the twentieth century. Containment is therefore evaluated **at a
year**, and a place that changed jurisdiction over time is never a contradiction — while
two records naming *different* parents for the *same* year are (see :func:`jurisdiction_conflict`).

Three rules shape this module:

**Silence is not evidence.** :func:`contains_ancestor` answers ``UNKNOWN``, never ``NO``, when the
chain simply does not speak about that level or that year. Only positive knowledge that some other
parent held then yields ``NO``. Treating an unlisted ancestor as "not an ancestor" would turn every
thin record into a conflict — the same rule Task 0.3 established for dates.

**Two questions, two standards of proof.** A jurisdiction statement with no dates — "lugar del
ayuntamiento de Cambados" in an 1850 baptism — is read as holding until something says otherwise,
because it is what such a statement means; :meth:`JurisdictionAssertion.covers` answers so and marks
the assumption with :attr:`~JurisdictionAssertion.has_open_extent` for the report to say "assumed".
Whether *two* statements cover the same period is stricter, because its answer
is an alarm: :func:`spans_overlap` only says YES when known bounds force it, and otherwise returns
UNKNOWN so the app reports "cannot yet tell" instead of crying conflict.

**Unresolved places cannot be joined.** :class:`PlaceCandidate` deliberately carries no id and no
chain, so FAN and migration joins (M5) receive :attr:`JoinPartition.joinable` and cannot accept a
candidate by accident or pass type checking — SPEC §4 keeps unresolved places out of those
joins, and the withheld list keeps the exclusion visible instead of silent.

Level names ("parish", "concello", "partido", "gmina") are opaque strings: the engine never
interprets them, it only compares chains level against level. That is what lets a Polish or Italian
pack (Task 1.8) declare its own hierarchy with no change here.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from genealogy_pro.domain.enums import ComparisonResult, TriState
from genealogy_pro.domain.text import canonical_token

__all__ = [
    "AmbiguousPlaces",
    "JoinPartition",
    "JoinablePlace",
    "JurisdictionAssertion",
    "PlaceCandidate",
    "PlaceKey",
    "Resolution",
    "ResolvedPlace",
    "UnresolvedPlaceError",
    "contains_ancestor",
    "is_valid_qid",
    "join_key",
    "jurisdiction_conflict",
    "normalize_qid",
    "parent_at",
    "partition_joinable",
    "spans_overlap",
]

#: Wikidata entity id: ``Q`` then digits, no leading zero — what the SPARQL endpoint and every
#: authority file accept. Lower-case and URI forms are accepted only through :func:`normalize_qid`.
_QID_RE = re.compile(r"Q[1-9][0-9]*\Z")


def is_valid_qid(value: str | None) -> bool:
    """True for a canonical Wikidata id (``Q42``); False for ``q42``, ``Q0``, ``P42``, ``None``."""
    return value is not None and _QID_RE.match(value) is not None


def normalize_qid(value: str | None) -> str | None:
    """Forgive the ways a qid reaches us, then return the canonical form or ``None``.

    Handles lower case, surrounding whitespace, ``wikidata:Q42`` curies and full URIs — all of which
    appear in exports and transcriptions. Anything that is not a qid after that returns ``None``
    rather than a plausible-looking string: an id is the one field where a guess would silently join
    two different places.
    """
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if "/" in text:  # https://www.wikidata.org/wiki/Q42 (and /entity/Q42 variants)
        text = text.rsplit("/", 1)[-1]
    if text.lower().startswith("wikidata:"):
        text = text.split(":", 1)[1]
    candidate = text.strip().upper()
    return candidate if is_valid_qid(candidate) else None


def _fold_label(label: str | None) -> str:
    """Folded place label: case- and accent-insensitive, with inner whitespace collapsed."""
    if label is None:
        return ""
    return " ".join(canonical_token(label).split())


@dataclass(frozen=True, slots=True)
class JurisdictionAssertion:
    """One claim that a place sat inside `parent_label` at `level`, over some span of years.

    A chain is a *list* of these because the answer changes with time: the same parish can sit under
    one municipality until 1834 and another later. Each entry states only what the source said, so
    `from_year`/`to_year` stay ``None`` when the record did not say — see :meth:`covers`.

    `level` is compared, never interpreted. Two chains agree about "province" without the engine
    knowing what a Spanish province is, which keeps Galicia out of the engine and in the pack.
    """

    parent_label: str
    level: str
    parent_authority_id: str | None = None
    from_year: int | None = None
    to_year: int | None = None

    def __post_init__(self) -> None:
        if not self.parent_label or not self.parent_label.strip():
            raise ValueError("parent_label must not be empty: a chain link has to name the parent")
        if not self.level or not self.level.strip():
            raise ValueError(
                "level must not be empty: containment is only decidable level by level"
            )
        if self.parent_authority_id is not None and not is_valid_qid(self.parent_authority_id):
            raise ValueError(
                f"parent_authority_id={self.parent_authority_id!r} is not a canonical qid; "
                "run normalize_qid() on the input first so failures are reported, not stored"
            )
        for name, year in (("from_year", self.from_year), ("to_year", self.to_year)):
            if year is not None and year < 1:
                raise ValueError(f"{name} must be a CE year >= 1, got {year}")
        if (
            self.from_year is not None
            and self.to_year is not None
            and self.from_year > self.to_year
        ):
            raise ValueError(
                f"from_year {self.from_year} is after to_year {self.to_year}: "
                "an assertion cannot end before it began"
            )

    @property
    def has_open_extent(self) -> bool:
        """True when a bound was left unstated, so the span's edge is an assumption, not a fact.

        Reports must show this: "in Cambados until 1935, and we assume it held from whenever" is a
        finding; showing only the confident half of it is how an omission becomes a family legend.
        """
        return self.from_year is None or self.to_year is None

    def covers(self, year: int | None) -> TriState:
        """Does this assertion speak for `year`? ``NO`` only where a known bound excludes it.

        A record naming a parent jurisdiction but not dating it speaks for the period its own record
        belongs to — an 1850 baptism naming Cambados is evidence for 1850. Refusing to answer until
        both bounds were written down would leave every parish in Galicia unresolved, so the
        open edge is read as continuing and flagged by :attr:`has_open_extent`. A known start still
        excludes earlier years and a known end later years: that much the record does say.

        ``year=None`` stays ``UNKNOWN`` — with no year there is nothing to speak for, and answering
        would silently pick one period out of several competing ones.
        """
        if year is None:
            return TriState.UNKNOWN
        if self.from_year is not None and year < self.from_year:
            return TriState.NO
        if self.to_year is not None and year > self.to_year:
            return TriState.NO
        return TriState.YES

    def parent_identity(self, authority_id: str | None, label: str | None) -> TriState:
        """Is the queried ancestor this assertion's parent? Three-valued, because ids and labels
        disagree more often than a boolean allows.

        A qid on both sides decides it: one place, two spellings. Having just a label proves nothing
        either way, so the answer is ``UNKNOWN`` rather than letting a missing id manufacture a
        conflict.
        """
        if authority_id is not None and self.parent_authority_id is not None:
            return TriState.YES if authority_id == self.parent_authority_id else TriState.NO
        if authority_id is not None or self.parent_authority_id is not None:
            return TriState.UNKNOWN
        left, right = _fold_label(label), _fold_label(self.parent_label)
        if not left or not right:
            return TriState.UNKNOWN
        return TriState.YES if left == right else TriState.NO


@dataclass(frozen=True, slots=True)
class PlaceKey:
    """How the caller names the ancestor it is asking about."""

    label: str | None = None
    authority_id: str | None = None
    level: str | None = None

    def __post_init__(self) -> None:
        if self.authority_id is not None and not is_valid_qid(self.authority_id):
            raise ValueError(f"authority_id={self.authority_id!r} is not a canonical qid")
        if not (self.label or "").strip() and self.authority_id is None:
            raise ValueError("a place key needs a label, a qid, or both")


def spans_overlap(
    left_from: int | None,
    left_to: int | None,
    right_from: int | None,
    right_to: int | None,
) -> TriState:
    """Do two year spans overlap? ``NO`` needs a known bound on the separating side of each span."""
    if left_to is not None and right_from is not None and left_to < right_from:
        return TriState.NO
    if right_to is not None and left_from is not None and right_to < left_from:
        return TriState.NO
    if (
        left_from is not None
        and left_to is not None
        and right_from is not None
        and right_to is not None
    ):
        return TriState.YES
    return TriState.UNKNOWN


def contains_ancestor(
    chain: Sequence[JurisdictionAssertion], key: PlaceKey, *, year: int | None
) -> TriState:
    """Was `key` an ancestor jurisdiction of the place in `year`?

    ``YES`` when an assertion names it and provably held that year. ``NO`` only when another parent
    at *the same level* provably held it — the parish-boundary case: Ribadumia was not in Cambados
    after the municipality moved it, because a dated assertion says who held it instead.

    Everything else is ``UNKNOWN``: no year given, an ancestor the chain omits, or a level
    the chain does not describe. A place has several ancestors at once (municipality, province,
    kingdom), so "not listed" cannot mean "not an ancestor". Without `key.level` no ``NO`` is ever
    reachable, which is correct — we would be guessing which level the question was about.
    """
    if not chain:
        return TriState.UNKNOWN

    yes = False
    contradicted = False
    for assertion in chain:
        identity = assertion.parent_identity(key.authority_id, key.label)
        same_level = key.level is None or (_fold_label(assertion.level) == _fold_label(key.level))
        if identity is TriState.YES and assertion.covers(year) is TriState.YES:
            yes = True
        elif (
            identity is TriState.NO
            and key.level is not None
            and same_level
            and assertion.covers(year) is TriState.YES
        ):
            contradicted = True

    if yes and contradicted:
        # The chain itself disagrees about this year; report ignorance and let the conflict surface.
        return TriState.UNKNOWN
    if yes:
        return TriState.YES
    if contradicted:
        return TriState.NO
    return TriState.UNKNOWN


def parent_at(
    chain: Sequence[JurisdictionAssertion], *, level: str, year: int | None
) -> tuple[JurisdictionAssertion, ...]:
    """Every assertion naming a parent at `level` that could have held in `year`.

    More than one means the sources disagree — both are returned so competing claims stay visible
    (SPEC §4 allows conflicting evidence) instead of one being silently preferred by list order.
    Assertions provably excluded by their span are dropped; unknown spans are kept, because an
    undated claim might be the right one.
    """
    if not level.strip():
        raise ValueError("level must not be empty")
    wanted = _fold_label(level)
    return tuple(
        assertion
        for assertion in chain
        if _fold_label(assertion.level) == wanted and assertion.covers(year) is not TriState.NO
    )


def _assertion_conflict(
    left: JurisdictionAssertion, right: JurisdictionAssertion
) -> ComparisonResult:
    """Compare two assertions about the same place at the same level."""
    identity = left.parent_identity(right.parent_authority_id, right.parent_label)
    overlap = spans_overlap(left.from_year, left.to_year, right.from_year, right.to_year)
    if identity is TriState.YES:
        return ComparisonResult.CONSISTENT
    if identity is TriState.UNKNOWN:
        return ComparisonResult.INDETERMINATE
    # Provably different parents: successive jurisdictions are normal, simultaneous ones are not.
    if overlap is TriState.NO:
        return ComparisonResult.CONSISTENT
    if overlap is TriState.YES:
        return ComparisonResult.CONFLICTING
    return ComparisonResult.INDETERMINATE


def jurisdiction_conflict(
    left: Sequence[JurisdictionAssertion], right: Sequence[JurisdictionAssertion]
) -> ComparisonResult:
    """Do two chains about the *same* place contradict each other?

    This is where boundary changes are separated from real disagreements. Different parents with
    provably disjoint spans are ``CONSISTENT`` — a parish moving municipalities in 1936 is history,
    not error. Different parents over overlapping years are ``CONFLICTING``, and both survive as
    evidence. Anything resting on an open span is ``INDETERMINATE``: we cannot yet tell whether
    the two assertions describe the same period.

    A level only one chain describes is ignored rather than counted against it, so a shorter chain
    reads as partial knowledge. With no level in common at all nothing can be decided, hence
    ``INDETERMINATE`` and not ``CONSISTENT`` — agreeing by having nothing to say would let an empty
    chain vouch for anything.
    """
    left_levels = {_fold_label(a.level) for a in left}
    right_levels = {_fold_label(a.level) for a in right}
    shared = left_levels & right_levels
    if not shared:
        return ComparisonResult.INDETERMINATE

    verdicts: list[ComparisonResult] = []
    for level in sorted(shared):
        left_side = [a for a in left if _fold_label(a.level) == level]
        right_side = [a for a in right if _fold_label(a.level) == level]
        verdicts.extend(
            _assertion_conflict(one, other) for one in left_side for other in right_side
        )

    if ComparisonResult.CONFLICTING in verdicts:
        return ComparisonResult.CONFLICTING
    if ComparisonResult.INDETERMINATE in verdicts:
        return ComparisonResult.INDETERMINATE
    return ComparisonResult.CONSISTENT


@dataclass(frozen=True, slots=True)
class PlaceCandidate:
    """A place string nobody has resolved yet — and deliberately nothing more.

    It holds no id, no qid and no chain on purpose (SPEC §4): the only honest thing an unresolved
    string can contribute is its own text plus why it stayed unresolved. `reason` is required to be
    surfaced in the UI so that "we could not place this" stays a visible state of research rather
    than a gap the user has to discover.
    """

    raw: str
    components: tuple[str, ...] = ()
    reason: str | None = None

    def __post_init__(self) -> None:
        if not self.raw or not self.raw.strip():
            raise ValueError("raw must not be empty: pass no place at all rather than a blank one")


@dataclass(frozen=True, slots=True)
class ResolvedPlace:
    """What a resolver vouches for: a label, optionally a qid, and the chain it came with.

    Storage mints an :class:`~genealogy_pro.domain.entities.Place` with its own local id from this;
    keeping them apart means a resolution result cannot be mistaken for a persisted record.
    """

    label: str
    level: str = ""
    authority_id: str | None = None
    chain: tuple[JurisdictionAssertion, ...] = ()

    def __post_init__(self) -> None:
        if not self.label or not self.label.strip():
            raise ValueError("label must not be empty: a resolution has to name the place")
        if self.authority_id is not None and not is_valid_qid(self.authority_id):
            raise ValueError(f"authority_id={self.authority_id!r} is not a canonical qid")


@dataclass(frozen=True, slots=True)
class AmbiguousPlaces:
    """Several catalog entries fit the string. Nothing is picked (SPEC §5: no silent choices).

    Returning every match is what lets the review queue ask "which Ribeira?" instead of quietly
    attaching a person to the wrong one — the failure that would corrupt a tree invisibly.
    """

    raw: str
    matches: tuple[ResolvedPlace, ...]

    def __post_init__(self) -> None:
        if len(self.matches) < 2:
            raise ValueError(
                "ambiguity needs at least two candidates; one match is a resolution and zero is a "
                "PlaceCandidate"
            )


#: What any resolver may hand back (Task 0.5 port, Wikidata-backed implementation in M3).
Resolution = ResolvedPlace | AmbiguousPlaces | PlaceCandidate


class UnresolvedPlaceError(TypeError):
    """Raised when an unresolved place reaches a join — SPEC §4's guard, enforced at runtime too."""


class JoinablePlace(Protocol):
    """What a FAN or migration join may key on: a stored record with an id.

    Structural so it covers `entities.Place` without importing it (entities imports this module).
    `PlaceCandidate` cannot satisfy it — it has neither `id` nor `authority_id`, which is the point.
    """

    @property
    def id(self) -> str: ...

    @property
    def authority_id(self) -> str | None: ...


def join_key(place: JoinablePlace) -> str:
    """Stable key for grouping people by place: the qid when known, otherwise the local id.

    Qids are preferred so two databases of one parish agree; a resolved record without one still
    joins against itself locally. A candidate reaching here is a bug in the caller — SPEC §4 forbids
    unresolved places in these joins — and mypy already rejects it, so this guard exists for values
    that arrive untyped from JSON or a future MCP tool.
    """
    if isinstance(place, PlaceCandidate):
        raise UnresolvedPlaceError(
            f"{place.raw!r} is an unresolved place candidate; filter it out with "
            "partition_joinable() before joining (SPEC §4)"
        )
    if not place.id or not place.id.strip():
        raise ValueError("a joinable place must carry a non-empty id")
    authority_id = place.authority_id
    if authority_id is not None and is_valid_qid(authority_id):
        return authority_id
    return f"local:{place.id}"


@dataclass(frozen=True, slots=True)
class JoinPartition:
    """Places split into joinable and withheld, so exclusion from a join is auditable."""

    joinable: tuple[JoinablePlace, ...] = ()
    withheld: tuple[PlaceCandidate, ...] = ()

    @property
    def withheld_raw(self) -> tuple[str, ...]:
        """The strings that could not take part — for the "N places unresolved" line in a report."""
        return tuple(candidate.raw for candidate in self.withheld)


def partition_joinable(refs: Iterable[JoinablePlace | PlaceCandidate]) -> JoinPartition:
    """Split mixed place references so joins only ever see resolved records.

    Nothing is dropped on the floor: whatever cannot be joined comes back in `withheld` and a report
    has to account for it. Silent filtering is how "no matches" gets mistaken for "no evidence".
    """
    joinable: list[JoinablePlace] = []
    withheld: list[PlaceCandidate] = []
    for ref in refs:
        if isinstance(ref, PlaceCandidate):
            withheld.append(ref)
        else:
            joinable.append(ref)
    return JoinPartition(joinable=tuple(joinable), withheld=tuple(withheld))

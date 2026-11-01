"""Sweeping live conclusions for disagreements they already contain (Task 1.15; SPEC §4, §5, §14).

Pure: no database, no clock, no model. The app layer reads the rows, hands them here as statements,
and files what comes back. Nothing in this module decides anything a researcher has not already put
in the database.

Six fields are swept, because they are the fields a conclusion carries and a person has exactly one
of: the date and place of a birth, the date and place of a death, and who holds the mother or father
position for one child (ADR-012).

Marriage, residence, occupation and name variants are deliberately not swept: one person can marry
twice, live in three villages and hold two trades, and filing those as contradictions would let the
sweep invent disagreements genealogy does not have. A researcher who does find one can still file it
with ``ContradictionRepository.record``, and the view shows whatever is on file.

Severity is never decided here. ``contradictions.compare_assertions`` grades each pair through the
same three-valued comparison the scorer uses, so the gate's cost and the warning on the screen come
from one arithmetic: an approximate year against an exact one is indeterminate and files nothing,
while two different women in one mother position file a major conflict.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.enums import ComparisonResult, ConflictSeverity, LineageRole
from genealogy_pro.evidence.contradictions import Assertion, AssertionKind, compare_assertions

#: What each swept field holds. A statement naming a field outside this table is refused rather
#: than compared: sweeping a field this module does not understand would grade it with the wrong
#: comparison and file a conflict nobody asked for.
SWEPT_FIELDS: Final[Mapping[str, AssertionKind]] = {
    "birth_date": AssertionKind.DATE,
    "death_date": AssertionKind.DATE,
    "birth_place": AssertionKind.PLACE,
    "death_place": AssertionKind.PLACE,
    "mother": AssertionKind.PERSON,
    "father": AssertionKind.PERSON,
}

#: The field a mother/father position disagreement is filed under. It is not one of the six
#: value-fields: it is the same person claimed to occupy two different lineage positions.
POSITION_FIELD: Final[str] = "parent_position"

__all__ = [
    "POSITION_FIELD",
    "SWEPT_FIELDS",
    "LocatedConflict",
    "Side",
    "Statement",
    "find_conflicts",
]


@dataclass(frozen=True, slots=True)
class Statement:
    """One live conclusion's statement of one swept field about one person.

    `person_id` is whose field this is, not who it names: two conclusions that name two different
    women as Aurora's mother disagree *about Aurora*, which is the subject the gate reads.
    """

    person_id: str
    field_name: str
    claim_id: str
    assertion: Assertion

    def __post_init__(self) -> None:
        if not self.person_id or not self.person_id.strip():
            raise ValueError("a swept statement must say whose field it states")
        if not self.claim_id or not self.claim_id.strip():
            raise ValueError("a swept statement must say which conclusion states it")
        if self.field_name not in SWEPT_FIELDS:
            raise ValueError(
                f"{self.field_name!r} is not a swept field; the sweep covers "
                f"{', '.join(sorted(SWEPT_FIELDS))}, because a person has one of each"
            )
        if self.assertion.kind is not SWEPT_FIELDS[self.field_name]:
            raise ValueError(
                f"a {self.field_name!r} statement carries a {self.assertion.kind.value} value; "
                "the comparison would be the wrong one for that field"
            )
        if self.assertion.holder_id != self.claim_id:
            raise ValueError(
                f"the {self.field_name} is swept under claim {self.claim_id}, but the assertion "
                f"carries holder {self.assertion.holder_id}: the side of a conflict is the "
                "conclusion that has to answer for it"
            )


@dataclass(frozen=True, slots=True)
class Side:
    """One of the two alternatives, as its conclusion stated it (SPEC §4: both sides persist)."""

    claim_id: str
    stated_as: str


@dataclass(frozen=True, slots=True)
class LocatedConflict:
    """A disagreement, the person it is about, and both sides as they were written.

    Filed against the person, not one claim: SPEC §4's example is a disagreement about a fact of a
    person, and SPEC §5's gate reads conflicts filed against the claim or the person it is about.
    """

    person_id: str
    field_name: str
    severity: ConflictSeverity
    comparison: ComparisonResult
    sides: tuple[Side, Side]
    explanation: str

    def __post_init__(self) -> None:
        if len(self.sides) != 2:
            raise ValueError(
                f"a conflict has two sides, got {len(self.sides)}; SPEC §4 keeps both alternatives"
            )
        if not self.explanation or not self.explanation.strip():
            raise ValueError(
                "a filed conflict has to say why the two sides cannot both stand; prose that says "
                "only 'conflict' teaches nobody anything once the code that wrote it is gone"
            )
        try:
            severity = ConflictSeverity(self.severity)
        except ValueError as exc:
            raise ValueError(
                f"{self.severity!r} is not a ConflictSeverity; severity comes from the comparison "
                "that found the conflict, never from a guess"
            ) from exc
        try:
            comparison = ComparisonResult(self.comparison)
        except ValueError as exc:
            raise ValueError(
                f"{self.comparison!r} is not a ComparisonResult; a conflict that cannot say "
                "how its sides differ cannot say what it costs"
            ) from exc
        object.__setattr__(self, "severity", severity)
        object.__setattr__(self, "comparison", comparison)


def find_conflicts(statements: Sequence[Statement]) -> tuple[LocatedConflict, ...]:
    """Every pair of live statements that cannot both be true.

    Deterministic: groups and their members are ordered by id, so the same statements in any input
    order produce the same list, and side 1 is always the lower claim id -- a position, not a
    judgement about which conclusion is better. That ordering is what makes the sweep re-runnable:
    running it twice meets the repository's duplicate guard instead of filing a second copy.
    """
    return tuple(
        sorted(
            (*_field_conflicts(statements), *_position_conflicts(statements)),
            key=lambda item: (
                item.person_id,
                item.field_name,
                item.sides[0].claim_id,
                item.sides[1].claim_id,
            ),
        )
    )


def _field_conflicts(statements: Sequence[Statement]) -> list[LocatedConflict]:
    """Compare every pair of statements of the same field of the same person.

    A field with three statements yields three pairs. That is not padding: with three records
    naming three different mothers, each pair is a distinct disagreement, and resolving one of
    them does not settle the others.
    """
    groups: dict[tuple[str, str], list[Statement]] = {}
    for statement in statements:
        groups.setdefault((statement.person_id, statement.field_name), []).append(statement)

    found: list[LocatedConflict] = []
    for key in sorted(groups):
        person_id, field_name = key
        members = sorted(groups[key], key=lambda item: item.claim_id)
        for index, left in enumerate(members):
            for right in members[index + 1 :]:
                conflict = compare_assertions(field_name, left.assertion, right.assertion)
                if conflict is None:
                    continue
                found.append(
                    LocatedConflict(
                        person_id=person_id,
                        field_name=field_name,
                        severity=conflict.severity,
                        comparison=conflict.comparison,
                        explanation=conflict.explanation,
                        sides=(
                            Side(left.claim_id, left.assertion.stated_as),
                            Side(right.claim_id, right.assertion.stated_as),
                        ),
                    )
                )
    return found


def _position_conflicts(statements: Sequence[Statement]) -> list[LocatedConflict]:
    """One person named the mother of a child by one conclusion and its father by another.

    A person is either the mother or the father of a child, so those two readings of the same
    family record cannot both stand. The value comparison above cannot see this: both statements
    name the same person, so they "agree" -- what disagrees is the position.
    """
    #: Keyed (child, parent). `Assertion.__post_init__` refuses a PERSON assertion with no id,
    #: so the second element is never None here; the type keeps the checker from re-litigating it.
    positions: dict[tuple[str, str | None], dict[LineageRole, Statement]] = {}
    for statement in statements:
        if statement.field_name not in ("mother", "father"):
            continue
        # `Statement.__post_init__` ties a mother/father field to a PERSON assertion, and
        # `Assertion.__post_init__` refuses a PERSON assertion with no id, so every statement
        # reaching here names a parent; a second `None` check would guard a shape the types
        # already rule out.
        positions.setdefault(
            (statement.person_id, statement.assertion.person_id),
            {},
        ).setdefault(LineageRole(statement.field_name), statement)

    found: list[LocatedConflict] = []
    for key in sorted(positions):
        slots = positions[key]
        if LineageRole.MOTHER not in slots or LineageRole.FATHER not in slots:
            continue
        mother, father = slots[LineageRole.MOTHER], slots[LineageRole.FATHER]
        left, right = sorted((mother, father), key=lambda item: item.claim_id)
        child_id = key[0]  # key is (child, parent); the parent is already in the sides
        found.append(
            LocatedConflict(
                person_id=child_id,
                field_name=POSITION_FIELD,
                severity=ConflictSeverity.MAJOR,
                comparison=ComparisonResult.CONFLICTING,
                explanation=(
                    f"{mother.claim_id} states {mother.assertion.stated_as} as the mother of "
                    f"{child_id} while {father.claim_id} states {father.assertion.stated_as} as "
                    f"the father of {child_id}; a person is either the mother or the father of a "
                    "child, so one of the two readings of the family record is wrong and neither "
                    "position can be proven until it is resolved"
                ),
                sides=(
                    Side(left.claim_id, f"{left.assertion.stated_as} stated as {left.field_name}"),
                    Side(
                        right.claim_id,
                        f"{right.assertion.stated_as} stated as {right.field_name}",
                    ),
                ),
            )
        )
    return found

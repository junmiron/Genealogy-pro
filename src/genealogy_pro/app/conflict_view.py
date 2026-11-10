"""Assembling a person's disagreements from the rows that hold them (Task 1.15; SPEC §4, §5, §14).

The thin layer `tree_view.py` and `chain_view.py` established: `storage.repositories` reads,
`evidence.conflict_scan` compares, and this module only joins them. One `load_conflicts` sits
behind the CLI, the API and the browser panel, so no surface can describe a disagreement in its
own words (ADR-021).

The sweep is explicit, not automatic. `gpro conflicts scan` is a command a researcher runs, because
filing a conflict at every claim write would let a half-entered record block a conclusion the same
second it was typed. Running it twice files nothing new: the pair is checked against what is
already on file, and the repository's duplicate guard is the backstop.

Nothing here scores or blocks. Filing is the whole job; SPEC §5's gate reads what was filed.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.entities import Contradiction, ContradictionSide
from genealogy_pro.domain.enums import ClaimType, LineageRole
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.domain.places import JurisdictionAssertion
from genealogy_pro.evidence.conflict_scan import LocatedConflict, Statement, find_conflicts
from genealogy_pro.evidence.contradictions import Assertion, AssertionKind, PlaceFacts
from genealogy_pro.evidence.rescoring import rescore_claims
from genealogy_pro.normalization.dates import parse_date
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    ContradictionRepository,
    DuplicateContradictionError,
)

#: Which claim type states which swept field. A claim type that carries no value for a field states
#: nothing about it, so it is not swept rather than swept as an empty assertion.
DATE_FIELDS: Final[dict[ClaimType, str]] = {
    ClaimType.BIRTH: "birth_date",
    ClaimType.DEATH: "death_date",
}
PLACE_FIELDS: Final[dict[ClaimType, str]] = {
    ClaimType.BIRTH: "birth_place",
    ClaimType.DEATH: "death_place",
}

#: A side citing a conclusion and a side citing an extract read differently on a screen.
SIDE_OWNER: Final[dict[bool, str]] = {True: "conclusion", False: "extract"}


@dataclass(frozen=True, slots=True)
class SideView:
    """One alternative, plus the documents standing behind it (SPEC §14 acceptance 5)."""

    side: int
    assertion: str
    claim_id: str | None
    evidence_id: str | None
    owner: str
    sources: tuple[str, ...]


#: How a settled disagreement reads in English. The stored vocabulary is a code word; a
#: researcher should never have to decode `resolved_in_favour` to learn who won.
OUTCOME_WORDS: Final[dict[str, str]] = {
    "resolved_in_favour": "decided in favour of one side",
    "reconciled": "reconciled: both sides turned out true",
}


@dataclass(frozen=True, slots=True)
class ConflictView:
    """A disagreement as a screen shows it: subject, both sides, and whether it still blocks."""

    id: str
    subject_label: str
    field_name: str
    severity: str
    explanation: str
    sides: tuple[SideView, ...]
    resolved: bool
    outcome: str | None
    #: The outcome in English, spelled at assembly so no surface re-decodes `resolved_in_favour`
    #: in its own words. None while the disagreement is still open.
    outcome_label: str | None
    preferred_side: int | None


@dataclass(frozen=True, slots=True)
class SweepReport:
    """What a scan read, filed, refused to file twice, and could not compare."""

    claims_swept: int
    statements: int
    conflicts_found: int
    filed: int
    already_on_file: int
    notes: tuple[str, ...]


def _display_name(row: sqlite3.Row) -> str:
    """The name a researcher reads, not the indexed search key."""
    given = row["given_name"] or ""
    surname = row["surname"] or ""
    if given and surname:
        return f"{given} {surname}"
    return given or surname or str(row["normalized_name"])


def _person_labels(conn: sqlite3.Connection, person_ids: Sequence[str]) -> dict[str, str]:
    """Display name of every person a sweep names, in one read."""
    ids = sorted({pid for pid in person_ids if pid})
    if not ids:
        return {}
    names = ", ".join(f":p{index}" for index in range(len(ids)))
    return {
        str(row["id"]): _display_name(row)
        for row in conn.execute(
            f"SELECT id, normalized_name, given_name, surname FROM person WHERE id IN ({names})",
            {f"p{index}": pid for index, pid in enumerate(ids)},
        )
    }


def _place_facts(conn: sqlite3.Connection, place_ids: Sequence[str]) -> dict[str, PlaceFacts]:
    """Label, authority and dated parent chain of every place the sweep is about to compare.

    Two reads, not two per place: a 500-claim sweep touching 300 places would otherwise issue 600
    statements for one question -- "is this the same place, at this date?".
    """
    ids = sorted({pid for pid in place_ids if pid})
    if not ids:
        return {}
    names = ", ".join(f":q{index}" for index in range(len(ids)))
    params = {f"q{index}": pid for index, pid in enumerate(ids)}

    places = {
        str(row["id"]): (str(row["label"]), row["authority_id"])
        for row in conn.execute(
            f"SELECT id, label, authority_id FROM place WHERE id IN ({names})"
            " AND tombstoned_at IS NULL",
            params,
        )
    }
    chain: dict[str, list[JurisdictionAssertion]] = {}
    for row in conn.execute(
        "SELECT place_id, parent_label, level, parent_authority_id, from_year, to_year"
        f" FROM jurisdiction_assertion WHERE place_id IN ({names})"
        " ORDER BY place_id, level, parent_label, from_year, to_year",
        params,
    ):
        chain.setdefault(str(row["place_id"]), []).append(
            JurisdictionAssertion(
                parent_label=str(row["parent_label"]),
                level=str(row["level"]),
                parent_authority_id=row["parent_authority_id"],
                from_year=row["from_year"],
                to_year=row["to_year"],
            )
        )
    return {
        place_id: PlaceFacts(
            label=label,
            authority_id=authority,
            chain=tuple(chain.get(place_id, ())),
            # A `place` row is by definition a resolved reference: unresolved text stays a
            # `place_candidate` (SPEC §4), so nothing swept here can be unresolved.
            unresolved=False,
        )
        for place_id, (label, authority) in places.items()
    }


def _statements(
    conn: sqlite3.Connection, person_id: str | None
) -> tuple[tuple[Statement, ...], tuple[str, ...]]:
    """Every live conclusion's statement of a swept field, plus what the sweep could not read.

    A conclusion naming a place nobody resolved is not skipped silently: the note says which claim
    is waiting on a gazetteer, because "we cannot compare this yet" is research guidance, not noise.
    """
    claims = ClaimRepository(conn).live_claims(person_id)
    roles = ClaimRepository(conn).roles_for([claim.id for claim in claims])
    places = _place_facts(conn, [claim.place_id for claim in claims if claim.place_id])
    labels = _person_labels(
        conn,
        [
            *(claim.subject_person_id for claim in claims),
            *(role.person_id for group in roles.values() for role in group),
        ],
    )

    statements: list[Statement] = []
    notes: list[str] = []
    for claim in claims:
        if claim.event_date and claim.claim_type in DATE_FIELDS:
            statements.append(
                Statement(
                    person_id=claim.subject_person_id,
                    field_name=DATE_FIELDS[claim.claim_type],
                    claim_id=claim.id,
                    assertion=Assertion(
                        holder_id=claim.id,
                        kind=AssertionKind.DATE,
                        stated_as=claim.event_date,
                        date=parse_date(claim.event_date),
                    ),
                )
            )

        if claim.place_id and claim.claim_type in PLACE_FIELDS:
            facts = places.get(claim.place_id)
            if facts is None:
                notes.append(
                    f"{claim.id} states {PLACE_FIELDS[claim.claim_type]} as {claim.place_id}, "
                    "which is retired or not yet resolved, so it cannot be compared"
                )
                continue
            statements.append(
                Statement(
                    person_id=claim.subject_person_id,
                    field_name=PLACE_FIELDS[claim.claim_type],
                    claim_id=claim.id,
                    assertion=Assertion(
                        holder_id=claim.id,
                        kind=AssertionKind.PLACE,
                        stated_as=facts.label,
                        place=facts,
                    ),
                )
            )

        for role in roles.get(claim.id, ()):
            if role.role not in (LineageRole.MOTHER, LineageRole.FATHER):
                continue
            statements.append(
                Statement(
                    person_id=claim.subject_person_id,
                    field_name=str(role.role),
                    claim_id=claim.id,
                    assertion=Assertion(
                        holder_id=claim.id,
                        kind=AssertionKind.PERSON,
                        stated_as=labels.get(role.person_id, role.person_id),
                        person_id=role.person_id,
                    ),
                )
            )
    return tuple(statements), tuple(notes)


def _side_sources(
    conn: sqlite3.Connection, claim_id: str | None, evidence_id: str | None
) -> tuple[str, ...]:
    """The documents behind one side of a disagreement, by title, alphabetically.

    A side with no citation returns nothing rather than "unknown source": the view prints the
    absence, and an invented label on a side nobody quoted is how a conflict starts looking settled.
    """
    if claim_id is not None:
        rows = conn.execute(
            "SELECT DISTINCT s.title FROM claim_support cs"
            " JOIN evidence e ON e.id = cs.evidence_id"
            " JOIN source s ON s.id = e.source_id"
            " WHERE cs.claim_id = ? AND cs.removed_at IS NULL AND e.tombstoned_at IS NULL"
            " ORDER BY s.title",
            (claim_id,),
        )
    elif evidence_id is not None:
        rows = conn.execute(
            "SELECT s.title FROM evidence e JOIN source s ON s.id = e.source_id"
            " WHERE e.id = ? AND e.tombstoned_at IS NULL",
            (evidence_id,),
        )
    else:
        return ()
    return tuple(str(row["title"]) for row in rows)


def _subject_label(conn: sqlite3.Connection, conflict: Contradiction) -> str:
    """Who or what the disagreement is about, in words a researcher recognises.

    A conflict filed against a conclusion or an extract has no person to name: the id is the
    honest label there, because attaching a name would say something the filing never said.
    """
    if conflict.subject_kind != "person":
        return conflict.subject_id
    return _person_labels(conn, [conflict.subject_id]).get(conflict.subject_id, conflict.subject_id)


def _view(conn: sqlite3.Connection, conflict: Contradiction) -> ConflictView:
    """One stored disagreement, with names instead of ids and the sources on each side."""
    resolution = conflict.resolution
    return ConflictView(
        id=conflict.id,
        subject_label=_subject_label(conn, conflict),
        field_name=conflict.field_name,
        severity=conflict.severity.value,
        explanation=conflict.explanation,
        sides=tuple(
            SideView(
                side=side.side,
                assertion=side.assertion,
                claim_id=side.claim_id,
                evidence_id=side.evidence_id,
                owner=SIDE_OWNER[side.claim_id is not None],
                sources=_side_sources(conn, side.claim_id, side.evidence_id),
            )
            for side in conflict.sides
        ),
        resolved=resolution is not None,
        outcome=None if resolution is None else resolution.outcome.value,
        outcome_label=(
            None
            if resolution is None
            else OUTCOME_WORDS.get(resolution.outcome.value, resolution.outcome.value)
        ),
        preferred_side=None if resolution is None else resolution.preferred_side,
    )


def load_conflicts(
    conn: sqlite3.Connection,
    person_id: str | None = None,
    *,
    include_resolved: bool = False,
) -> tuple[ConflictView, ...]:
    """The disagreements on file, or one person's if asked.

    Settled conflicts are hidden by default: a screen whose job is "what still blocks this person"
    that also lists closed cases reads as though the block were still there. SPEC §12 keeps them in
    the database, and `include_resolved` shows them.
    """
    repository = ContradictionRepository(conn)
    if person_id is None:
        conflicts = repository.live_all(open_only=not include_resolved)
    elif include_resolved:
        conflicts = repository.for_subject(person_id)
    else:
        conflicts = repository.open_for(person_id)
    return tuple(_view(conn, conflict) for conflict in conflicts)


def _already_filed(existing: Sequence[Contradiction], conflict: LocatedConflict) -> str | None:
    """The id of a conflict already holding these same two conclusions on this field.

    Matched on claim ids, not sentences: a side's wording can be reworded later while the
    disagreement is plainly the same one, and filing a second copy would charge SPEC §5's cost
    twice. Settled conflicts count, so a scan does not reopen a disagreement somebody adjudicated.
    """
    wanted = frozenset(side.claim_id for side in conflict.sides)
    for candidate in existing:
        if candidate.field_name != conflict.field_name:
            continue
        if frozenset(side.claim_id for side in candidate.sides) == wanted:
            return candidate.id
    return None


def scan_conflicts(conn: sqlite3.Connection, person_id: str | None = None) -> SweepReport:
    """Compare every live conclusion and file what cannot both be true (SPEC §4, §14 acceptance 5).

    Two guards, because they catch different repeats. `_already_filed` matches the *conclusion
    pair*, so a scan does not reopen a disagreement somebody already adjudicated. `record`'s own
    guard matches the *two texts*, so three claims stating two different mothers -- three pairs,
    two distinct texts -- file one conflict rather than three. The report counts what was written
    and what was already there, because a scan that says "2 conflicts" when it filed nothing tells
    the researcher something untrue about their corpus.

    The whole sweep is one transaction: a sweep that dies halfway would leave a corpus holding
    half of the disagreements it claimed to find, and the report it printed would be a lie about
    the rows on disk (SPEC §12: nothing is half-written).
    """
    claims = ClaimRepository(conn).live_claims(person_id)
    statements, notes = _statements(conn, person_id)
    conflicts = find_conflicts(statements)
    repository = ContradictionRepository(conn)
    filed = 0
    already = 0
    #: `_Writer._apply` joins a transaction it did not start, so a sweep called from inside one
    # (a caller batching several writes) does not nest, and does not commit somebody else's work.
    owns_transaction = not conn.in_transaction
    if owns_transaction:
        conn.execute("BEGIN IMMEDIATE")
    try:
        for conflict in conflicts:
            if _already_filed(repository.for_subject(conflict.person_id), conflict) is not None:
                already += 1
                continue
            try:
                repository.record(
                    Contradiction(
                        id=new_id(IdPrefix.CONTRADICTION),
                        subject_kind="person",
                        subject_id=conflict.person_id,
                        field_name=conflict.field_name,
                        explanation=conflict.explanation,
                        sides=tuple(
                            ContradictionSide(
                                side=index,
                                assertion=side.stated_as,
                                claim_id=side.claim_id,
                            )
                            for index, side in enumerate(conflict.sides, start=1)
                        ),
                        severity=conflict.severity,
                    ),
                    reason=f"found by `gpro conflicts scan` ({conflict.comparison.value})",
                )
                #: Filing a disagreement changes the consistency component of every conclusion in
                # it, so the sweep scores the claims it touched before it commits. A conflict on
                # file that the stored score never saw is the same class of bug as an unscored
                # claim: the evidence is recorded, and the number disagrees with it.
                rescore_claims(
                    conn,
                    (side.claim_id for side in conflict.sides),
                    reason="re-scored after a conflict was filed",
                )
                filed += 1
            except DuplicateContradictionError:
                already += 1
    except BaseException:
        if owns_transaction:
            conn.execute("ROLLBACK")
        raise
    if owns_transaction:
        conn.execute("COMMIT")
    return SweepReport(
        claims_swept=len(claims),
        statements=len(statements),
        conflicts_found=len(conflicts),
        filed=filed,
        already_on_file=already,
        notes=notes,
    )

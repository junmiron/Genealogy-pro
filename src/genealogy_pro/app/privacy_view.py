"""Reading who is living out of the database (Task 2.1, SPEC §4, AD-13).

The query lives here and not in the CLI so the terminal report, the GEDCOM export and the API route
all read the same rows in the same order. Two surfaces redacting from two different queries is
two redactions, and two redactions drift.

Two deliberate asymmetries:

* **The read is by person id, never by name.** Names are not identifiers in this model
  (`PersonRepository` is explicit about it), and a report keyed on a name would merge two people who
  happen to share one.
* **Retired people are excluded unless asked for.** A tombstoned person supports nothing (SPEC §6
  rule 4) and is not in any export, so deriving a living status for them answers a question nobody
  is asking. `include_retired=True` exists for the audit view, not for the export path.
"""

from __future__ import annotations

import sqlite3
from typing import Final

from genealogy_pro.domain.enums import ClaimStatus, TriState
from genealogy_pro.privacy.living import (
    LivingJudgement,
    PersonSnapshot,
    derive_living,
    judgement_from_record,
    statements_from_rows,
)

#: Every live person, in id order: the order is part of the report's contract, so the same database
#: prints the same list twice.
_LIVE_PERSONS_SQL: Final[str] = """
SELECT id, normalized_name, given_name, surname, birth_year, death_year, living
  FROM person
 WHERE tombstoned_at IS NULL
 ORDER BY id
"""

_ALL_PERSONS_SQL: Final[str] = """
SELECT id, normalized_name, given_name, surname, birth_year, death_year, living
  FROM person
 ORDER BY id
"""

#: Conclusions about one person, live ones only: a rejected conclusion asserts nothing (SPEC §4), so
#: it cannot be a death record or a sign of recent life.
_STATEMENTS_SQL: Final[str] = """
SELECT id, claim_type, event_date
  FROM claim
 WHERE subject_person_id = :person
   AND tombstoned_at IS NULL
   AND status <> :rejected
 ORDER BY id
"""


def load_living(
    conn: sqlite3.Connection,
    *,
    reference_year: int,
    include_retired: bool = False,
) -> tuple[LivingJudgement, ...]:
    """One judgement per person, in id order, with the reason beside it.

    `reference_year` is an argument, not a clock: the same database answered at two different times
    must produce the same report, and only the caller knows which year it is asking about.
    """
    rows = tuple(conn.execute(_ALL_PERSONS_SQL if include_retired else _LIVE_PERSONS_SQL))
    judgements: list[LivingJudgement] = []
    for row in rows:
        statements = statements_from_rows(
            conn.execute(
                _STATEMENTS_SQL,
                {"person": row["id"], "rejected": ClaimStatus.REJECTED.value},
            )
        )
        snapshot = PersonSnapshot(
            person_id=row["id"],
            label=row["normalized_name"],
            living=TriState(row["living"]),
            birth_year=row["birth_year"],
            death_year=row["death_year"],
        )
        judgements.append(derive_living(snapshot, statements, reference_year=reference_year))
    return tuple(judgements)


def export_judgements(conn: sqlite3.Connection) -> tuple[LivingJudgement, ...]:
    """The verdicts an export may trust: what the record says, and nothing inferred.

    An export derived from today's date would be a different file next month, which is the opposite
    of SPEC §12's deterministic export. Redaction therefore reads the stored flag only; the
    inference is made by `gpro privacy derive`, which writes the decision into the row and into the
    provenance log where it can be audited.
    """
    return tuple(
        judgement_from_record(row["id"], row["normalized_name"], TriState(row["living"]))
        for row in conn.execute(_LIVE_PERSONS_SQL)
    )


def judgement_for(conn: sqlite3.Connection, person_id: str) -> LivingJudgement | None:
    """One person's verdict, or None when there is no such live person.

    Deliberately the stored flag and nothing else, the same rule `export_judgements` applies: a
    verdict that moved because the calendar moved is not a verdict a file can be held to
    (SPEC 12, ADR-032). The inference belongs to `gpro privacy derive`, which writes it down where
    it can be audited.
    """
    row = conn.execute(
        "SELECT id, normalized_name, living FROM person"
        " WHERE id = :person AND tombstoned_at IS NULL",
        {"person": person_id},
    ).fetchone()
    if row is None:
        return None
    return judgement_from_record(row["id"], row["normalized_name"], TriState(row["living"]))


def tally(judgements: tuple[LivingJudgement, ...]) -> dict[str, int]:
    """How many people each verdict covers, for the report line."""
    return {
        "living": sum(1 for judgement in judgements if judgement.effective is TriState.YES),
        "not_living": sum(1 for judgement in judgements if judgement.effective is TriState.NO),
        "undecidable": sum(
            1 for judgement in judgements if judgement.effective is TriState.UNKNOWN
        ),
        "decided_by_a_person": sum(1 for judgement in judgements if judgement.overridden),
        "decided_by_the_rule": sum(1 for judgement in judgements if not judgement.overridden),
    }

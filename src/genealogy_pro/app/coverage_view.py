"""Who is sourced, who is not, over the database (SPEC §14 acceptance 1a; mapping doc §9).

The thin layer again: one query reads the live rows, `evidence.coverage` ranks them, and the CLI,
the API and the dashboard all call :func:`load_coverage`. A gap report computed at import time and
then frozen in `meta` would go stale the moment a researcher adds a source, and SPEC §6 rule 4 says
nothing live may read a record that has been retired -- so the headline is recomputed from the rows
that are still alive, every time it is asked for.

"Live" means the same thing here as in the proof gate: a conclusion that is not tombstoned and not
rejected, supported by an extract that is not retired, from a source that is not retired. A person
whose only claim was rejected is unsourced, and the report says so out loud.
"""

from __future__ import annotations

import sqlite3

from genealogy_pro.domain.enums import ClaimStatus, ClaimType, SourceTier
from genealogy_pro.evidence.coverage import (
    CoverageReport,
    PersonFacts,
    coverage_report,
    render_report,
)

#: Conclusion kinds that can state a place. A name variant or a parent-child link states no
#: locality, so counting its `value` as a place would invent a place where none was recorded.
_PLACE_CLAIM_TYPES: tuple[str, ...] = (
    ClaimType.BIRTH.value,
    ClaimType.DEATH.value,
    ClaimType.RESIDENCE.value,
    ClaimType.MARRIAGE.value,
)

#: Bound from the enum, never typed as literals, so a policy change in `domain/enums.py` moves the
#: report with it rather than leaving a stale number in a SQL string.
_AUTHORITY_TIERS: tuple[int, ...] = tuple(
    int(tier) for tier in SourceTier if not tier.user_generated
)

_TIER_PLACEHOLDERS: str = ", ".join(f":tier{i}" for i in range(len(_AUTHORITY_TIERS)))
_PLACE_PLACEHOLDERS: str = ", ".join(f":place{i}" for i in range(len(_PLACE_CLAIM_TYPES)))

#: One scan over live conclusions gives every person their four facts. Grouping instead of a
#: correlated subquery per person keeps the whole corpus read in a single pass: the dashboard asks
#: for this on every load, and SPEC §13's 200 ms ceiling applies to reads like this one.
#:
#: `has_authority_source` is the coverage question: at least one of this person's live conclusions
#: is backed by a source that is not a user-generated tree or an oral tradition (SPEC §5's rule).
#: `has_any_source` is the weaker one -- a citation exists, but it may be to a tree -- and it is
#: reported separately so a researcher sees the pointers they can chase without being told those
#: pointers are proof. A person with no conclusions at all shows up with every gap: an empty record
#: is the most researchable kind of record."
_COVERAGE_SQL: str = f"""
SELECT
    p.id AS person_id,
    COALESCE(
        NULLIF(TRIM(p.given_name), ''),
        NULLIF(TRIM(p.surname), ''),
        NULLIF(TRIM(p.normalized_name), ''),
        p.id
    ) AS label,
    COALESCE(MAX(CASE WHEN s.id IS NOT NULL THEN 1 ELSE 0 END), 0) AS has_any_source,
    COALESCE(MAX(CASE WHEN s.tier IN ({_TIER_PLACEHOLDERS})
                      THEN 1 ELSE 0 END), 0) AS has_authority_source,
    COALESCE(MAX(CASE WHEN c.claim_type = :birth
                       AND NULLIF(TRIM(c.event_date), '') IS NOT NULL
                      THEN 1 ELSE 0 END), 0) AS has_birth_date,
    COALESCE(MAX(CASE WHEN c.claim_type = :death THEN 1 ELSE 0 END), 0) AS has_death_record,
    COALESCE(MAX(CASE WHEN c.place_id IS NOT NULL
                       OR (c.claim_type IN ({_PLACE_PLACEHOLDERS})
                           AND NULLIF(TRIM(c.value), '') IS NOT NULL)
                      THEN 1 ELSE 0 END), 0) AS has_place,
    (
        SELECT COALESCE(NULLIF(TRIM(e.value), ''), pl.label)
        FROM claim e
        LEFT JOIN place pl ON pl.id = e.place_id AND pl.tombstoned_at IS NULL
        WHERE e.subject_person_id = p.id
          AND e.tombstoned_at IS NULL
          AND e.status IN (:hypothesis, :proven)
          AND (e.place_id IS NOT NULL OR NULLIF(TRIM(e.value), '') IS NOT NULL)
        ORDER BY e.created_at, e.id
        LIMIT 1
    ) AS place
FROM person p
LEFT JOIN claim c ON c.subject_person_id = p.id
                 AND c.tombstoned_at IS NULL
                 AND c.status IN (:hypothesis, :proven)
LEFT JOIN claim_support cs ON cs.claim_id = c.id AND cs.removed_at IS NULL
LEFT JOIN evidence ev ON ev.id = cs.evidence_id AND ev.tombstoned_at IS NULL
LEFT JOIN source s ON s.id = ev.source_id AND s.tombstoned_at IS NULL
WHERE p.tombstoned_at IS NULL
GROUP BY p.id, label, place
ORDER BY p.id
"""


def _bind() -> dict[str, object]:
    params: dict[str, object] = {
        "hypothesis": ClaimStatus.HYPOTHESIS.value,
        "proven": ClaimStatus.PROVEN.value,
        "birth": ClaimType.BIRTH.value,
        "death": ClaimType.DEATH.value,
    }
    for index, tier in enumerate(_AUTHORITY_TIERS):
        params[f"tier{index}"] = tier
    for index, claim_type in enumerate(_PLACE_CLAIM_TYPES):
        params[f"place{index}"] = claim_type
    return params


def person_facts(conn: sqlite3.Connection) -> tuple[PersonFacts, ...]:
    """One `PersonFacts` per live person, in person-id order."""
    facts: list[PersonFacts] = []
    for row in conn.execute(_COVERAGE_SQL, _bind()):
        facts.append(
            PersonFacts(
                person_id=str(row["person_id"]),
                label=str(row["label"]),
                has_any_source=bool(row["has_any_source"]),
                has_authority_source=bool(row["has_authority_source"]),
                has_birth_date=bool(row["has_birth_date"]),
                has_death_record=bool(row["has_death_record"]),
                has_place=bool(row["has_place"]),
                place=row["place"],
            )
        )
    return tuple(facts)


def load_coverage(conn: sqlite3.Connection) -> CoverageReport:
    """The coverage report the dashboard, the CLI and the API all print (SPEC §14 acceptance 1a)."""
    return coverage_report(person_facts(conn))


def render_coverage(conn: sqlite3.Connection, *, limit: int | None = None) -> str:
    """Headline first, then the ranked gaps -- the same report, just bounded for a terminal."""
    return render_report(load_coverage(conn), limit=limit)

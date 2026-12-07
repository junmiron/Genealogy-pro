"""Turning stored evidence into a stored score (SPEC §5, §13; openspec/config.yaml `evidence-engine`).

Two halves of scoring already exist and neither one runs by itself: :func:`score_claim` is pure
arithmetic over records someone hands it, and ``ClaimRepository.set_score`` writes a number and its
explanation. Nothing in the shipped write paths joined them, so every conclusion an import or a
handwritten note created sat on disk with `score IS NULL`: the tree had no band to draw, the chain
showed no arithmetic, and `PROVEN` was unreachable in a real database no matter how well documented
the person was.

This module is the seam. It reads one claim's live evidence exactly as the database holds it —
tier, custodian, record type, the quality asserted on the citation, the document's creation date
against the event it reports — runs the closed form, and persists the result in the same
transaction as the write that changed the evidence. It is deliberately the only place a score is
produced from rows, so a write path cannot quietly invent its own number.

Layering note: this package may read storage (openspec/config.yaml), but the arithmetic stays in
:mod:`genealogy_pro.evidence.scoring` and the writing stays in
:mod:`genealogy_pro.storage.repositories`; here they only meet.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import datetime
from typing import Final

from genealogy_pro.domain.dates import anchor_of
from genealogy_pro.domain.enums import ActorKind, SourceTier
from genealogy_pro.domain.scoring import ComponentScores
from genealogy_pro.evidence.policy import DEFAULT_POLICY, ConfidencePolicy
from genealogy_pro.evidence.scoring import Conflicts, SupportingRecord, score_claim
from genealogy_pro.normalization.dates import MonthVocabulary, parse_date
from genealogy_pro.storage.pack_binding import month_vocabulary
from genealogy_pro.storage.repositories import ClaimRepository

#: One conclusion's live supports, with everything scoring needs beside them. A retired source or a
#: retired extract is excluded: SPEC §6 rule 4 says nothing live may depend on a retired record, so
#: a tombstoned document must not move a number.
_SUPPORTING_SQL: Final[str] = """
SELECT e.id             AS evidence_id,
       s.tier           AS tier,
       s.provider_id    AS provider_id,
       s.source_type    AS record_type,
       cs.quality       AS asserted_quality,
       s.created_or_published AS created_or_published,
       c.event_date     AS event_date
  FROM claim_support cs
  JOIN evidence e ON e.id = cs.evidence_id AND e.tombstoned_at IS NULL
  JOIN source   s ON s.id = e.source_id    AND s.tombstoned_at IS NULL
  JOIN claim    c ON c.id = cs.claim_id
 WHERE cs.claim_id = :claim_id
   AND cs.removed_at IS NULL
 ORDER BY cs.created_at, cs.id
"""


def _years_since_event(
    event_raw: str | None, created_raw: str | None, vocabulary: MonthVocabulary
) -> int | None:
    """Whole years between a document's own creation and the event it reports.

    Both sides stay raw genealogical strings until here (ADR-007): parsing belongs to
    :mod:`genealogy_pro.normalization.dates`, which refuses to turn an unreadable date into a
    confident one. Either side unanchored returns ``None``, which :func:`score_claim` scores as
    "unknown" rather than as zero distance -- the difference between a record we cannot date and a
    record written the day of the event.
    """
    if not event_raw or not created_raw:
        return None
    event = anchor_of(parse_date(event_raw, vocabulary=vocabulary))
    created = anchor_of(parse_date(created_raw, vocabulary=vocabulary))
    if event is None or created is None:
        return None
    #: Distance, not direction: a register entry made the day before a baptism is as contemporary as
    # one made the day after, and :meth:`ConfidencePolicy.proximity_value` refuses a negative.
    return abs(event.year - created.year)


def supporting_records(
    conn: sqlite3.Connection,
    claim_id: str,
    *,
    vocabulary: MonthVocabulary | None = None,
) -> tuple[SupportingRecord, ...]:
    """The evidence a claim actually stands on right now, as scoring reads it.

    `vocabulary` is the month vocabulary this database reads with — the shipped default plus
    whatever pack it is working under (SPEC §7). A Galician parish register that writes
    "xaneiro" is not an unreadable date; refusing to score it would punish the researcher for
    having records in the language they were written in.
    """
    months = month_vocabulary(conn) if vocabulary is None else vocabulary
    rows = conn.execute(_SUPPORTING_SQL, {"claim_id": claim_id}).fetchall()
    return tuple(
        SupportingRecord(
            evidence_id=str(row["evidence_id"]),
            tier=SourceTier(int(row["tier"])),
            provider_id=str(row["provider_id"]),
            record_type=row["record_type"],
            asserted_quality=row["asserted_quality"],
            years_since_event=_years_since_event(
                row["event_date"], row["created_or_published"], months
            ),
        )
        for row in rows
    )


def conflicts_for(conn: sqlite3.Connection, claim_id: str) -> Conflicts:
    """The disagreement picture of one claim, read from the contradiction table."""
    counts = ClaimRepository(conn).conflict_counts(claim_id)
    return Conflicts(
        unresolved_major=counts.unresolved_major,
        unresolved_minor=counts.unresolved_minor,
        resolved_in_favour=counts.resolved_in_favour,
    )


def _already_scored(conn: sqlite3.Connection, claim_id: str, score: ComponentScores) -> bool:
    """True when the stored score and its whole explanation already match `score`.

    A re-import that changes nothing must write nothing (SPEC §6 rule 6, mapping doc section 4), and
    rescoring is the only thing the import does to a claim it has seen before. Recomputing an
    identical number is not a mutation, so it earns no audit row — otherwise the invariant "every
    provenance event corresponds to a change" is drowned by arithmetic that changed nothing.
    """
    stored = conn.execute(
        "SELECT score, band, policy_version FROM claim WHERE id = ?", (claim_id,)
    ).fetchone()
    if (
        stored["score"] != score.total
        or stored["band"] != score.band.value
        or stored["policy_version"] != score.policy_version
    ):
        return False
    components = conn.execute(
        "SELECT component, value, weight FROM claim_score_component WHERE claim_id = ?",
        (claim_id,),
    ).fetchall()
    #: Compared as a mapping, not a sequence: `claim_score_component` has no natural row order, and
    # the five components are a set, not a list whose order means anything.
    return {row["component"]: (row["value"], row["weight"]) for row in components} == {
        item.component.value: (item.value, item.weight) for item in score.components
    }


def rescore_claim(
    conn: sqlite3.Connection,
    claim_id: str,
    *,
    policy: ConfidencePolicy = DEFAULT_POLICY,
    reason: str = "scored",
    at: datetime | None = None,
) -> ComponentScores | None:
    """Compute one claim's score from its live evidence and store it with its explanation.

    Returns ``None`` when the claim is gone or retired: a tombstoned conclusion has no band to draw
    and re-scoring it would rewrite a record the researcher deliberately set aside. A live claim
    always has at least one support (SPEC §4), so the arithmetic never sees an empty set.

    Returns the score when it was written. When the stored score is already the same number with
    the same explanation, nothing is written and the score is still returned: the caller asked for a
    scored claim, and it has one.

    The write is the repository's own: score, band and the five component rows land in one
    transaction, and the band is derived from the total there rather than passed in (ADR-008).
    """
    claim = ClaimRepository(conn, actor=ActorKind.SYSTEM).get(claim_id)
    if claim is None:
        return None

    #: No empty-set guard here on purpose. SPEC §4 makes a live claim without a live support
    #: impossible, and :func:`score_claim` refuses an empty evidence set loudly rather than scoring
    #: "nothing" as a number; a silent ``return None`` would hide exactly the state the schema is
    #: built to prevent.
    score = score_claim(
        supporting_records(conn, claim_id), conflicts_for(conn, claim_id), policy=policy
    )
    if _already_scored(conn, claim_id, score):
        return score
    ClaimRepository(conn, actor=ActorKind.SYSTEM).set_score(claim_id, score, reason=reason, at=at)
    return score


def rescore_claims(
    conn: sqlite3.Connection,
    claim_ids: Iterable[str],
    *,
    policy: ConfidencePolicy = DEFAULT_POLICY,
    reason: str = "scored",
    at: datetime | None = None,
) -> int:
    """Score each of a set of conclusions, returning how many were written.

    Ids are deduplicated in the order given: an import that touches one conclusion through three
    records scores it once, not three times with three audit entries.
    """
    scored = 0
    for claim_id in dict.fromkeys(claim_ids):
        if rescore_claim(conn, claim_id, policy=policy, reason=reason, at=at):
            scored += 1
    return scored


def rescore_live_claims(
    conn: sqlite3.Connection,
    *,
    policy: ConfidencePolicy = DEFAULT_POLICY,
    reason: str = "re-scored",
    at: datetime | None = None,
) -> int:
    """Re-score every live conclusion, the way SPEC §6 rule 5 requires after a policy change.

    A pack that re-weights a component changes every number in the database; leaving the old scores
    in place would mean the stored explanation no longer matches the policy that supposedly produced
    it. `policy_version` and each component's applied weight are written with the score, so the
    explanation stays readable after the change rather than merely the total.
    """
    live = ClaimRepository(conn, actor=ActorKind.SYSTEM).live_claims()
    return rescore_claims(
        conn,
        (claim.id for claim in live),
        policy=policy,
        reason=reason,
        at=at,
    )

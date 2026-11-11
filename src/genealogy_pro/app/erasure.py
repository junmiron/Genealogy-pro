"""Retiring everything the database says about one person (Task 2.1, AD-13).

"Erasure" needs a definition in a database that never deletes (SPEC §12). Here it means: no live
view of the tool — the tree, the person page, the coverage report, the GEDCOM export, the review
queue — can read this person or any conclusion about them any more. The rows stay, each carrying the
moment it was retired and the reason, so the request can be audited. That is the difference
between a right of erasure and a cover-up: the data subject can still ask what the controller
holds (Article 15), and the answer is the dossier `gpro privacy export` prints. Restoring a
retirement means clearing the stamp, which the schema allows and this tool deliberately does not
automate: undoing an erasure is a decision a human makes on purpose.

Two rules the code has to keep in order:

* **Dependents first.** SPEC §6 rule 4 forbids a live record depending on a retired one. Retiring
  the person while their conclusions are still live would leave exactly that, so claims, media
  links, name variants and filed contradictions are retired before the person row.
* **One transaction.** A half-erased person is worse than an unerased one: the conclusions would
  still show in the tree while the person did not. Every write is in a single transaction, so the
  operation either happens or does not.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from genealogy_pro.domain.entities import utcnow
from genealogy_pro.domain.enums import ActorKind, ProvenanceAction
from genealogy_pro.domain.ids import IdPrefix
from genealogy_pro.storage import provenance_log
from genealogy_pro.storage.codec import to_db_datetime
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    MediaLinkRepository,
    PersonRepository,
    RecordNotFoundError,
)

#: Live conclusions about this person, whether they are the subject or name the person in a role
#: (a parentage claim is about the child, but the retired parent must not stay cited by it).
_LIVE_CLAIMS_SQL: Final[str] = """
SELECT c.id
  FROM claim c
 WHERE c.tombstoned_at IS NULL
   AND (
       c.subject_person_id = :person
       OR EXISTS (SELECT 1 FROM claim_role r WHERE r.claim_id = c.id AND r.person_id = :person)
   )
 ORDER BY c.id
"""

_LIVE_MEDIA_LINKS_SQL: Final[str] = """
SELECT ml.id
  FROM media_link ml
 WHERE ml.tombstoned_at IS NULL
   AND (
       ml.person_id = :person
       OR ml.claim_id IN (
           SELECT id FROM claim
            WHERE tombstoned_at IS NULL AND subject_person_id = :person
       )
   )
 ORDER BY ml.id
"""

#: Rows with no repository that can retire them: the name variant and the filed contradiction.
# Written here rather than in a repository because retiring a person is a cross-table operation,
# and the audit entry is the part that must not be forgotten.
_LIVE_VARIANTS_SQL: Final[str] = """
SELECT id, variant_name FROM name_variant
 WHERE person_id = :person AND tombstoned_at IS NULL
 ORDER BY id
"""

_LIVE_CONTRADICTIONS_SQL: Final[str] = """
SELECT id FROM contradiction
 WHERE tombstoned_at IS NULL
   AND (subject_id = :person
        OR subject_id IN (SELECT id FROM claim WHERE subject_person_id = :person))
 ORDER BY id
"""

_LIVE_PROPOSALS_SQL: Final[str] = """
SELECT id FROM proposed_evidence
 WHERE tombstoned_at IS NULL AND status = 'pending' AND subject_person_id = :person
 ORDER BY id
"""


@dataclass(frozen=True, slots=True)
class _Audit:
    """The reason, the hand and the clock of one retirement, carried together.

    Bundled because every table an erasure touches needs the same three values, and passing them
    separately through five calls is how one of them gets dropped.
    """

    reason: str
    actor: ActorKind
    at: datetime | None


@dataclass(frozen=True, slots=True)
class ErasureReport:
    """What was retired, table by table, so the request has a number beside it."""

    person_id: str
    claims: int
    media_links: int
    name_variants: int
    contradictions: int
    proposals: int
    #: The person row itself is part of the scope, in a dry run as in the write.
    person_in_scope: bool

    @property
    def total(self) -> int:
        """Rows taken out of every live view, the person included."""
        return (
            self.claims
            + self.media_links
            + self.name_variants
            + self.contradictions
            + self.proposals
            + int(self.person_in_scope)
        )


def _retire(
    conn: sqlite3.Connection,
    table: str,
    entity_id: str,
    audit: _Audit,
    *,
    before: object | None = None,
) -> None:
    """Retire one row and write its audit entry in the same transaction.

    The repositories above do this for their own tables. This is the same contract for the tables
    that have no repository of their own: a retirement that is not in the provenance log is a
    deletion with a different name.
    """
    provenance_log.append(
        conn,
        provenance_log.Mutation(
            entity_id=entity_id,
            action=ProvenanceAction.TOMBSTONED,
            actor_kind=audit.actor,
            before=before,
            reason=audit.reason,
        ),
        at=audit.at,
    )
    conn.execute(
        f"UPDATE {table} SET tombstoned_at = ? WHERE id = ? AND tombstoned_at IS NULL",
        (
            to_db_datetime(audit.at) if audit.at is not None else to_db_datetime(utcnow()),
            entity_id,
        ),
    )


def count_for_erasure(conn: sqlite3.Connection, person_id: str) -> ErasureReport:
    """What an erasure would touch, without touching it.

    The dry run is a separate query path on purpose: a researcher who wants to see the scope of a
    request before approving it should not have to trust the same code that performs it.
    """
    return ErasureReport(
        person_id=person_id,
        claims=len(conn.execute(_LIVE_CLAIMS_SQL, {"person": person_id}).fetchall()),
        media_links=len(conn.execute(_LIVE_MEDIA_LINKS_SQL, {"person": person_id}).fetchall()),
        name_variants=len(conn.execute(_LIVE_VARIANTS_SQL, {"person": person_id}).fetchall()),
        contradictions=len(
            conn.execute(_LIVE_CONTRADICTIONS_SQL, {"person": person_id}).fetchall()
        ),
        proposals=len(conn.execute(_LIVE_PROPOSALS_SQL, {"person": person_id}).fetchall()),
        person_in_scope=True,
    )


def erase_person(
    conn: sqlite3.Connection,
    person_id: str,
    *,
    reason: str,
    actor: ActorKind = ActorKind.USER,
    at: datetime | None = None,
) -> ErasureReport:
    """Retire a person and everything live that says something about them.

    Raises:
        ValueError: the id is not shaped like a person id.
        RecordNotFoundError: there is no live person with that id.
        sqlite3.Error: the write failed, and nothing was written.
    """
    if not person_id.startswith(f"{IdPrefix.PERSON.value}-"):
        raise ValueError(f"'{person_id}' is not a person id (expected PER-...)")

    if PersonRepository(conn, actor).get(person_id) is None:
        raise RecordNotFoundError(f"no live person {person_id} to retire")

    audit = _Audit(reason=reason, actor=actor, at=at)
    owns_transaction = not conn.in_transaction
    if owns_transaction:
        conn.execute("BEGIN IMMEDIATE")
    try:
        claims = ClaimRepository(conn, actor)
        claim_ids = [row["id"] for row in conn.execute(_LIVE_CLAIMS_SQL, {"person": person_id})]
        for claim_id in claim_ids:
            claims.tombstone(claim_id, reason=reason, at=at)

        links = [row["id"] for row in conn.execute(_LIVE_MEDIA_LINKS_SQL, {"person": person_id})]
        for link_id in links:
            MediaLinkRepository(conn, actor).tombstone(link_id, reason=reason, at=at)

        variants = conn.execute(_LIVE_VARIANTS_SQL, {"person": person_id}).fetchall()
        for variant in variants:
            _retire(
                conn,
                "name_variant",
                variant["id"],
                audit,
                before=dict(variant),
            )

        contradictions = conn.execute(_LIVE_CONTRADICTIONS_SQL, {"person": person_id}).fetchall()
        for contradiction in contradictions:
            _retire(
                conn,
                "contradiction",
                contradiction["id"],
                audit,
                before=dict(contradiction),
            )

        proposals = conn.execute(_LIVE_PROPOSALS_SQL, {"person": person_id}).fetchall()
        for proposal in proposals:
            _retire(
                conn,
                "proposed_evidence",
                proposal["id"],
                audit,
                before=dict(proposal),
            )

        PersonRepository(conn, actor).tombstone(person_id, reason=reason, at=at)
    except BaseException:
        if owns_transaction and conn.in_transaction:
            conn.rollback()
        raise
    if owns_transaction:
        conn.commit()

    return ErasureReport(
        person_id=person_id,
        claims=len(claim_ids),
        media_links=len(links),
        name_variants=len(variants),
        contradictions=len(contradictions),
        proposals=len(proposals),
        person_in_scope=True,
    )

"""Append-only, hash-chained provenance log (SPEC.md §4).

Every mutation in this application writes an entry here. The chain gives each entry the hash of
its predecessor as `prev_link`, so removing, reordering or grafting an entry breaks every link
after it — the only way "nothing is ever deleted" becomes a verifiable claim rather than a promise.

Three design points that are easy to get wrong:

**The entry hash covers its content columns but not `seq`.** A row's sequence number is assigned by
SQLite on insert, so it cannot be known beforehand; ordering is enforced instead by `seq` itself
(immutable — the schema refuses UPDATE) plus the linkage. Including both would mean writing a row
and then editing it, which an append-only table must never do.

**Appending joins an open transaction.** A repository writes a row *and* its audit entry as one
unit; committed separately, a crash between them would leave a mutation with no history — the exact
gap this log exists to close. So `append()` opens a transaction only when it owns one.

**A mutation names its actor explicitly.** `actor_kind` has no default: an AI suggestion logged as
a user action would make machine output look human-approved, which SPEC §12 forbids outright.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from genealogy_pro.domain.entities import ProvenanceEvent, utcnow
from genealogy_pro.domain.enums import ActorKind, ProvenanceAction
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.codec import canonical_json, to_db_datetime

#: `prev_link` of the first entry. Anything else at seq 1 means earlier history went missing.
GENESIS: Final[str] = "genesis"

#: Columns covered by an entry's hash. `seq` is excluded for the reason in the module docstring.
_HASHED_COLUMNS: Final[tuple[str, ...]] = (
    "id",
    "at",
    "actor_kind",
    "action",
    "entity_id",
    "reason",
    "before_hash",
    "after_hash",
    "before_json",
    "after_json",
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Mutation:
    """What a repository did, in the form the log records it.

    Keyword-only on purpose: `entity_id`, `action` and `actor_kind` are three similar-looking
    values whose order would silently change what the audit trail claims happened.
    """

    entity_id: str
    action: ProvenanceAction
    actor_kind: ActorKind
    before: object | None = None
    after: object | None = None
    reason: str = ""

    def __post_init__(self) -> None:
        if not self.entity_id or not self.entity_id.strip():
            raise ValueError("entity_id must not be empty: an audit entry about nothing is useless")


@dataclass(frozen=True, slots=True)
class ChainProblem:
    """One break in the log, located by sequence number for the report to cite."""

    seq: int
    reason: str


@dataclass(frozen=True, slots=True)
class ChainReport:
    """Result of walking the whole log. Every problem is listed, not just the first."""

    entries: int = 0
    problems: tuple[ChainProblem, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.problems


def entry_hash(row: Mapping[str, object]) -> str:
    """Hash of one entry over its content columns — the value its successor must carry."""
    covered = {column: row[column] for column in _HASHED_COLUMNS}
    return hashlib.sha256(canonical_json(covered).encode("utf-8")).hexdigest()


def hash_payload(payload: str | None) -> str | None:
    """Hash of an entity payload, or ``None`` when there was no state to record."""
    if payload is None:
        return None
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def payload_of(entity: object | None) -> str | None:
    """Canonical JSON for a domain entity; ``None`` stays ``None``.

    `None` means "there was nothing before" (a creation), not the same as an empty payload.
    Conflating them would make every creation look like it overwrote something blank.
    """
    if entity is None:
        return None
    return canonical_json(entity)


def tip_hash(conn: sqlite3.Connection) -> str | None:
    """Hash of the newest entry, or ``None`` for an empty log."""
    row = conn.execute("SELECT * FROM provenance_log ORDER BY seq DESC LIMIT 1").fetchone()
    return None if row is None else entry_hash(row)


def append(
    conn: sqlite3.Connection,
    mutation: Mutation,
    *,
    at: datetime | None = None,
) -> ProvenanceEvent:
    """Write one audit entry and return it as a domain event.

    Args:
        conn: an open connection; a transaction already open is joined rather than nested.
        mutation: what was done, to which record, by whom, with the states before and after.
        at: when it happened. Injectable so tests and imports carry their own clock.

    Returns:
        The :class:`~genealogy_pro.domain.entities.ProvenanceEvent` that was written.
    """
    moment = utcnow() if at is None else at
    event_id = new_id(IdPrefix.PROVENANCE_EVENT)
    before_json = payload_of(mutation.before)
    after_json = payload_of(mutation.after)

    owns_transaction = not conn.in_transaction
    if owns_transaction:
        # BEGIN IMMEDIATE takes the write lock up front: two concurrent appends must not read the
        # same tip and fork the chain.
        conn.execute("BEGIN IMMEDIATE")
    try:
        previous = tip_hash(conn) or GENESIS
        conn.execute(
            "INSERT INTO provenance_log ("
            " id, at, actor_kind, action, entity_id, reason,"
            " before_hash, after_hash, before_json, after_json, prev_link)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                event_id,
                to_db_datetime(moment),
                mutation.actor_kind.value,
                mutation.action.value,
                mutation.entity_id,
                mutation.reason,
                hash_payload(before_json),
                hash_payload(after_json),
                before_json,
                after_json,
                previous,
            ),
        )
    except BaseException:
        if owns_transaction and conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    if owns_transaction:
        conn.execute("COMMIT")

    return ProvenanceEvent(
        id=event_id,
        at=moment,
        actor_kind=mutation.actor_kind,
        action=mutation.action,
        entity_id=mutation.entity_id,
        reason=mutation.reason,
        before_hash=hash_payload(before_json),
        after_hash=hash_payload(after_json),
    )


def verify_chain(conn: sqlite3.Connection) -> ChainReport:
    """Walk the log and recompute every link.

    Verification is not paranoia about our own writes — the triggers already refuse UPDATE and
    DELETE. It is for databases that arrive from elsewhere: a restore whose triggers were dropped, a
    file copied mid-write, a tool that wrote around the schema. Cheap enough to run before a backup,
    after a restore, and in the invariant suite (SPEC §11).
    """
    problems: list[ChainProblem] = []
    expected_link = GENESIS
    entries = 0

    for row in conn.execute("SELECT * FROM provenance_log ORDER BY seq"):
        entries += 1
        if str(row["prev_link"]) != expected_link:
            problems.append(ChainProblem(seq=int(row["seq"]), reason=_link_reason(expected_link)))
        problems.extend(_payload_problems(row))
        expected_link = entry_hash(row)

    return ChainReport(entries=entries, problems=tuple(problems))


def _link_reason(expected_link: str) -> str:
    """Distinguish "history was cut short" from "an entry was grafted in"."""
    if expected_link == GENESIS:
        return "broken link: history does not start at genesis, earlier entries are missing"
    return "broken link: this entry does not follow its predecessor"


def _payload_problems(row: sqlite3.Row) -> tuple[ChainProblem, ...]:
    """Flag payloads that disagree with their recorded hash, or appear without one."""
    seq = int(row["seq"])
    found: list[ChainProblem] = []
    for label, hash_column, json_column in (
        ("before", "before_hash", "before_json"),
        ("after", "after_hash", "after_json"),
    ):
        stored_hash = row[hash_column]
        payload = row[json_column]
        if payload is None and stored_hash is not None:
            found.append(
                ChainProblem(seq=seq, reason=f"{label} hash recorded with no payload to check")
            )
        elif payload is not None and stored_hash is None:
            found.append(ChainProblem(seq=seq, reason=f"{label} payload recorded without its hash"))
        elif payload is not None and hash_payload(str(payload)) != str(stored_hash):
            found.append(
                ChainProblem(seq=seq, reason=f"{label} payload does not match its recorded hash")
            )
    return tuple(found)

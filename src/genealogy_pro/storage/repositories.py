"""Guarded writes: where SPEC §4's integrity rules actually bite.

The schema refuses impossible *shapes* -- a blank citation, an evidence row with no source, a delete
that would erase provenance. It cannot refuse an impossible *conclusion*: a claim marked `PROVEN` on
two images of one register page is a perfectly well-formed set of rows. That judgement needs the
rules in SPEC §4 and the gate in §5 applied on every write, which is this module's whole job.

Three properties hold for every write to a research record:

**Row change and audit entry commit together.** :meth:`_Writer._apply` opens one transaction (or
joins the caller's), writes the rows, then appends the provenance entry. There is no path that
changes a record without leaving history, and none that leaves history for a change that did not
happen. Place candidates and meta rows are the exception: a candidate is a work item keyed by the
text that produced it and meta is import bookkeeping, so neither is a research record. They are
written inside the caller's transaction, and the claims and entities around them carry the history.

**Nothing is deleted; records are tombstoned.** Tombstoning is refused while it would strand live
dependents -- retiring a source that still has evidence would leave orphan evidence behind the door
the schema guards. The caller retires or reassigns the dependents first, in an order the audit trail
shows.

**Fail closed.** An unknown vocabulary value, a missing score, an unresolved conflict: each blocks
rather than passes. A conclusion wrongly held at `HYPOTHESIS` costs one look at it; a conclusion
wrongly marked proven gets cited for a decade.

Creation, retirement, and in-place updates of what a re-import states differently live here today.
Supersession for research conclusions is still deliberately absent: what a corrected conclusion must
do instead of being overwritten depends on the review queue that arrives in M1.

Depends only on `domain-model`: gate numbers come from `domain.enums`, never from
here, so no threshold is defined twice.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
from types import MappingProxyType
from typing import Final, cast

from genealogy_pro.domain.entities import (
    Claim,
    ClaimRole,
    Contradiction,
    ContradictionResolution,
    ContradictionSide,
    Evidence,
    MediaLink,
    MediaObject,
    Person,
    ProposedEvidence,
    ProvenanceEvent,
    Provider,
    Source,
    TranscriptSegment,
    utcnow,
)
from genealogy_pro.domain.enums import (
    PROOF_GATE,
    ActorKind,
    ClaimStatus,
    ClaimType,
    ConfidenceBand,
    ConflictSeverity,
    EvidenceType,
    ProposalStatus,
    ProvenanceAction,
    ProviderKind,
    ResolutionOutcome,
    ScoreComponent,
    SourceTier,
    TriState,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.domain.scoring import ComponentScore, ComponentScores
from genealogy_pro.storage import provenance_log
from genealogy_pro.storage.codec import (
    from_db_datetime,
    json_tuple,
    to_db_datetime,
    to_json_tuple,
)

#: SQL statements applied in order inside one transaction, each with its bound parameters.
type _Statements = Sequence[tuple[str, Sequence[object]]]


# ------------------------------------------------------------------ refusals


class RepositoryError(RuntimeError):
    """A write was refused because accepting it would break the evidence model."""


class RecordNotFoundError(RepositoryError):
    """The record, or something it must already point at, is not in the database."""


class OrphanEvidenceError(RepositoryError):
    """Evidence without a usable source (SPEC §4: rejected here, not in the UI)."""


class UnsupportedClaimError(RepositoryError):
    """A claim with no supporting evidence, or stripped down to none while still live."""


class ProofGateNotMetError(RepositoryError):
    """`PROVEN` was requested and SPEC §5's gate says the evidence does not support that yet."""

    def __init__(self, message: str, failures: Sequence[str]) -> None:
        super().__init__(message)
        self.failures: tuple[str, ...] = tuple(failures)


class BlockedTombstoneError(RepositoryError):
    """Retiring this record would leave live records pointing at something retired."""


class DuplicateContradictionError(RepositoryError):
    """The same open disagreement is already filed.

    A distinct type because the caller's correct response is to skip it rather than to fix
    anything: detection re-runs over one pair of records every time a claim is re-scored or a file
    re-imported, and refusing loudly (instead of inserting a second row) is what keeps the review
    queue worth reading.
    """


class CyclicDerivationError(RepositoryError):
    """Lineage that loops back on itself, which would leave "root original" undefined."""


# ------------------------------------------------------------------ value objects


@dataclass(frozen=True, slots=True)
class CitationAssertion:
    """What the researcher asserts about one support link, as opposed to what the source says.

    GEDCOM 5.5.1 attaches these to the citation, not the document: `QUALITY_OF_DATA` (0-3) plus the
    citation's own text. Both annotate one link, so they travel together: keeping them in one value
    object stops a bare integer arriving without the note that explains it.
    """

    quality: int | None = None
    note: str = ""


#: The default when a caller asserts nothing: quality stays NULL so the source's tier applies.
_NO_CITATION_ASSERTION: Final[CitationAssertion] = CitationAssertion()


@dataclass(frozen=True, slots=True)
class ClaimAttachments:
    """Rows that belong to a claim besides the conclusion and its extracts.

    Role edges make a parent-child conclusion traversable, and a citation assertion says what the
    researcher thinks of one supporting extract. Both arrive with the claim or not at all, so they
    travel as one argument rather than widening the create signature past its lint budget.
    """

    roles: tuple[ClaimRole, ...] = ()
    citations: Mapping[str, CitationAssertion] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class ProofCheck:
    """Every input to SPEC §5's `PROVEN` gate, so a UI can state which condition failed.

    Read from the database rather than passed in: a conclusion is proven by what stands behind it,
    not by whatever a caller remembered to supply with the request.
    """

    score: int | None
    band: ConfidenceBand | None
    source_count: int
    independent_source_count: int
    #: Distinct supporting sources issued by an authority (SPEC §5's tree rule); see `failures()`.
    authority_backed_source_count: int
    provenance_complete: bool
    #: Only these block `PROVEN` (SPEC §5). Minors are reported separately rather than folded in.
    unresolved_major_conflicts: int
    unresolved_minor_conflicts: int = 0

    @property
    def ok(self) -> bool:
        return not self.failures()

    def failures(self) -> tuple[str, ...]:
        """Reasons in SPEC §5's order; empty means the gate passes."""
        reasons: list[str] = []
        if self.band is not ConfidenceBand.PROVEN:
            described = "unscored" if self.band is None else str(self.band.value)
            reasons.append(f"band is {described}, needs proven")
        if self.source_count < PROOF_GATE.min_sources:
            reasons.append(
                f"{self.source_count} supporting source(s), needs at least {PROOF_GATE.min_sources}"
            )
        if self.independent_source_count < PROOF_GATE.min_independent_originals:
            reasons.append(
                f"{self.independent_source_count} independent original record(s), needs at least "
                f"{PROOF_GATE.min_independent_originals}"
            )
        if self.authority_backed_source_count < PROOF_GATE.min_authority_backed_sources:
            reasons.append(
                f"{self.authority_backed_source_count} authority-backed source(s), needs at least "
                f"{PROOF_GATE.min_authority_backed_sources}: a user-generated tree or oral history "
                "alone can never satisfy PROVEN (SPEC §5)"
            )
        if not self.provenance_complete:
            reasons.append("provenance chain incomplete (evidence -> source -> provider)")
        if self.unresolved_major_conflicts:
            reasons.append(
                f"{self.unresolved_major_conflicts} unresolved major conflict(s); "
                f"{self.unresolved_minor_conflicts} minor one(s) do not block proof"
            )
        return tuple(reasons)


@dataclass(frozen=True, slots=True)
class ConflictCounts:
    """What the contradiction table says about one claim, as plain numbers.

    The app layer turns these into `evidence.scoring.Conflicts`. Storage deliberately returns ints
    and a bool rather than that type: module boundaries forbid `storage-sqlite` importing the
    evidence
    engine, and ADR-008 settled where a shared shape belongs — in `domain`, when both ends need one.
    Here only the caller composes, so nothing needs sharing.
    """

    unresolved_major: int = 0
    unresolved_minor: int = 0
    resolved_in_favour: bool = False


# ------------------------------------------------------------------ SQL
# Named parameters, so each query reads as one question rather than a row of positional marks.

#: Distinct root originals behind a claim's live evidence: every source is walked up its derivation
#: lineage and derivatives collapse onto the record they came from (SPEC §5 "Counting witnesses").
_ROOT_ORIGINALS_SQL: Final[str] = """
WITH RECURSIVE upward(src, node) AS (
    SELECT s.id, s.id
    FROM claim_support cs
    JOIN evidence e ON e.id = cs.evidence_id
    JOIN source   s ON s.id = e.source_id
    WHERE cs.claim_id = :claim AND cs.removed_at IS NULL AND e.tombstoned_at IS NULL
    UNION ALL
    SELECT upward.src, sd.original_source_id
    FROM upward
    JOIN source_derivation sd
      ON sd.derivative_source_id = upward.node AND sd.removed_at IS NULL
)
SELECT COUNT(DISTINCT node) AS n
FROM upward u
WHERE NOT EXISTS (
    SELECT 1 FROM source_derivation sd2
    WHERE sd2.derivative_source_id = u.node AND sd2.removed_at IS NULL
)
"""

#: Tiers that can stand on their own as proof, bound into `_AUTHORITY_BACKED_SOURCES_SQL` so the
#: vocabulary keeps its single home in `domain/enums.py`. A source with an unknown tier word matches
#: nothing and therefore cannot satisfy SPEC §5's tree rule -- fail closed in the direction that
#: matters: a mangled restore can never smuggle hearsay through the gate.
_AUTHORITY_TIERS: Final[tuple[str, ...]] = tuple(
    str(tier) for tier in SourceTier if not tier.user_generated
)

#: Distinct live supporting sources issued by an authority (SPEC §5's tree rule): user-generated
#: trees and oral histories count as witnesses but can never satisfy `PROVEN` on their own.
_AUTHORITY_BACKED_SOURCES_SQL: Final[str] = (
    "SELECT COUNT(DISTINCT e.source_id) AS n"
    " FROM claim_support cs"
    " JOIN evidence e ON e.id = cs.evidence_id"
    " JOIN source s ON s.id = e.source_id"
    f" WHERE cs.claim_id = :claim AND cs.removed_at IS NULL AND e.tombstoned_at IS NULL"
    f" AND s.tier IN ({', '.join(f':tier{index}' for index in range(len(_AUTHORITY_TIERS)))})"
)

#: Live supports whose chain to a citable, non-retired provider is broken anywhere along it.
_PROVENANCE_GAPS_SQL: Final[str] = """
SELECT COUNT(*) AS n
FROM claim_support cs
JOIN evidence e ON e.id = cs.evidence_id
LEFT JOIN source   s ON s.id = e.source_id AND s.tombstoned_at IS NULL
                     AND length(trim(s.citation)) > 0
LEFT JOIN provider p ON p.id = s.provider_id AND p.tombstoned_at IS NULL
WHERE cs.claim_id = :claim AND cs.removed_at IS NULL
  AND (e.tombstoned_at IS NOT NULL OR s.id IS NULL OR p.id IS NULL)
"""

#: Open conflicts touching the claim itself or the person it is about, split by severity. SPEC §5
#: blocks `PROVEN` on *major* conflicts only; a minor one costs 0.4 of the 15 consistency points
#: and leaves proof reachable, which is what "worth showing, not fatal" has to mean in arithmetic or
#: it is just prose. Counting both together would revert to Task 0.7's stricter placeholder rule.
_OPEN_CONFLICTS_SQL: Final[str] = """
SELECT
    COALESCE(SUM(CASE WHEN severity = 'major' THEN 1 ELSE 0 END), 0) AS major,
    COALESCE(SUM(CASE WHEN severity = 'minor' THEN 1 ELSE 0 END), 0) AS minor
FROM contradiction
WHERE resolved_at IS NULL AND tombstoned_at IS NULL AND subject_id IN (:claim, :person)
"""

#: Conflicts adjudicated *in favour of this claim* (SPEC §5's 0.7 state). The winner is the side
#: `preferred_side` points at, and it has to be that side's own `claim_id`: a resolution whose
#: winning alternative cites only an extract favours no conclusion, so it must not lift every claim
#: the disagreement touches.
#: The arithmetic behind a stored score: every component with the weight actually applied
#: (SPEC §5, §10). Nobody read this table before Task 1.14, which is why an explanation could be
#: written and then never shown: the parts existed, and only the total was ever displayed.
_COMPONENT_ROWS_SQL: Final[str] = """
SELECT component, value, weight
  FROM claim_score_component
 WHERE claim_id = :claim
 ORDER BY component
"""

#: One conclusion with the verdict, band and pack stamp it carries.
_CLAIM_READING_SQL: Final[str] = """
SELECT id, claim_type, subject_person_id, status, value, event_date, place_id,
       score, band, policy_version
  FROM claim
 WHERE id = :claim AND tombstoned_at IS NULL
"""

_RESOLVED_IN_FAVOUR_SQL: Final[str] = """
SELECT COUNT(*) AS n
FROM contradiction c
JOIN contradiction_side s ON s.contradiction_id = c.id AND s.side = c.preferred_side
WHERE c.tombstoned_at IS NULL
  AND c.resolution_outcome = 'resolved_in_favour'
  AND s.claim_id = :claim
"""

#: Walk upward from a candidate original; if it reaches the derivative, the new link closes a loop.
_CYCLE_WALK_SQL: Final[str] = """
WITH RECURSIVE up(node) AS (
    SELECT :from_original
    UNION ALL
    SELECT sd.original_source_id
    FROM up JOIN source_derivation sd
      ON sd.derivative_source_id = up.node AND sd.removed_at IS NULL
)
SELECT 1 FROM up WHERE up.node = :toward_derivative LIMIT 1
"""

#: Walk upward from one source and stop where nothing is attributed above it.
_ROOT_OF_SOURCE_SQL: Final[str] = """
WITH RECURSIVE up(node) AS (
    SELECT ?
    UNION ALL
    SELECT sd.original_source_id
    FROM up JOIN source_derivation sd
      ON sd.derivative_source_id = up.node AND sd.removed_at IS NULL
)
SELECT node FROM up
WHERE NOT EXISTS (
    SELECT 1 FROM source_derivation sd2
    WHERE sd2.derivative_source_id = up.node AND sd2.removed_at IS NULL
)
LIMIT 1
"""

_LIVE_SUPPORT_COUNT_SQL: Final[str] = (
    "SELECT COUNT(*) AS n FROM claim_support WHERE claim_id = :claim AND removed_at IS NULL"
)


# ------------------------------------------------------------------ helpers


def _scalar(conn: sqlite3.Connection, sql: str, params: dict[str, object]) -> int:
    row = conn.execute(sql, params).fetchone()
    return 0 if row is None else int(row["n"])


def _clock(at: datetime | None) -> tuple[datetime, str]:
    """Resolve one timestamp per mutation: the caller's clock for imports and tests, else now.

    Both halves come from the same instant so a row's `created_at` and its audit entry's `at` cannot
    drift apart, which would make an import irreproducible.
    """
    moment = utcnow() if at is None else at
    return moment, to_db_datetime(moment)


def read_vocabulary[TVocab: Enum](
    enum_type: type[TVocab], value: object, column: str, record_id: str
) -> TVocab:
    """Read a stored word back through the domain vocabulary.

    The schema holds no CHECK on these columns (SPEC §10 keeps one source of truth in
    `domain/enums.py`), so this is where a value written by an older build, a hand-edited file or a
    bad restore meets the current vocabulary. Refusing to guess beats inventing a status.
    """
    try:
        return enum_type(value)
    except ValueError as exc:
        raise RepositoryError(
            f"{record_id}: {column} holds {value!r}, which is not in the {enum_type.__name__} "
            "vocabulary; refusing to guess what it meant"
        ) from exc


# ------------------------------------------------------------------ shared plumbing


class _Writer:
    """Connection, actor, and the one transaction discipline every repository shares."""

    def __init__(self, conn: sqlite3.Connection, actor: ActorKind = ActorKind.USER) -> None:
        self._conn = conn
        self._actor = actor

    @property
    def actor(self) -> ActorKind:
        """Whose hand the audit trail records. An AI suggestion is never logged as a user action."""
        return self._actor

    def _apply(
        self,
        mutation: provenance_log.Mutation,
        statements: _Statements,
        *,
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """Apply `statements` and their audit entry as one indivisible unit."""
        conn = self._conn
        moment, _ = _clock(at)
        owns_transaction = not conn.in_transaction
        if owns_transaction:
            # Take the write lock up front so two writers cannot both read the chain tip.
            conn.execute("BEGIN IMMEDIATE")
        try:
            for sql, params in statements:
                conn.execute(sql, tuple(params))
            event = provenance_log.append(conn, mutation, at=moment)
        except BaseException:
            if owns_transaction and conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        if owns_transaction:
            conn.execute("COMMIT")
        return event

    def _exists(self, table: str, record_id: str) -> bool:
        row = self._conn.execute(
            f"SELECT 1 FROM {table} WHERE id = ? AND tombstoned_at IS NULL", (record_id,)
        ).fetchone()
        return row is not None

    def _require(self, table: str, record_id: str, *, why: str) -> None:
        if not self._exists(table, record_id):
            raise RecordNotFoundError(f"no live {table} {record_id}: {why}")

    def _live_row(self, table: str, record_id: str) -> sqlite3.Row | None:
        row = self._conn.execute(
            f"SELECT * FROM {table} WHERE id = ? AND tombstoned_at IS NULL", (record_id,)
        ).fetchone()
        return None if row is None else cast("sqlite3.Row", row)


# ------------------------------------------------------------------ person


class PersonRepository(_Writer):
    """People. Names are never identifiers, so every lookup is by id."""

    def create(
        self, person: Person, *, reason: str = "", at: datetime | None = None
    ) -> ProvenanceEvent:
        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=person.id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after=person,
                reason=reason,
            ),
            (
                (
                    "INSERT INTO person (id, normalized_name, given_name, surname, sex,"
                    " birth_year, death_year, living, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        person.id,
                        person.normalized_name,
                        person.given_name,
                        person.surname,
                        person.sex,
                        person.birth_year,
                        person.death_year,
                        person.living.value,
                        stamp,
                    ),
                ),
            ),
            at=at,
        )

    def get(self, person_id: str) -> Person | None:
        row = self._live_row("person", person_id)
        if row is None:
            return None
        return Person(
            id=str(row["id"]),
            normalized_name=str(row["normalized_name"]),
            given_name=row["given_name"],
            surname=row["surname"],
            sex=row["sex"],
            birth_year=row["birth_year"],
            death_year=row["death_year"],
            living=read_vocabulary(TriState, row["living"], "living", str(row["id"])),
        )

    def list_live(self) -> list[Person]:
        """Every live person, ordered deterministically by normalized name and id.

        Used by the workspace people directory: a picker must not be built from a reporting read
        such as coverage, whose list is filtered and bounded for a different purpose.
        """
        rows = self._conn.execute(
            "SELECT * FROM person WHERE tombstoned_at IS NULL "
            "ORDER BY CASE WHEN given_name IS NULL OR TRIM(given_name) = '' THEN 1 ELSE 0 END, "
            "normalized_name, id"
        ).fetchall()
        return [
            Person(
                id=str(row["id"]),
                normalized_name=str(row["normalized_name"]),
                given_name=row["given_name"],
                surname=row["surname"],
                sex=row["sex"],
                birth_year=row["birth_year"],
                death_year=row["death_year"],
                living=read_vocabulary(TriState, row["living"], "living", str(row["id"])),
            )
            for row in rows
        ]

    def update(
        self, person: Person, *, reason: str = "", at: datetime | None = None
    ) -> ProvenanceEvent | None:
        """Apply only the fields that differ, or nothing at all.

        A re-import rewrites what the file states differently and leaves every other column alone:
        rebinding an unchanged value would look like an edit and would hide what actually moved.
        ``None`` means the row already said this, so the no-op guarantee has a write to point at.

        Raises:
            RecordNotFoundError: no live person with this id, so there is nothing to bring up to
                date.
        """
        row = self._live_row("person", person.id)
        if row is None:
            raise RecordNotFoundError(f"no live person {person.id} to update")

        stored: dict[str, object] = {
            "normalized_name": row["normalized_name"],
            "given_name": row["given_name"],
            "surname": row["surname"],
            "sex": row["sex"],
            "birth_year": row["birth_year"],
            "death_year": row["death_year"],
            "living": row["living"],
        }
        wanted: dict[str, object] = {
            "normalized_name": person.normalized_name,
            "given_name": person.given_name,
            "surname": person.surname,
            "sex": person.sex,
            "birth_year": person.birth_year,
            "death_year": person.death_year,
            "living": person.living.value,
        }
        changed = {name: value for name, value in wanted.items() if stored[name] != value}
        if not changed:
            return None

        _, stamp = _clock(at)
        assignments = ", ".join(f"{name} = ?" for name in changed)
        return self._apply(
            provenance_log.Mutation(
                entity_id=person.id,
                action=ProvenanceAction.UPDATED,
                actor_kind=self.actor,
                before={name: stored[name] for name in changed},
                after=changed,
                reason=reason or "re-import changed " + ", ".join(changed),
            ),
            (
                (
                    f"UPDATE person SET {assignments}, updated_at = ?"
                    " WHERE id = ? AND tombstoned_at IS NULL",
                    (*changed.values(), stamp, person.id),
                ),
            ),
            at=at,
        )

    def tombstone(
        self, person_id: str, *, reason: str, at: datetime | None = None
    ) -> ProvenanceEvent:
        """Retire a person only once nothing live still depends on them."""
        before = self.get(person_id)
        if before is None:
            raise RecordNotFoundError(f"no live person {person_id} to retire")

        dependents = _scalar(
            self._conn,
            """
            SELECT (
                (SELECT COUNT(*) FROM claim c
                  WHERE c.subject_person_id = :id AND c.tombstoned_at IS NULL)
              + (SELECT COUNT(*) FROM claim_role cr JOIN claim c ON c.id = cr.claim_id
                  WHERE cr.person_id = :id AND c.tombstoned_at IS NULL)
              + (SELECT COUNT(*) FROM media_link ml
                  WHERE ml.person_id = :id AND ml.tombstoned_at IS NULL)
            ) AS n
            """,
            {"id": person_id},
        )
        if dependents:
            raise BlockedTombstoneError(
                f"person {person_id} still carries {dependents} live claim(s) or media link(s); "
                "retire or reassign "
                "them first, so no conclusion is left pointing at a retired person"
            )

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=person_id,
                action=ProvenanceAction.TOMBSTONED,
                actor_kind=self.actor,
                before=before,
                reason=reason,
            ),
            (
                (
                    "UPDATE person SET tombstoned_at = ? WHERE id = ? AND tombstoned_at IS NULL",
                    (stamp, person_id),
                ),
            ),
            at=at,
        )


# ------------------------------------------------------------------ name variant

#: Alternate names live outside the person row, so this is where `_MARNM` lands (ADR-014). The FTS
#: triggers from migration 0006 keep them searchable; this repository only decides whether the row
#: already exists, which is what makes a re-import silent.


class NameVariantRepository(_Writer):
    """Alternate name forms: the married surname a person is also indexed under."""

    def ensure(
        self,
        person_id: str,
        variant_name: str,
        kind: str | None = None,
        *,
        source_id: str | None = None,
        at: datetime | None = None,
    ) -> str | None:
        """Record this name once; return its id, or ``None`` when the person already has it.

        The pair is the identity, not the text alone: two people may share a married surname, and a
        person may hold one form twice under different kinds only if the first row was retired.
        """
        name = variant_name.strip()
        if not name:
            raise RepositoryError(
                "a name variant needs the text as written; a blank row says nothing"
            )
        self._require("person", person_id, why="a name variant belongs to a live person")

        existing = self._conn.execute(
            "SELECT 1 FROM name_variant"
            " WHERE person_id = ? AND variant_name = ? AND tombstoned_at IS NULL",
            (person_id, name),
        ).fetchone()
        if existing is not None:
            return None

        variant_id = new_id(IdPrefix.NAME_VARIANT)
        _, stamp = _clock(at)
        self._apply(
            provenance_log.Mutation(
                entity_id=variant_id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after={"person_id": person_id, "variant_name": name, "kind": kind},
                reason=f"alternate name for {person_id}",
            ),
            (
                (
                    "INSERT INTO name_variant (id, person_id, variant_name, kind, source_id,"
                    " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (variant_id, person_id, name, kind, source_id, stamp),
                ),
            ),
            at=at,
        )
        return variant_id


# ------------------------------------------------------------------ provider


class ProviderRepository(_Writer):
    """Where records come from: a tree site, an archive, or the researcher's own capture."""

    def find_by_name(self, name: str) -> Provider | None:
        """The live provider with exactly this name, as the file wrote it.

        No case folding and no fuzzy matching: two producers whose names differ by a dot are two
        providers, and guessing which one a header meant is identity resolution, not import.
        """
        row = self._conn.execute(
            "SELECT * FROM provider WHERE name = ? AND tombstoned_at IS NULL"
            " ORDER BY created_at, id LIMIT 1",
            (name,),
        ).fetchone()
        return None if row is None else self._entity(row)

    def get(self, provider_id: str) -> Provider | None:
        row = self._live_row("provider", provider_id)
        return None if row is None else self._entity(row)

    def create(
        self, provider: Provider, *, reason: str = "", at: datetime | None = None
    ) -> ProvenanceEvent:
        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=provider.id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after=provider,
                reason=reason,
            ),
            (
                (
                    "INSERT INTO provider (id, name, kind, country, url, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        provider.id,
                        provider.name,
                        provider.kind.value,
                        provider.country,
                        provider.url,
                        stamp,
                    ),
                ),
            ),
            at=at,
        )

    def _entity(self, row: sqlite3.Row) -> Provider:
        return Provider(
            id=str(row["id"]),
            name=str(row["name"]),
            kind=read_vocabulary(ProviderKind, row["kind"], "kind", str(row["id"])),
            country=row["country"],
            url=row["url"],
        )


# ------------------------------------------------------------------ source


class SourceRepository(_Writer):
    """Documents and their lineage. A source without a citation cannot exist (schema-enforced)."""

    def create(
        self, source: Source, *, reason: str = "", at: datetime | None = None
    ) -> ProvenanceEvent:
        self._require("provider", source.provider_id, why="a source must come from somewhere")
        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=source.id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after=source,
                reason=reason,
            ),
            (
                (
                    "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier,"
                    " created_or_published, source_type, repository_reference, image_path,"
                    " language, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        source.id,
                        source.provider_id,
                        source.title,
                        source.citation,
                        to_db_datetime(source.retrieved_at),
                        int(source.tier),
                        source.created_or_published,
                        source.source_type,
                        source.repository_reference,
                        source.image_path,
                        source.language,
                        stamp,
                    ),
                ),
            ),
            at=at,
        )

    def get(self, source_id: str) -> Source | None:
        row = self._live_row("source", source_id)
        if row is None:
            return None
        return Source(
            id=str(row["id"]),
            provider_id=str(row["provider_id"]),
            title=str(row["title"]),
            citation=str(row["citation"]),
            retrieved_at=from_db_datetime(str(row["retrieved_at"])),
            tier=read_vocabulary(SourceTier, row["tier"], "tier", str(row["id"])),
            created_or_published=row["created_or_published"],
            source_type=row["source_type"],
            repository_reference=row["repository_reference"],
            image_path=row["image_path"],
            language=row["language"],
        )

    def find_identical(self, source: Source) -> Source | None:
        """The live row that already says exactly this, for a source with no producer id.

        An inline citation has no pointer to match on, so its own text is the identity: the same
        provider, title, citation, tier and publication date name the same document. A changed
        title is a different row, which is the honest outcome -- nothing says it is the same one.
        """
        row = self._conn.execute(
            "SELECT id FROM source WHERE provider_id = ? AND title = ? AND citation = ?"
            " AND tier = ? AND created_or_published IS ? AND tombstoned_at IS NULL"
            " ORDER BY created_at, id LIMIT 1",
            (
                source.provider_id,
                source.title,
                source.citation,
                int(source.tier),
                source.created_or_published,
            ),
        ).fetchone()
        return None if row is None else self.get(str(row["id"]))

    def tombstone(
        self, source_id: str, *, reason: str, at: datetime | None = None
    ) -> ProvenanceEvent:
        before = self.get(source_id)
        if before is None:
            raise RecordNotFoundError(f"no live source {source_id} to retire")

        extracts = _scalar(
            self._conn,
            "SELECT COUNT(*) AS n FROM evidence WHERE source_id = :id AND tombstoned_at IS NULL",
            {"id": source_id},
        )
        if extracts:
            raise BlockedTombstoneError(
                f"source {source_id} still has {extracts} live evidence extract(s); retire those "
                "first -- retiring the source would leave orphan evidence (SPEC §4)"
            )

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=source_id,
                action=ProvenanceAction.TOMBSTONED,
                actor_kind=self.actor,
                before=before,
                reason=reason,
            ),
            (
                (
                    "UPDATE source SET tombstoned_at = ? WHERE id = ? AND tombstoned_at IS NULL",
                    (stamp, source_id),
                ),
            ),
            at=at,
        )

    # -------------------------------------------------------------- lineage

    def link_original(
        self,
        derivative_source_id: str,
        original_source_id: str,
        *,
        reason: str = "",
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """Record that one source was copied, indexed or transcribed from another.

        This makes independence countable: without it, two websites holding one register page look
        like corroboration (SPEC §5, "Counting witnesses").
        """
        if derivative_source_id == original_source_id:
            raise CyclicDerivationError(f"source {derivative_source_id} cannot be its own original")
        self._require("source", derivative_source_id, why="the copy must exist to be attributed")
        self._require(
            "source", original_source_id, why="the original must exist to attribute to it"
        )

        closes_cycle = self._conn.execute(
            _CYCLE_WALK_SQL,
            {"from_original": original_source_id, "toward_derivative": derivative_source_id},
        ).fetchone()
        if closes_cycle is not None:
            raise CyclicDerivationError(
                f"attributing {derivative_source_id} to {original_source_id} would close a loop:"
                " that original already descends from this copy, so no root could be found"
            )

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=derivative_source_id,
                action=ProvenanceAction.UPDATED,
                actor_kind=self.actor,
                after={"derived_from": original_source_id},
                reason=reason or f"derived from {original_source_id}",
            ),
            (
                (
                    "INSERT INTO source_derivation (derivative_source_id, original_source_id,"
                    " created_at) VALUES (?, ?, ?)",
                    (derivative_source_id, original_source_id, stamp),
                ),
            ),
            at=at,
        )

    def root_original(self, source_id: str) -> str | None:
        """The record a source ultimately descends from; itself when nothing is attributed.

        ``None`` means the id is unknown or retired. A cycle would make this walk non-terminating,
        which is why :meth:`link_original` refuses them instead of leaving the walk to cope.
        """
        row = self._conn.execute(_ROOT_OF_SOURCE_SQL, (source_id,)).fetchone()
        return None if row is None else str(row["node"])


# ------------------------------------------------------------------ evidence


class EvidenceRepository(_Writer):
    """Extracts from documents. Every one must hang off a live, citable source."""

    def create(
        self, evidence: Evidence, *, reason: str = "", at: datetime | None = None
    ) -> ProvenanceEvent:
        if not self._exists("source", evidence.source_id):
            raise OrphanEvidenceError(
                f"evidence {evidence.id} cites source {evidence.source_id}, which is absent or "
                "retired; orphan evidence is rejected here, not in the UI (SPEC §4)"
            )

        return self._apply(
            provenance_log.Mutation(
                entity_id=evidence.id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after=evidence,
                reason=reason,
            ),
            (
                (
                    "INSERT INTO evidence (id, source_id, evidence_type, extracted_text,"
                    " created_at, confidence, segment_ids_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        evidence.id,
                        evidence.source_id,
                        evidence.evidence_type.value,
                        evidence.extracted_text,
                        # The extract carries its own creation time: pulling the text from the
                        # record is a fact about the research, not about this write.
                        to_db_datetime(evidence.created_at),
                        evidence.confidence,
                        to_json_tuple(evidence.transcript_segment_ids),
                    ),
                ),
            ),
            at=at,
        )

    def get(self, evidence_id: str) -> Evidence | None:
        row = self._live_row("evidence", evidence_id)
        if row is None:
            return None
        return Evidence(
            id=str(row["id"]),
            source_id=str(row["source_id"]),
            evidence_type=read_vocabulary(
                EvidenceType, row["evidence_type"], "evidence_type", str(row["id"])
            ),
            extracted_text=str(row["extracted_text"]),
            created_at=from_db_datetime(str(row["created_at"])),
            confidence=row["confidence"],
            transcript_segment_ids=json_tuple(str(row["segment_ids_json"])),
        )

    def live_text_index(self, source_id: str) -> dict[str, str]:
        """Every live extract of this source, text -> id, oldest first on a collision.

        This is the import's dedup key in bulk. Asking for one text at a time scans the whole
        extract set of the source on every call, so a file with tens of thousands of claims does
        tens of thousands of scans of a table it is growing itself. One pass gives the same
        answers and the same tie-break: a repeated text keeps the row created first.

        Scoped to the source on purpose: the same sentence in two documents is two pieces of
        evidence, and collapsing them would turn one witness into two.
        """
        index: dict[str, str] = {}
        rows = self._conn.execute(
            "SELECT id, extracted_text FROM evidence"
            " WHERE source_id = ? AND tombstoned_at IS NULL"
            " ORDER BY created_at, id",
            (source_id,),
        )
        for row in rows:
            index.setdefault(row["extracted_text"], str(row["id"]))
        return index

    def tombstone(
        self, evidence_id: str, *, reason: str, at: datetime | None = None
    ) -> ProvenanceEvent:
        before = self.get(evidence_id)
        if before is None:
            raise RecordNotFoundError(f"no live evidence {evidence_id} to retire")

        load_bearing = _scalar(
            self._conn,
            """
            SELECT COUNT(*) AS n
            FROM claim_support cs JOIN claim c ON c.id = cs.claim_id
            WHERE cs.evidence_id = :id AND cs.removed_at IS NULL AND c.tombstoned_at IS NULL
            """,
            {"id": evidence_id},
        )
        if load_bearing:
            raise BlockedTombstoneError(
                f"evidence {evidence_id} still supports {load_bearing} live claim(s); remove the "
                "support first, so a conclusion is visibly weakened rather than left unsupported"
            )

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=evidence_id,
                action=ProvenanceAction.TOMBSTONED,
                actor_kind=self.actor,
                before=before,
                reason=reason,
            ),
            (
                (
                    "UPDATE evidence SET tombstoned_at = ? WHERE id = ? AND tombstoned_at IS NULL",
                    (stamp, evidence_id),
                ),
            ),
            at=at,
        )


# ------------------------------------------------------------------ claim


#: Re-scoring replaces an explanation rather than stacking a second beside it: the primary key is
#: (claim_id, component), so an INSERT alone would fail the next time the claim is scored.
_COMPONENT_UPSERT_SQL: Final[str] = (
    "INSERT INTO claim_score_component (claim_id, component, value, weight, policy_version)"
    " VALUES (?, ?, ?, ?, ?)"
    " ON CONFLICT (claim_id, component) DO UPDATE SET"
    " value = excluded.value, weight = excluded.weight,"
    " policy_version = excluded.policy_version"
)

#: A conclusion together with the verdict arithmetic stored beside it. `Claim` carries no score on
#: purpose -- a score is derived, versioned and re-derivable -- so a read path that has to say
#: "highly likely" needs the stored score, its band and the policy that produced it in one row.
_ABOUT_CLAIMS_SQL: Final[str] = """
SELECT id, claim_type, subject_person_id, status, value, event_date, place_id,
       score, band, policy_version
  FROM claim
 WHERE subject_person_id = :person AND tombstoned_at IS NULL
 ORDER BY created_at, id
"""

#: Conclusions that still assert something, oldest first, optionally narrowed to one person.
#: `REJECTED` is excluded (SPEC §6 rule 1): a conclusion somebody decided against stays on the
#: record but supports nothing, so it cannot be one side of a live disagreement.
_LIVE_CLAIMS_SQL: Final[str] = """
SELECT id, claim_type, subject_person_id, status, value, event_date, place_id
  FROM claim
 WHERE tombstoned_at IS NULL
   AND status IN (:hypothesis, :proven)
   AND (:person IS NULL OR subject_person_id = :person)
 ORDER BY created_at, id
"""

#: How a set of conclusions names the people in them, in one statement, chunked by the caller for
#: the same parameter-limit reason as `_LIVE_SUPPORTS_SQL`.
_CLAIM_ROLES_SQL: Final[str] = """
SELECT claim_id, person_id, role
  FROM claim_role
 WHERE claim_id IN ({names})
 ORDER BY claim_id, person_id, role
"""

#: Live extracts behind a set of conclusions, in one statement. The caller binds the ids, and
#: chunks them, because SQLite caps how many parameters one statement may carry while a 500-node
#: tree can name far more conclusions than a single `IN` list.
_LIVE_SUPPORTS_SQL: Final[str] = """
SELECT cs.claim_id, cs.evidence_id
  FROM claim_support cs
  JOIN evidence e ON e.id = cs.evidence_id AND e.tombstoned_at IS NULL
 WHERE cs.claim_id IN ({names}) AND cs.removed_at IS NULL
 ORDER BY cs.created_at, cs.id
"""

#: Below SQLite's own parameter ceiling (999 on the stock build): a limit the database imposes,
#: not a tuning knob to optimise.
_SUPPORT_CHUNK: Final[int] = 500


@dataclass(frozen=True, slots=True)
class ClaimReading:
    """One conclusion as a reader needs it: identity, verdict, score, and its policy stamp."""

    claim: Claim
    score: int | None
    band: ConfidenceBand | None
    policy_version: int | None


class ClaimRepository(_Writer):
    """Conclusions: born from evidence, scored by policy, proven only when SPEC §5 allows it."""

    def create(
        self,
        claim: Claim,
        supporting_evidence_ids: Sequence[str],
        *,
        attachments: ClaimAttachments | None = None,
        reason: str = "",
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """A claim enters the world supported; there is no unsupported entry point.

        Admitting a bare claim would make "not linked yet" a state every later gate had to tolerate,
        which is how unsourced lineages start: type the conclusion first, find the document never.

        The attachments are the edges the conclusion is read through and what the researcher
        asserts about one supporting extract. They land in the same transaction as the claim, so a
        rejected edge cannot leave half a family behind.
        """
        if not supporting_evidence_ids:
            raise UnsupportedClaimError(
                f"claim {claim.id} would have no evidence; cite at least one extract (SPEC §4)"
            )
        unique_ids = list(dict.fromkeys(supporting_evidence_ids))  # keep order, drop repeats
        for evidence_id in unique_ids:
            self._require_live_evidence(evidence_id, claim_id=claim.id)

        attached = attachments or ClaimAttachments()
        self._check_roles(claim.id, attached.roles)
        stray = sorted(set(attached.citations) - set(unique_ids))
        if stray:
            raise RepositoryError(
                f"claim {claim.id} asserts a citation quality for {', '.join(stray)}, which it "
                "does not cite; the assertion would be stored nowhere"
            )

        _, stamp = _clock(at)
        insert_claim = (
            "INSERT INTO claim (id, claim_type, subject_person_id, status, value, event_date,"
            " place_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                claim.id,
                claim.claim_type.value,
                claim.subject_person_id,
                claim.status.value,
                claim.value,
                claim.event_date,
                claim.place_id,
                stamp,
            ),
        )
        insert_roles = [
            (
                "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)",
                (role.claim_id, role.person_id, role.role),
            )
            for role in attached.roles
        ]
        insert_supports = []
        for evidence_id in unique_ids:
            assertion = attached.citations.get(evidence_id, _NO_CITATION_ASSERTION)
            insert_supports.append(
                (
                    "INSERT INTO claim_support (claim_id, evidence_id, quality, analysis_note,"
                    " created_at) VALUES (?, ?, ?, ?, ?)",
                    (claim.id, evidence_id, assertion.quality, assertion.note, stamp),
                )
            )

        return self._apply(
            provenance_log.Mutation(
                entity_id=claim.id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after=claim,
                reason=reason or f"supported by {len(unique_ids)} extract(s)",
            ),
            (insert_claim, *insert_roles, *insert_supports),
            at=at,
        )

    def _check_roles(self, claim_id: str, roles: Sequence[ClaimRole]) -> None:
        """Refuse a role set that would be ambiguous or point at nothing, before any write."""
        seen: set[tuple[str, str, str]] = set()
        for role in roles:
            if role.claim_id != claim_id:
                raise RepositoryError(
                    f"role edge names claim {role.claim_id}, but it is being created as "
                    f"{claim_id}; an edge on the wrong conclusion would be invisible to every "
                    "traversal"
                )
            key = (role.claim_id, role.person_id, role.role)
            if key in seen:
                raise RepositoryError(
                    f"claim {claim_id} lists {role.person_id} as {role.role!r} twice; one person "
                    "holds one position on a conclusion"
                )
            seen.add(key)
            self._require("person", role.person_id, why="a role edge must name a live person")

    def get(self, claim_id: str) -> Claim | None:
        row = self._live_row("claim", claim_id)
        if row is None:
            return None
        return Claim(
            id=str(row["id"]),
            claim_type=read_vocabulary(ClaimType, row["claim_type"], "claim_type", str(row["id"])),
            subject_person_id=str(row["subject_person_id"]),
            status=read_vocabulary(ClaimStatus, row["status"], "status", str(row["id"])),
            value=row["value"],
            event_date=row["event_date"],
            place_id=row["place_id"],
        )

    def find_matching(self, claim: Claim, roles: Sequence[ClaimRole] = ()) -> str | None:
        """The live conclusion that states the same thing, per mapping doc section 4.

        Event claims are keyed by subject, type, date and place. A parent-child claim is keyed by
        its child and role set, and a marriage by its spouses, because those claims carry no date or
        place of their own when the family record states none. Status is not part of the key: a
        conclusion somebody already reviewed is still the same conclusion on re-import.
        """
        if claim.claim_type in {ClaimType.PARENT_CHILD, ClaimType.MARRIAGE}:
            return self._find_with_roles(
                claim, roles, subject=claim.claim_type is ClaimType.PARENT_CHILD
            )
        row = self._conn.execute(
            "SELECT id FROM claim WHERE claim_type = ? AND subject_person_id = ?"
            " AND event_date IS ? AND value IS ? AND tombstoned_at IS NULL"
            " ORDER BY created_at, id LIMIT 1",
            (claim.claim_type.value, claim.subject_person_id, claim.event_date, claim.value),
        ).fetchone()
        return None if row is None else str(row["id"])

    def has_support(self, claim_id: str, evidence_id: str) -> bool:
        """Whether this extract currently supports the claim, ignoring links already withdrawn."""
        row = self._conn.execute(
            "SELECT 1 FROM claim_support"
            " WHERE claim_id = ? AND evidence_id = ? AND removed_at IS NULL",
            (claim_id, evidence_id),
        ).fetchone()
        return row is not None

    def claims_about(self, person_id: str) -> tuple[ClaimReading, ...]:
        """Every live conclusion whose subject is this person, oldest first.

        Unfiltered on purpose. A rejected conclusion is as much part of a person's page as a proven
        one; deciding which of them draws a line or makes it onto a chronology is the read models'
        job (`evidence/projection.py`, `evidence/timeline.py`), and putting that decision here would
        give two places for the same rule to disagree.
        """
        readings: list[ClaimReading] = []
        for row in self._conn.execute(_ABOUT_CLAIMS_SQL, {"person": person_id}):
            claim_id = str(row["id"])
            readings.append(
                ClaimReading(
                    claim=Claim(
                        id=claim_id,
                        claim_type=read_vocabulary(
                            ClaimType, row["claim_type"], "claim_type", claim_id
                        ),
                        subject_person_id=str(row["subject_person_id"]),
                        status=read_vocabulary(ClaimStatus, row["status"], "status", claim_id),
                        value=row["value"],
                        event_date=row["event_date"],
                        place_id=row["place_id"],
                    ),
                    score=None if row["score"] is None else int(row["score"]),
                    band=(
                        None
                        if row["band"] is None
                        else read_vocabulary(ConfidenceBand, row["band"], "band", claim_id)
                    ),
                    policy_version=(
                        None if row["policy_version"] is None else int(row["policy_version"])
                    ),
                )
            )
        return tuple(readings)

    def live_claims(self, person_id: str | None = None) -> tuple[Claim, ...]:
        """Every conclusion still asserting something, oldest first.

        The sweep needs the whole live corpus in one round trip, not one `get` per person:
        a contradiction is a *pair*, so it can only be found by looking at the claims that
        sit next to each other in the same field.
        """
        rows = self._conn.execute(
            _LIVE_CLAIMS_SQL,
            {
                "hypothesis": ClaimStatus.HYPOTHESIS.value,
                "proven": ClaimStatus.PROVEN.value,
                "person": person_id,
            },
        ).fetchall()
        return tuple(
            Claim(
                id=row["id"],
                claim_type=read_vocabulary(ClaimType, row["claim_type"], "claim_type", row["id"]),
                subject_person_id=row["subject_person_id"],
                status=read_vocabulary(ClaimStatus, row["status"], "status", row["id"]),
                value=row["value"],
                event_date=row["event_date"],
                place_id=row["place_id"],
            )
            for row in rows
        )

    def roles_for(self, claim_ids: Sequence[str]) -> dict[str, tuple[ClaimRole, ...]]:
        """Who each conclusion names, in one statement instead of one query per claim.

        The role is returned as written. `claim_role.role` is free TEXT on purpose (SPEC §10):
        a marriage conclusion names a `husband` and a `wife`, which are real positions in a
        family record but not lineage roles, and coercing every role through `LineageRole` here
        would refuse a genuine marriage claim instead of reporting it. Lineage queries filter to
        the lineage vocabulary in SQL, so the vocabulary guard belongs where the traversal needs
        it, not in the general read.
        """
        wanted = list(dict.fromkeys(claim_ids))
        grouped: dict[str, list[ClaimRole]] = {}
        for start in range(0, len(wanted), _SUPPORT_CHUNK):
            chunk = wanted[start : start + _SUPPORT_CHUNK]
            names = ", ".join(f":r{index}" for index in range(len(chunk)))
            params = {f"r{index}": claim_id for index, claim_id in enumerate(chunk)}
            for row in self._conn.execute(_CLAIM_ROLES_SQL.format(names=names), params):
                grouped.setdefault(str(row["claim_id"]), []).append(
                    ClaimRole(
                        claim_id=str(row["claim_id"]),
                        person_id=str(row["person_id"]),
                        role=str(row["role"]),
                    )
                )
        return {claim_id: tuple(grouped.get(claim_id, ())) for claim_id in wanted}

    def live_support_ids(self, claim_ids: Iterable[str]) -> dict[str, tuple[str, ...]]:
        """The live extracts behind each of these conclusions, in one round trip per chunk.

        Ordered by when the link was written, then by id, so two reads of the same database report
        the same witnesses in the same order. Retired extracts are excluded: a withdrawn link
        supports nothing, and counting it would inflate an edge that a reviewer can see is gone.
        """
        wanted = list(dict.fromkeys(claim_ids))
        supports: dict[str, list[str]] = {}
        for start in range(0, len(wanted), _SUPPORT_CHUNK):
            chunk = wanted[start : start + _SUPPORT_CHUNK]
            names = ", ".join(f":c{index}" for index in range(len(chunk)))
            params = {f"c{index}": claim_id for index, claim_id in enumerate(chunk)}
            for row in self._conn.execute(_LIVE_SUPPORTS_SQL.format(names=names), params):
                supports.setdefault(str(row["claim_id"]), []).append(str(row["evidence_id"]))
        return {claim_id: tuple(supports.get(claim_id, ())) for claim_id in wanted}

    def _find_with_roles(
        self, claim: Claim, roles: Sequence[ClaimRole], *, subject: bool
    ) -> str | None:
        """Find a live conclusion by its role set, without scanning every claim of the type.

        The role set is what makes a parent-child or marriage claim *the same claim*, so it has to
        be compared in full. Starting from one of the people in that set uses `ix_claim_role_person`
        and narrows the search to "the claims that mention this person" -- the same answer, and the
        difference between re-importing 30,000 records in seconds and in minutes.
        """
        wanted = {(role.person_id, role.role) for role in roles}
        if wanted:
            sql = (
                "SELECT DISTINCT c.id FROM claim c"
                " JOIN claim_role r ON r.claim_id = c.id"
                " WHERE r.person_id = ? AND c.claim_type = ? AND c.tombstoned_at IS NULL"
            )
            params: list[object] = [roles[0].person_id, claim.claim_type.value]
        else:
            sql = "SELECT c.id FROM claim c WHERE c.claim_type = ? AND c.tombstoned_at IS NULL"
            params = [claim.claim_type.value]
        if subject:
            sql += " AND c.subject_person_id = ?"
            params.append(claim.subject_person_id)
        for row in self._conn.execute(sql + " ORDER BY c.created_at, c.id", params):
            if self._role_pairs(str(row["id"])) == wanted:
                return str(row["id"])
        return None

    def _role_pairs(self, claim_id: str) -> set[tuple[str, str]]:
        return {
            (str(row["person_id"]), str(row["role"]))
            for row in self._conn.execute(
                "SELECT person_id, role FROM claim_role WHERE claim_id = ?", (claim_id,)
            )
        }

    def add_support(
        self,
        claim_id: str,
        evidence_id: str,
        *,
        citation: CitationAssertion = _NO_CITATION_ASSERTION,
        reason: str = "",
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """Attach another extract, with whatever the researcher asserts about that citation."""
        self._require("claim", claim_id, why="only a live conclusion can take on more evidence")
        self._require_live_evidence(evidence_id, claim_id=claim_id)

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=claim_id,
                action=ProvenanceAction.UPDATED,
                actor_kind=self.actor,
                after={"added_support": evidence_id, "quality": citation.quality},
                reason=reason or f"support added from {evidence_id}",
            ),
            (
                (
                    "INSERT INTO claim_support (claim_id, evidence_id, quality, analysis_note,"
                    " created_at) VALUES (?, ?, ?, ?, ?)",
                    (claim_id, evidence_id, citation.quality, citation.note, stamp),
                ),
            ),
            at=at,
        )

    def remove_support(
        self, claim_id: str, evidence_id: str, *, reason: str, at: datetime | None = None
    ) -> ProvenanceEvent:
        """Un-link an extract.

        The last one cannot go while the conclusion itself still stands, because SPEC §4 forbids a
        live claim with no evidence. A retired claim is different: retiring first, then un-linking,
        is the order that lets a discarded conclusion be taken apart without breaking that rule.
        """
        known = self._conn.execute("SELECT 1 FROM claim WHERE id = ?", (claim_id,)).fetchone()
        if known is None:
            raise RecordNotFoundError(f"no claim {claim_id}: there is nothing here to un-link")

        remaining = _scalar(
            self._conn,
            """
            SELECT COUNT(*) AS n FROM claim_support
            WHERE claim_id = :claim AND removed_at IS NULL AND evidence_id <> :evidence
            """,
            {"claim": claim_id, "evidence": evidence_id},
        )
        if remaining == 0 and self._exists("claim", claim_id):
            raise UnsupportedClaimError(
                f"removing the only support would leave claim {claim_id} with no evidence; retire "
                "the claim first if the conclusion no longer stands (SPEC §4)"
            )

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=claim_id,
                action=ProvenanceAction.UPDATED,
                actor_kind=self.actor,
                after={"removed_support": evidence_id},
                reason=reason,
            ),
            (
                (
                    "UPDATE claim_support SET removed_at = ? WHERE claim_id = ? AND evidence_id = ?"
                    " AND removed_at IS NULL",
                    (stamp, claim_id, evidence_id),
                ),
            ),
            at=at,
        )

    def set_score(
        self,
        claim_id: str,
        score: ComponentScores,
        *,
        reason: str = "",
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """Store a computed score and the explanation that produced it, or neither.

        The band comes from :attr:`ComponentScores.band`, which derives it from the total. Storage
        never takes a band as an argument: a stored band disagreeing with its score is the v3 defect
        where one conclusion was proven and not-proven at the same time.

        The explanation arrives inside `score` -- component, value and the weight actually applied,
        because weights are pack-overridable and a bare `policy_version` would not say what 20 meant
        in whichever pack scored this claim. What is *not* re-checked here is that the words name
        real components, that each appears once, and that the parts add up to the total: those are
        construction-time invariants on :class:`ComponentScores`, so any score that exists already
        holds them. Checking twice would put one rule in two places.

        Everything is written in one transaction (ADR-003). A score whose components failed halfway
        would be explained by a mixture of two scorings -- the same class of bug as a band that
        disagrees with its score, just harder to notice.

        Raises:
            RecordNotFoundError: no such claim, live or retired. A total outside 0-100 never gets
                here: :class:`ComponentScores` refuses it on construction, against the very band
                table this method reads.
        """
        self._require("claim", claim_id, why="nothing can be scored that is not there")
        band = score.band
        rows = tuple(
            (claim_id, item.component.value, item.value, item.weight, score.policy_version)
            for item in score.components
        )

        _, stamp = _clock(at)
        statements: list[tuple[str, tuple[object, ...]]] = [
            (
                "UPDATE claim SET score = ?, band = ?, policy_version = ?, updated_at = ?"
                " WHERE id = ? AND tombstoned_at IS NULL",
                (score.total, band.value, score.policy_version, stamp, claim_id),
            )
        ]
        statements.extend((_COMPONENT_UPSERT_SQL, row) for row in rows)

        after: dict[str, object] = {
            "score": score.total,
            "band": band.value,
            "policy_version": score.policy_version,
        }
        if rows:
            # The values go into the audit entry too, so an explanation can be rebuilt from the log
            # alone -- which is what a provenance inspector reads once a claim has been re-scored.
            after["components"] = {str(row[1]): row[2] for row in rows}

        return self._apply(
            provenance_log.Mutation(
                entity_id=claim_id,
                action=ProvenanceAction.UPDATED,
                actor_kind=self.actor,
                after=after,
                reason=reason or f"scored {score.total} under policy v{score.policy_version}",
            ),
            tuple(statements),
            at=at,
        )

    def change_status(
        self,
        claim_id: str,
        status: ClaimStatus,
        *,
        reason: str,
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """Move a claim along its lifecycle. `PROVEN` is refused unless SPEC §5's gate passes."""
        row = self._live_row("claim", claim_id)
        if row is None:
            raise RecordNotFoundError(f"no live claim {claim_id} to change")

        previous = read_vocabulary(ClaimStatus, row["status"], "status", claim_id)
        if status is ClaimStatus.PROVEN:
            check = self.proof_check(claim_id)
            if not check.ok:
                raise ProofGateNotMetError(
                    f"claim {claim_id} cannot be marked PROVEN: " + "; ".join(check.failures()),
                    check.failures(),
                )

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=claim_id,
                action=ProvenanceAction.STATUS_CHANGED,
                actor_kind=self.actor,
                before={"status": previous.value},
                after={"status": status.value},
                reason=reason,
            ),
            (
                (
                    "UPDATE claim SET status = ?, updated_at = ?"
                    " WHERE id = ? AND tombstoned_at IS NULL",
                    (status.value, stamp, claim_id),
                ),
            ),
            at=at,
        )

    def reading(self, claim_id: str) -> ClaimReading | None:
        """One conclusion as a reader needs it: identity, verdict, score, and its policy stamp.

        None for an unknown or retired id. The band and the pack version travel with the score
        because SPEC §10 requires a stored conclusion to survive a later threshold change: a chain
        that re-derived the band from today's policy would rewrite history.
        """
        row = self._conn.execute(_CLAIM_READING_SQL, {"claim": claim_id}).fetchone()
        if row is None:
            return None
        identifier = str(row["id"])
        return ClaimReading(
            claim=Claim(
                id=identifier,
                claim_type=read_vocabulary(ClaimType, row["claim_type"], "claim_type", identifier),
                subject_person_id=str(row["subject_person_id"]),
                status=read_vocabulary(ClaimStatus, row["status"], "status", identifier),
                value=row["value"],
                event_date=row["event_date"],
                place_id=row["place_id"],
            ),
            score=None if row["score"] is None else int(str(row["score"])),
            band=(
                None
                if row["band"] is None
                else read_vocabulary(ConfidenceBand, row["band"], "band", identifier)
            ),
            policy_version=(
                None if row["policy_version"] is None else int(str(row["policy_version"]))
            ),
        )

    def components(self, claim_id: str) -> tuple[ComponentScore, ...]:
        """The stored parts of a score, each with the weight that was actually used (SPEC §10).

        Empty is a real answer, not a missing one: a claim can carry a total without an explanation,
        and the chain reports that as a gap rather than inventing the parts -- reconstructing a
        breakdown from a number is the v3 defect this project exists to remove.
        """
        return tuple(
            ComponentScore(
                component=read_vocabulary(ScoreComponent, row["component"], "component", claim_id),
                value=float(row["value"]),
                weight=int(row["weight"]),
            )
            for row in self._conn.execute(_COMPONENT_ROWS_SQL, {"claim": claim_id})
        )

    def proof_check(self, claim_id: str) -> ProofCheck:
        """Evaluate SPEC §5's gate from what is stored, never from caller-supplied numbers."""
        row = self._conn.execute(
            "SELECT score, band, subject_person_id FROM claim"
            " WHERE id = ? AND tombstoned_at IS NULL",
            (claim_id,),
        ).fetchone()
        if row is None:
            raise RecordNotFoundError(f"no live claim {claim_id} to assess")

        stored_band = row["band"]
        band = (
            None
            if stored_band is None
            else read_vocabulary(ConfidenceBand, stored_band, "band", claim_id)
        )
        supports = _scalar(self._conn, _LIVE_SUPPORT_COUNT_SQL, {"claim": claim_id})
        counts = self._conn.execute(
            _OPEN_CONFLICTS_SQL,
            {"claim": claim_id, "person": str(row["subject_person_id"])},
        ).fetchone()
        authority_params: dict[str, object] = {
            "claim": claim_id,
            **{f"tier{index}": tier for index, tier in enumerate(_AUTHORITY_TIERS)},
        }

        return ProofCheck(
            score=row["score"],
            band=band,
            source_count=_scalar(
                self._conn,
                """
                SELECT COUNT(DISTINCT e.source_id) AS n
                FROM claim_support cs JOIN evidence e ON e.id = cs.evidence_id
                WHERE cs.claim_id = :claim AND cs.removed_at IS NULL AND e.tombstoned_at IS NULL
                """,
                {"claim": claim_id},
            ),
            independent_source_count=_scalar(self._conn, _ROOT_ORIGINALS_SQL, {"claim": claim_id}),
            authority_backed_source_count=_scalar(
                self._conn, _AUTHORITY_BACKED_SOURCES_SQL, authority_params
            ),
            provenance_complete=(
                supports > 0 and _scalar(self._conn, _PROVENANCE_GAPS_SQL, {"claim": claim_id}) == 0
            ),
            unresolved_major_conflicts=int(counts["major"]),
            unresolved_minor_conflicts=int(counts["minor"]),
        )

    def conflict_counts(self, claim_id: str) -> ConflictCounts:
        """The contradiction picture of one claim, for scoring's `consistency` component.

        Read from storage rather than passed in, so a caller cannot score a claim as conflict-free
        by forgetting to look. SPEC §5's four states come out of this plus the policy table:
        majors open, minors open, resolved in favour, or nothing — and "nothing" is only true when
        the query says so.
        """
        row = self._conn.execute(
            "SELECT subject_person_id FROM claim WHERE id = ? AND tombstoned_at IS NULL",
            (claim_id,),
        ).fetchone()
        if row is None:
            raise RecordNotFoundError(f"no live claim {claim_id} to assess conflicts for")

        counts = self._conn.execute(
            _OPEN_CONFLICTS_SQL,
            {"claim": claim_id, "person": str(row["subject_person_id"])},
        ).fetchone()
        return ConflictCounts(
            unresolved_major=int(counts["major"]),
            unresolved_minor=int(counts["minor"]),
            resolved_in_favour=_scalar(self._conn, _RESOLVED_IN_FAVOUR_SQL, {"claim": claim_id})
            > 0,
        )

    def tombstone(
        self, claim_id: str, *, reason: str, at: datetime | None = None
    ) -> ProvenanceEvent:
        before = self.get(claim_id)
        if before is None:
            raise RecordNotFoundError(f"no live claim {claim_id} to retire")

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=claim_id,
                action=ProvenanceAction.TOMBSTONED,
                actor_kind=self.actor,
                before=before,
                reason=reason,
            ),
            (
                (
                    "UPDATE claim SET tombstoned_at = ? WHERE id = ? AND tombstoned_at IS NULL",
                    (stamp, claim_id),
                ),
            ),
            at=at,
        )

    def _require_live_evidence(self, evidence_id: str, *, claim_id: str) -> None:
        if not self._exists("evidence", evidence_id):
            raise UnsupportedClaimError(
                f"claim {claim_id} cannot cite evidence {evidence_id}: it does not exist or was "
                "retired, and a conclusion may rest on neither"
            )


# ------------------------------------------------------------------ media


class MediaRepository(_Writer):
    """Photographs, scans and PDFs. A remote row holds a URL and no hash until someone fetches it.

    ``sha256`` stays NULL for such a row (ADR-014): the column is a content address, and writing a
    placeholder into it would claim to identify bytes nobody has seen.
    """

    def create(
        self, media: MediaObject, *, reason: str = "", at: datetime | None = None
    ) -> ProvenanceEvent:
        _, stamp = _clock(at)
        captured = None if media.captured_at is None else to_db_datetime(media.captured_at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=media.id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after=media,
                reason=reason,
            ),
            (
                (
                    "INSERT INTO media_object (id, path, url, mime_type, sha256, captured_at,"
                    " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        media.id,
                        media.path,
                        media.url,
                        media.mime_type,
                        media.sha256,
                        captured,
                        stamp,
                    ),
                ),
            ),
            at=at,
        )

    def get(self, media_id: str) -> MediaObject | None:
        row = self._live_row("media_object", media_id)
        if row is None:
            return None
        captured = row["captured_at"]
        return MediaObject(
            id=str(row["id"]),
            mime_type=str(row["mime_type"]),
            path=row["path"],
            url=row["url"],
            sha256=row["sha256"],
            captured_at=None if captured is None else from_db_datetime(str(captured)),
        )

    def find_by_url(self, url: str) -> str | None:
        """The live object already pointing at this address, for a record with no producer id."""
        row = self._conn.execute(
            "SELECT id FROM media_object WHERE url = ? AND tombstoned_at IS NULL"
            " ORDER BY created_at, id LIMIT 1",
            (url,),
        ).fetchone()
        return None if row is None else str(row["id"])

    def find_by_sha256(self, sha256: str) -> str | None:
        """The live object already holding these bytes, however a copy was named."""
        row = self._conn.execute(
            "SELECT id FROM media_object WHERE sha256 = ? AND tombstoned_at IS NULL"
            " ORDER BY created_at, id LIMIT 1",
            (sha256,),
        ).fetchone()
        return None if row is None else str(row["id"])

    def attach_local(
        self,
        media_id: str,
        *,
        path: str,
        sha256: str,
        reason: str = "bytes captured into the local library",
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """Give a URL-only row the bytes ADR-014 promised at capture time — the row stays one row.

        A row that already carries a hash keeps it: a content address is never rewritten in place,
        because every earlier statement about those bytes relied on the hash it was told.
        """
        before = self.get(media_id)
        if before is None:
            raise RecordNotFoundError(f"no live media {media_id} to attach bytes to")
        if len(sha256) != 64:
            raise RepositoryError(
                "sha256 must be 64 hexadecimal characters; a truncated digest is not an address"
            )
        if before.sha256 is not None:
            raise RepositoryError(
                f"media {media_id} already holds a content address; merging two objects is a "
                "separate decision, not a side effect of capturing a file"
            )
        holder = self.find_by_sha256(sha256)
        if holder is not None and holder != media_id:
            raise RepositoryError(
                f"another media row ({holder}) already holds those exact bytes; "
                "one image is one object in this library"
            )
        after = replace(before, path=path, sha256=sha256)
        return self._apply(
            provenance_log.Mutation(
                entity_id=media_id,
                action=ProvenanceAction.UPDATED,
                actor_kind=self.actor,
                before=before,
                after=after,
                reason=reason,
            ),
            (
                (
                    "UPDATE media_object SET path = ?, sha256 = ?"
                    " WHERE id = ? AND tombstoned_at IS NULL",
                    (path, sha256, media_id),
                ),
            ),
            at=at,
        )


# ------------------------------------------------------------------ media association
#
# The GEDCOM said *whose* photograph each inline OBJE block was; only this table can keep that
# saying (ADR-015). Exactly one owner per link, one audit entry per write, and retirement is a
# tombstone like every other research record.


class MediaLinkRepository(_Writer):
    """Which person or conclusion a media object belongs to."""

    def ensure(
        self,
        media_id: str,
        *,
        person_id: str | None = None,
        claim_id: str | None = None,
        role: str,
        at: datetime | None = None,
    ) -> str | None:
        """Link the pair once; return the row id, or ``None`` when the live link already exists.

        Construction validates the shape (exactly one live owner, a role that says *how*) before
        any database touch, so a malformed request never reaches SQL and a repeated one writes
        nothing — which is what lets the importer re-link on every pass without duplicating.
        """
        link = MediaLink(
            id=new_id(IdPrefix.MEDIA_LINK),
            media_id=media_id,
            person_id=person_id,
            claim_id=claim_id,
            role=role,
        )
        self._require("media_object", link.media_id, why="a link needs a live media object")
        if link.person_id is not None:
            self._require("person", link.person_id, why="a link's owner must be a live person")
            owner_column, owner_id = "person_id", link.person_id
        else:
            assert link.claim_id is not None  # MediaLink guarantees exactly one owner
            self._require("claim", link.claim_id, why="a link's owner must be a live conclusion")
            owner_column, owner_id = "claim_id", link.claim_id

        existing = self._conn.execute(
            "SELECT id FROM media_link"
            " WHERE media_id = :media AND tombstoned_at IS NULL AND lower(role) = lower(:role)"
            " AND person_id IS :person AND claim_id IS :claim",
            {
                "media": link.media_id,
                "role": link.role,
                "person": link.person_id,
                "claim": link.claim_id,
            },
        ).fetchone()
        if existing is not None:
            return None

        _, stamp = _clock(at)
        self._apply(
            provenance_log.Mutation(
                entity_id=link.id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after=link,
                reason=f"media {link.media_id} associated with {owner_column} {owner_id}",
            ),
            (
                (
                    "INSERT INTO media_link (id, media_id, person_id, claim_id, role, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        link.id,
                        link.media_id,
                        link.person_id,
                        link.claim_id,
                        link.role,
                        stamp,
                    ),
                ),
            ),
            at=at,
        )
        return link.id

    def get(self, link_id: str) -> MediaLink | None:
        row = self._live_row("media_link", link_id)
        return None if row is None else self._entity(row)

    def for_person(self, person_id: str) -> tuple[MediaLink, ...]:
        """The live associations naming this person, in link order."""
        return self._rows("person_id", person_id)

    def for_claim(self, claim_id: str) -> tuple[MediaLink, ...]:
        """The live associations naming this conclusion (a marriage photograph, a burial card)."""
        return self._rows("claim_id", claim_id)

    def _rows(self, owner_column: str, owner_id: str) -> tuple[MediaLink, ...]:
        # owner_column is one of two literal names chosen above, never caller text.
        rows = self._conn.execute(
            f"SELECT * FROM media_link WHERE {owner_column} = ? AND tombstoned_at IS NULL"
            " ORDER BY created_at, id",
            (owner_id,),
        ).fetchall()
        return tuple(self._entity(row) for row in rows)

    def _entity(self, row: sqlite3.Row) -> MediaLink:
        return MediaLink(
            id=str(row["id"]),
            media_id=str(row["media_id"]),
            role=str(row["role"]),
            person_id=row["person_id"],
            claim_id=row["claim_id"],
        )

    def tombstone(
        self, link_id: str, *, reason: str, at: datetime | None = None
    ) -> ProvenanceEvent:
        """Detach: the row stays, the association stops standing."""
        before = self.get(link_id)
        if before is None:
            raise RecordNotFoundError(f"no live media link {link_id} to retire")

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=link_id,
                action=ProvenanceAction.TOMBSTONED,
                actor_kind=self.actor,
                before=before,
                reason=reason,
            ),
            (
                (
                    "UPDATE media_link SET tombstoned_at = ?"
                    " WHERE id = ? AND tombstoned_at IS NULL",
                    (stamp, link_id),
                ),
            ),
            at=at,
        )


# ------------------------------------------------------------------ place candidate


class TranscriptRepository(_Writer):
    """Transcription recorded for a media object (SPEC §5's last chain leg, Tasks 1.14, 1.19).

    One write, and it is narrow: `record` appends the segments a vision model produced for one
    page. That is not a second door into records — SPEC §6 rule 1 keeps machine output out of
    conclusions, and a transcript segment is not a conclusion. It is the leg the chain view already
    reads, and without it the chain would report a photograph with no transcription under it. There
    is no update, no delete and no way to attach a segment to anything other than the media it was
    read from.
    """

    #: Ids per statement, chunked for the same reason the support reads are (SPEC §13).
    _SEGMENT_CHUNK: Final[int] = 500

    def record(
        self,
        media_id: str,
        segments: Sequence[tuple[str, int]],
        *,
        model_id: str,
        prompt_hash: str,
        at: datetime | None = None,
    ) -> tuple[TranscriptSegment, ...]:
        """Append `(text, confidence 0..100)` pairs for one page, in reading order.

        Raises:
            RepositoryError: If there is nothing to record, a segment is blank, a confidence is
                outside 0..100, or the media object does not exist.
        """
        if not segments:
            raise RepositoryError(
                "a transcription with no segments recorded nothing; refuse the page instead"
            )
        for index, (text, confidence) in enumerate(segments, start=1):
            if not text.strip():
                raise RepositoryError(f"segment {index} is blank — nothing was read from it")
            if not 0 <= int(confidence) <= 100:
                raise RepositoryError(
                    f"segment {index} confidence {confidence} is outside 0..100; SPEC 5's bands "
                    "are percentages, not moods"
                )
        if not self._exists("media_object", media_id):
            raise RepositoryError(
                f"transcription cites media {media_id}, which is not in the library; a leg of the "
                "chain has to rest on a real page"
            )

        moment, stamp = _clock(at)
        recorded: list[TranscriptSegment] = []
        statements: list[tuple[str, tuple[object, ...]]] = []
        for text, confidence in segments:
            segment = TranscriptSegment(
                id=new_id(IdPrefix.TRANSCRIPT),
                media_id=media_id,
                text=text.strip(),
                confidence=int(confidence),
                model_id=model_id,
                prompt_hash=prompt_hash,
            )
            recorded.append(segment)
            statements.append(
                (
                    "INSERT INTO transcript_segment (id, media_id, text, confidence, model_id,"
                    " prompt_hash, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        segment.id,
                        media_id,
                        segment.text,
                        segment.confidence,
                        model_id,
                        prompt_hash,
                        stamp,
                    ),
                )
            )
        # One event per page, not per line: the audit trail says "this model transcribed this page
        # with this prompt", which is the reproducibility SPEC §6 rule 5 asks for. A row per
        # segment would bury the page under a dozen identical entries.
        self._apply(
            provenance_log.Mutation(
                entity_id=media_id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after={"segments": len(recorded), "model_id": model_id, "prompt_hash": prompt_hash},
                reason="vision model transcription",
            ),
            tuple(statements),
            at=moment,
        )
        return tuple(recorded)

    def for_ids(self, segment_ids: Sequence[str]) -> tuple[TranscriptSegment, ...]:
        """The recorded segments for these ids, oldest first.

        Unknown ids simply produce nothing: a chain reports an untranscribed page as a gap instead
        of claiming a segment that was never written (SPEC §4).
        """
        wanted = tuple(segment_ids)
        rows: list[sqlite3.Row] = []
        for start in range(0, len(wanted), self._SEGMENT_CHUNK):
            chunk = wanted[start : start + self._SEGMENT_CHUNK]
            placeholders = ", ".join("?" for _ in chunk)
            rows.extend(
                self._conn.execute(
                    f"SELECT * FROM transcript_segment WHERE id IN ({placeholders})"
                    " ORDER BY created_at, id",
                    chunk,
                )
            )
        return tuple(
            TranscriptSegment(
                id=str(row["id"]),
                media_id=str(row["media_id"]),
                text=str(row["text"]),
                confidence=int(str(row["confidence"])),
                model_id=row["model_id"],
                prompt_hash=row["prompt_hash"],
            )
            for row in rows
        )


class PlaceCandidateRepository(_Writer):
    """Raw place strings waiting for resolution (M3), keyed by the text as written.

    A candidate is a work item, not a conclusion: it is written in the caller's transaction and
    carries no audit entry of its own. The claims that named the place are the history.
    """

    def find(self, raw: str) -> str | None:
        """The candidate already recorded for this exact text, if any."""
        row = self._conn.execute(
            "SELECT id FROM place_candidate WHERE raw = ?", (raw.strip(),)
        ).fetchone()
        return None if row is None else str(row["id"])

    def ensure(self, raw: str, *, at: datetime | None = None) -> str:
        """Return the candidate for this exact text, creating it the first time it is seen."""
        text = raw.strip()
        if not text:
            raise RepositoryError("a place candidate needs the raw text it came from")
        existing = self.find(text)
        if existing is not None:
            return existing

        candidate_id = new_id(IdPrefix.PLACE_CANDIDATE)
        _, stamp = _clock(at)
        self._conn.execute(
            "INSERT INTO place_candidate (id, raw, created_at) VALUES (?, ?, ?)",
            (candidate_id, text, stamp),
        )
        return candidate_id


# ------------------------------------------------------------------ external ref


class ExternalRefRepository(_Writer):
    """Producer-side identity keys, the only thing a re-import may match on (mapping doc section 4).

    Scoped per provider because two producers may mint the same string, and a key is linked once:
    repointing it at another entity would make the identity ambiguous, so that is refused.
    """

    def find(self, provider_id: str, tag: str, value: str) -> str | None:
        row = self._conn.execute(
            "SELECT entity_id FROM external_ref WHERE provider_id = ? AND tag = ? AND value = ?",
            (provider_id, tag, value),
        ).fetchone()
        return None if row is None else str(row["entity_id"])

    def link(
        self,
        provider_id: str,
        tag: str,
        value: str,
        entity_id: str,
        *,
        at: datetime | None = None,
    ) -> ProvenanceEvent | None:
        """Point one key at one entity; re-linking the same pair writes nothing."""
        self._require("provider", provider_id, why="an identity key is scoped to its producer")
        existing = self.find(provider_id, tag, value)
        if existing == entity_id:
            return None
        if existing is not None:
            raise RepositoryError(
                f"{provider_id} already maps {tag} {value!r} to {existing}; refusing to repoint it "
                f"at {entity_id}, because one producer id cannot name two records"
            )

        return self._apply(
            provenance_log.Mutation(
                entity_id=entity_id,
                action=ProvenanceAction.UPDATED,
                actor_kind=self.actor,
                after={"external_ref": {"provider_id": provider_id, "tag": tag, "value": value}},
                reason=f"identity key {tag}",
            ),
            (
                (
                    "INSERT INTO external_ref (provider_id, tag, value, entity_id)"
                    " VALUES (?, ?, ?, ?)",
                    (provider_id, tag, value, entity_id),
                ),
            ),
            at=at,
        )


# ------------------------------------------------------------------ meta


class MetaRepository(_Writer):
    """Small bookkeeping values the dashboard reads, such as the last import summary.

    Not a research record: no audit entry, and overwriting a key is the intended behaviour.
    """

    def get(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    def set(self, key: str, value: str, *, at: datetime | None = None) -> None:
        if not key.strip():
            raise RepositoryError("a meta row needs a key; an unnamed value cannot be read back")
        _, stamp = _clock(at)
        self._conn.execute(
            "INSERT INTO meta (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT (key) DO UPDATE SET"
            " value = excluded.value, updated_at = excluded.updated_at",
            (key, value, stamp),
        )


# ------------------------------------------------------------------ contradiction

#: Which records a contradiction may be about, and where to check that one exists. This stays in
#: storage rather than `domain/enums.py` because it is not a vocabulary the domain reasons over: it
#: is the list of tables a conflict can attach to, which is exactly what the domain must not know.
#: An unlisted kind is refused rather than filed, because a disagreement stored against something
#: nobody queries will never block anything -- fail open, silently.
_CONTRADICTION_SUBJECT_TABLES: Final[Mapping[str, str]] = MappingProxyType(
    {"claim": "claim", "person": "person", "evidence": "evidence"}
)


class ProposalRepository(_Writer):
    """The review queue: machine suggestions that wait for a person (Task 1.12, SPEC §6 rule 1).

    A model may write here and nowhere else. `decide` refuses an AI actor outright — a model
    marking its own output accepted would put the queue's whole guarantee in the audit trail as
    a lie, and the log is where researchers check it.
    """

    def record(self, proposal: ProposedEvidence, *, at: datetime | None = None) -> ProvenanceEvent:
        """Place one suggestion in the queue as pending."""
        if proposal.status != ProposalStatus.PENDING:
            raise RepositoryError(
                f"a proposal enters the queue pending; {proposal.status} presupposes a decision "
                "that has not happened yet"
            )
        return self._apply(
            provenance_log.Mutation(
                entity_id=proposal.id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after=proposal,
                reason="machine suggestion awaiting review",
            ),
            (
                (
                    "INSERT INTO proposed_evidence (id, source_id, media_id,"
                    " transcript_segment_ids, page_number, claim_type, subject_person_id, value,"
                    " event_date, extracted_text, confidence, model_id, prompt_hash, status,"
                    " decided_at, decision_note, result_claim_id, created_at, updated_at,"
                    " tombstoned_at, batch_run_id, match_group_id, match_status, match_reason)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                    " ?)",
                    (
                        proposal.id,
                        proposal.source_id,
                        proposal.media_id,
                        to_json_tuple(proposal.transcript_segment_ids),
                        proposal.page_number,
                        proposal.claim_type,
                        proposal.subject_person_id,
                        proposal.value,
                        proposal.event_date,
                        proposal.extracted_text,
                        proposal.confidence,
                        proposal.model_id,
                        proposal.prompt_hash,
                        ProposalStatus.PENDING,
                        None,
                        None,
                        None,
                        to_db_datetime(proposal.created_at),
                        None,
                        None,
                        proposal.batch_run_id,
                        proposal.match_group_id,
                        proposal.match_status,
                        proposal.match_reason,
                    ),
                ),
            ),
            at=at,
        )

    def get(self, proposal_id: str) -> ProposedEvidence | None:
        row = self._conn.execute(
            "SELECT * FROM proposed_evidence WHERE id = ? AND tombstoned_at IS NULL",
            (proposal_id,),
        ).fetchone()
        return None if row is None else _row_to_proposal(row)

    def pending(self, *, person_id: str | None = None) -> tuple[ProposedEvidence, ...]:
        """Every undecided suggestion, oldest first — the queue a reviewer works through."""
        if person_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM proposed_evidence WHERE status = ? AND subject_person_id = ?"
                " AND tombstoned_at IS NULL ORDER BY created_at, id",
                (ProposalStatus.PENDING, person_id),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM proposed_evidence WHERE status = ? AND tombstoned_at IS NULL"
                " ORDER BY created_at, id",
                (ProposalStatus.PENDING,),
            ).fetchall()
        return tuple(_row_to_proposal(row) for row in rows)

    def pending_siblings(
        self, match_group_id: str, *, exclude_id: str | None = None
    ) -> tuple[ProposedEvidence, ...]:
        """Pending proposals in the same ambiguity group."""
        if not match_group_id:
            return ()
        rows = self._conn.execute(
            "SELECT * FROM proposed_evidence WHERE status = ? AND match_group_id = ?"
            " AND tombstoned_at IS NULL ORDER BY created_at, id",
            (ProposalStatus.PENDING, match_group_id),
        ).fetchall()
        result = tuple(_row_to_proposal(row) for row in rows)
        if exclude_id is None:
            return result
        return tuple(p for p in result if p.id != exclude_id)

    def decide(
        self,
        proposal_id: str,
        *,
        status: ProposalStatus,
        note: str,
        result_claim_id: str | None = None,
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """Record a human decision. A machine cannot make it (SPEC §6 rule 1)."""
        if self.actor is not ActorKind.USER:
            raise RepositoryError(
                f"only a user may decide a review-queue entry; an {self.actor} actor would let "
                "the model approve its own output"
            )
        if status == ProposalStatus.PENDING:
            raise RepositoryError("a decision cannot un-decide: use accept or reject")
        if status == ProposalStatus.ACCEPTED and result_claim_id is None:
            raise RepositoryError(
                "accepting a proposal means a conclusion was written; pass the claim id it created"
            )

        moment = at or utcnow()
        before = self.get(proposal_id)
        if before is None:
            raise RecordNotFoundError(f"no live proposal {proposal_id} to decide")
        if before.status != ProposalStatus.PENDING:
            raise RepositoryError(
                f"proposal {proposal_id} was already {before.status} at "
                f"{before.decided_at}; a decision is made once"
            )
        after = replace(
            before,
            status=status,
            decision_note=note,
            result_claim_id=result_claim_id,
            decided_at=moment,
        )
        return self._apply(
            provenance_log.Mutation(
                entity_id=proposal_id,
                action=ProvenanceAction.UPDATED,
                actor_kind=self.actor,
                before=before,
                after=after,
                reason=note,
            ),
            (
                (
                    "UPDATE proposed_evidence SET status = ?, decided_at = ?, decision_note = ?,"
                    " result_claim_id = ?, updated_at = ? WHERE id = ? AND status = ?",
                    (
                        status,
                        to_db_datetime(moment),
                        note,
                        result_claim_id,
                        to_db_datetime(moment),
                        proposal_id,
                        ProposalStatus.PENDING,
                    ),
                ),
            ),
            at=at,
        )


def _row_to_proposal(row: sqlite3.Row) -> ProposedEvidence:
    keys = set(row.keys())
    return ProposedEvidence(
        id=str(row["id"]),
        source_id=str(row["source_id"]),
        media_id=row["media_id"],
        transcript_segment_ids=json_tuple(str(row["transcript_segment_ids"])),
        page_number=row["page_number"],
        claim_type=str(row["claim_type"]),
        subject_person_id=str(row["subject_person_id"]),
        value=row["value"],
        event_date=row["event_date"],
        extracted_text=str(row["extracted_text"]),
        confidence=row["confidence"],
        model_id=str(row["model_id"]),
        prompt_hash=str(row["prompt_hash"]),
        status=read_vocabulary(ProposalStatus, row["status"], "status", str(row["id"])),
        decided_at=(
            None if row["decided_at"] is None else from_db_datetime(str(row["decided_at"]))
        ),
        decision_note=row["decision_note"],
        result_claim_id=row["result_claim_id"],
        created_at=from_db_datetime(str(row["created_at"])),
        batch_run_id=row["batch_run_id"] if "batch_run_id" in keys else None,
        match_group_id=row["match_group_id"] if "match_group_id" in keys else None,
        match_status=row["match_status"] if "match_status" in keys else None,
        match_reason=row["match_reason"] if "match_reason" in keys else None,
    )


class ContradictionRepository(_Writer):
    """Disagreements, filed with both sides and never deleted (SPEC §4, §12).

    Nothing wrote here until Task 1.3, which is how SPEC §5's `consistency` component ended up
    unreachable: every claim scored as conflict-free because a conflict could not exist to be read.
    """

    def record(
        self,
        contradiction: Contradiction,
        *,
        reason: str = "",
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """File a disagreement between two assertions, both of which survive.

        A new row is always open: closing one is :meth:`resolve`, which has to state the basis.
        Keeping those apart is what stops "recorded" and "settled" from being the same act, which in
        v3 meant a conflict could be closed by simply writing it down.

        Raises:
            DuplicateContradictionError: the same field on the same subject already carries an open
                disagreement between these two texts.
        """
        table = _CONTRADICTION_SUBJECT_TABLES.get(contradiction.subject_kind)
        if table is None:
            raise RepositoryError(
                f"{contradiction.id}: subject_kind {contradiction.subject_kind!r} is not one of "
                f"{', '.join(sorted(_CONTRADICTION_SUBJECT_TABLES))}; a conflict filed against "
                "nothing would never be found by the gate that has to block on it"
            )
        self._require(
            table, contradiction.subject_id, why="a conflict must attach to a live record"
        )

        for side in contradiction.sides:
            if side.evidence_id is not None:
                self._require(
                    "evidence",
                    side.evidence_id,
                    why="an alternative has to cite an extract that exists",
                )
            if side.claim_id is not None:
                self._require(
                    "claim",
                    side.claim_id,
                    why="an alternative has to cite a conclusion that exists",
                )

        duplicate = self._open_duplicate(contradiction)
        if duplicate is not None:
            raise DuplicateContradictionError(
                f"{duplicate} already records an open {contradiction.subject_kind} "
                f"{contradiction.subject_id} disagreement on {contradiction.field_name!r} between "
                "these same two assertions; resolve it rather than filing it twice"
            )

        _, stamp = _clock(at)
        insert_contradiction = (
            "INSERT INTO contradiction (id, subject_kind, subject_id, field_name, explanation,"
            " severity, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                contradiction.id,
                contradiction.subject_kind,
                contradiction.subject_id,
                contradiction.field_name,
                contradiction.explanation,
                contradiction.severity.value,
                stamp,
            ),
        )
        insert_sides = tuple(
            (
                "INSERT INTO contradiction_side (contradiction_id, side, assertion, evidence_id,"
                " claim_id) VALUES (?, ?, ?, ?, ?)",
                (
                    contradiction.id,
                    side.side,
                    side.assertion,
                    side.evidence_id,
                    side.claim_id,
                ),
            )
            for side in contradiction.sides
        )

        return self._apply(
            provenance_log.Mutation(
                entity_id=contradiction.id,
                action=ProvenanceAction.CREATED,
                actor_kind=self.actor,
                after=contradiction,
                reason=reason
                or f"{contradiction.severity.value} conflict on {contradiction.field_name}",
            ),
            (insert_contradiction, *insert_sides),
            at=at,
        )

    def resolve(
        self,
        contradiction_id: str,
        resolution: ContradictionResolution,
        *,
        reason: str,
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        """Close a disagreement and record on what basis. The row stays (SPEC §12).

        `reason` must say something, which is the one write in this module that insists: SPEC §5
        pays 0.7 of the consistency points for "resolved in this claim's favour", so an adjudication
        with no stated basis converts "we stopped looking" into evidence of rigour. Re-resolving is
        allowed -- researchers change their minds, and the audit trail carries both calls.
        """
        if not reason.strip():
            raise RepositoryError(
                f"{contradiction_id}: closing a disagreement has to state its basis; an empty "
                "reason would let a conflict be settled by exhaustion while scoring still reads "
                "the outcome as a finding"
            )

        row = self._live_row("contradiction", contradiction_id)
        if row is None:
            raise RecordNotFoundError(f"no live contradiction {contradiction_id} to resolve")

        if resolution.preferred_side is not None:
            winner = self._conn.execute(
                "SELECT claim_id, evidence_id FROM contradiction_side"
                " WHERE contradiction_id = ? AND side = ?",
                (contradiction_id, resolution.preferred_side),
            ).fetchone()
            if winner is None:
                raise RepositoryError(
                    f"{contradiction_id} has no side {resolution.preferred_side}; preferring a "
                    "side that was never recorded would credit a conclusion that did not compete"
                )
            if winner["claim_id"] is None and winner["evidence_id"] is None:
                raise RepositoryError(
                    f"side {resolution.preferred_side} of {contradiction_id} cites neither an "
                    "extract nor a conclusion, so resolving in its favour would favour nothing"
                )

        _, stamp = _clock(at)
        return self._apply(
            provenance_log.Mutation(
                entity_id=contradiction_id,
                action=ProvenanceAction.UPDATED,
                actor_kind=self.actor,
                before={
                    "outcome": row["resolution_outcome"],
                    "preferred_side": row["preferred_side"],
                },
                after={
                    "outcome": resolution.outcome.value,
                    "preferred_side": resolution.preferred_side,
                },
                reason=reason,
            ),
            (
                (
                    "UPDATE contradiction SET resolution_outcome = ?, preferred_side = ?,"
                    " resolved_at = ? WHERE id = ? AND tombstoned_at IS NULL",
                    (
                        resolution.outcome.value,
                        resolution.preferred_side,
                        stamp,
                        contradiction_id,
                    ),
                ),
            ),
            at=at,
        )

    def get(self, contradiction_id: str) -> Contradiction | None:
        """Read one disagreement back with both alternatives and its outcome."""
        row = self._live_row("contradiction", contradiction_id)
        if row is None:
            return None
        return self._entity(
            row,
            self._conn.execute(
                "SELECT side, assertion, evidence_id, claim_id FROM contradiction_side"
                " WHERE contradiction_id = ? ORDER BY side",
                (contradiction_id,),
            ).fetchall(),
        )

    def open_for(self, subject_id: str) -> tuple[Contradiction, ...]:
        """Every unresolved disagreement about one record -- the review queue's opening query."""
        rows = self._conn.execute(
            "SELECT * FROM contradiction WHERE subject_id = ? AND resolved_at IS NULL"
            " AND tombstoned_at IS NULL ORDER BY created_at, id",
            (subject_id,),
        ).fetchall()
        return self._with_sides(rows)

    def for_subject(self, subject_id: str) -> tuple[Contradiction, ...]:
        """Every disagreement about one record, open or settled (SPEC §12 keeps settled ones).

        `open_for` is the queue's view; a contradictions screen has to show what was decided too,
        or an adjudicated disagreement disappears from the corpus as though it never happened.
        """
        rows = self._conn.execute(
            "SELECT * FROM contradiction WHERE subject_id = ? AND tombstoned_at IS NULL"
            " ORDER BY created_at, id",
            (subject_id,),
        ).fetchall()
        return self._with_sides(rows)

    def live_all(self, *, open_only: bool = False) -> tuple[Contradiction, ...]:
        """The whole corpus's disagreements, oldest first -- the CLI's `gpro conflicts` view."""
        where = "tombstoned_at IS NULL"
        if open_only:
            where += " AND resolved_at IS NULL"
        rows = self._conn.execute(
            f"SELECT * FROM contradiction WHERE {where} ORDER BY created_at, id"
        ).fetchall()
        return self._with_sides(rows)

    def for_conclusion(self, claim_id: str, subject_person_id: str) -> tuple[Contradiction, ...]:
        """Every disagreement touching this conclusion or the person it is about, open or settled.

        The gate counts only the open ones (SPEC §5), but a chain that hides a settled conflict
        would tell a reader the disagreement never happened. SPEC §4 keeps both sides precisely so
        an adjudication stays readable after the conflict stops blocking proof.
        """
        rows = self._conn.execute(
            "SELECT * FROM contradiction WHERE subject_id IN (:claim, :person)"
            " AND tombstoned_at IS NULL ORDER BY created_at, id",
            {"claim": claim_id, "person": subject_person_id},
        ).fetchall()
        return self._with_sides(rows)

    def _with_sides(self, rows: Sequence[sqlite3.Row]) -> tuple[Contradiction, ...]:
        """Rebuild contradictions with their two alternatives, in one extra query per page."""
        if not rows:
            return ()
        placeholders = ", ".join("?" for _ in rows)
        sides_by_conflict: dict[str, list[sqlite3.Row]] = {}
        for side_row in self._conn.execute(
            f"SELECT contradiction_id, side, assertion, evidence_id, claim_id"
            f" FROM contradiction_side WHERE contradiction_id IN ({placeholders}) ORDER BY side",
            tuple(str(row["id"]) for row in rows),
        ):
            sides_by_conflict.setdefault(str(side_row["contradiction_id"]), []).append(side_row)
        return tuple(self._entity(row, sides_by_conflict.get(str(row["id"]), [])) for row in rows)

    def _open_duplicate(self, contradiction: Contradiction) -> str | None:
        """The id of an open conflict on the same field whose two texts are these two."""
        for existing in self.open_for(contradiction.subject_id):
            if (
                existing.field_name == contradiction.field_name
                and existing.subject_kind == contradiction.subject_kind
                and {side.assertion for side in existing.sides}
                == {side.assertion for side in contradiction.sides}
            ):
                return existing.id
        return None

    def _entity(self, row: sqlite3.Row, sides: Sequence[sqlite3.Row]) -> Contradiction:
        """Rebuild one contradiction from its row and its two alternatives."""
        outcome = row["resolution_outcome"]
        resolution = (
            None
            if outcome is None
            else ContradictionResolution(
                outcome=read_vocabulary(
                    ResolutionOutcome, outcome, "resolution_outcome", str(row["id"])
                ),
                preferred_side=(
                    None if row["preferred_side"] is None else int(row["preferred_side"])
                ),
            )
        )
        return Contradiction(
            id=str(row["id"]),
            subject_kind=str(row["subject_kind"]),
            subject_id=str(row["subject_id"]),
            field_name=str(row["field_name"]),
            explanation=str(row["explanation"]),
            sides=tuple(
                ContradictionSide(
                    side=int(side["side"]),
                    assertion=str(side["assertion"]),
                    evidence_id=side["evidence_id"],
                    claim_id=side["claim_id"],
                )
                for side in sides
            ),
            severity=read_vocabulary(ConflictSeverity, row["severity"], "severity", str(row["id"])),
            resolution=resolution,
        )

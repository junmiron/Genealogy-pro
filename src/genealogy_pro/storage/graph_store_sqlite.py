"""Recursive-CTE traversal over claims-as-edges (openspec/specs AD-2, Task 0.8).

The implementation of :class:`~genealogy_pro.domain.graph.GraphStore` for the system of record. Two
things are worth stating before the SQL, because they explain shapes in it that would otherwise look
like paranoia.

**Every walk is bounded twice.** `max_depth` bounds generations; the walk never steps onto a person
it has already reached at a shallower generation. The depth cap cannot save us from a cycle -- an
adoption loop repeats forever inside two generations -- so the recursion is keyed on *people*: a
conclusion is emitted only when its far end has not already been reached higher up the walk. A claim
corpus asserting that A descends from B and B from A is a mistake a researcher can make with two
GEDCOM imports; it must produce a short answer, not a hung application.

**Nothing here decides which claims count.** `statuses` arrives from the caller on every traversal.
Storage that quietly preferred `PROVEN` claims would hide competing hypotheses exactly when a
researcher most wants to see them, and storage that quietly included everything would draw a tree
out of rejected conclusions. Both are policy; the module boundary keeps policy out of
this module.

Reads only: writes go through :mod:`genealogy_pro.storage.repositories`, which is where SPEC §4's
rules bite and the audit trail is written. A traversal that could also write would be a second,
unguarded door into the same rows.

Requires a connection from :func:`genealogy_pro.storage.engine.connect` (it installs the `Row`
row-factory this module reads columns by name through).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    EvidenceType,
    LineageRole,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.graph import (
    MAX_TRAVERSAL_DEPTH,
    ClaimExplanation,
    GraphStore,
    LineageEdge,
    SupportedBy,
)
from genealogy_pro.storage.codec import json_tuple
from genealogy_pro.storage.repositories import RepositoryError, read_vocabulary

#: One row per person the walk reaches, and one conclusion per claim leaving a reached person.
#:
#: The recursion is keyed on *people*, not on paths: `frontier` holds a person at a generation, and
#: `UNION` (not `UNION ALL`) means a person reached by two routes is walked once per generation, not
#: once per route. The row count is therefore bounded by people times the depth ceiling, not by the
#: number of ways to cross a pedigree -- which is what makes SPEC §13's traversal target reachable
#: on a corpus with rival parent claims and collapsed branches.
#:
#: The status predicate answers three cases, not two. A claim whose status was requested draws the
#: tree; a claim whose status is known but not requested does not; and a claim holding a word that
#: is not in the vocabulary at all is pulled into the walk so the reader refuses it out loud.
#: Filtering that third case away with everything else would be fail-*open*: a conclusion mangled by
#: a bad restore would vanish from a family tree silently, when SPEC §4 says an unknown vocabulary
#: value must block rather than pass.
_LINEAGE_SQL_TEMPLATE: Final[str] = """
WITH RECURSIVE frontier(person_id, depth) AS (
    SELECT :person, 0
    UNION
    SELECT cr_target.person_id, frontier.depth + 1
      FROM frontier
      JOIN claim_role cr_origin
        ON cr_origin.role IN ({origin_roles}) AND cr_origin.person_id = frontier.person_id
      JOIN claim c
        ON c.id = cr_origin.claim_id AND c.tombstoned_at IS NULL
      JOIN claim_role cr_target
        ON cr_target.claim_id = c.id AND cr_target.role IN ({target_roles})
     WHERE frontier.depth < :max_depth
       AND cr_target.person_id <> cr_origin.person_id
       AND {status_filter}
),
generation AS (
    SELECT person_id, MIN(depth) AS depth
      FROM frontier
     GROUP BY person_id
)
SELECT cr_origin.person_id AS from_id,
       cr_target.person_id AS to_id,
       c.id AS claim_id,
       c.status AS status,
       c.score AS score,
       generation.depth + 1 AS depth,
       {parent_role_expr} AS role
  FROM generation
  JOIN claim_role cr_origin
    ON cr_origin.role IN ({origin_roles}) AND cr_origin.person_id = generation.person_id
  JOIN claim c
    ON c.id = cr_origin.claim_id AND c.tombstoned_at IS NULL
  JOIN claim_role cr_target
    ON cr_target.claim_id = c.id AND cr_target.role IN ({target_roles})
  JOIN generation target_generation
    ON target_generation.person_id = cr_target.person_id
 WHERE generation.depth < :max_depth
   AND cr_target.person_id <> cr_origin.person_id
   AND target_generation.depth >= generation.depth
   AND {status_filter}
"""

#: The claim row on its own: a conclusion with every link un-linked after retirement is still
#: explainable (as unsupported), so this cannot be derived from the supports query.
_EXPLAIN_CLAIM_SQL: Final[str] = """
SELECT id, claim_type, subject_person_id, status, score
  FROM claim
 WHERE id = :claim AND tombstoned_at IS NULL
"""

#: One conclusion and every chain behind it in a single round trip (SPEC §13).
#:
#: `UNION` rather than `UNION ALL`, deliberately: lineage that loops back on itself would spin the
#: recursion with UNION ALL, whereas deduplicating makes it terminate and simply yield no root --
#: which the reader below turns into an explicit refusal. A cycle in derivation is hand-made data
#: (the repository refuses to write one), but "hand-edited database" is a supported scenario here:
#: this is the module that has to survive restores of files nobody trusts.
#:
#: Retired sources and providers are still reported, because SPEC §5 counts witnesses over exactly
#: this set (`ClaimRepository.proof_check` applies no tombstone filter either) -- an explanation
#: that disagreed with the gate about what counts would be worse than showing a retired citation.
_EXPLAIN_SUPPORTS_SQL: Final[str] = """
WITH RECURSIVE upward(src, node) AS (
    SELECT e.source_id, e.source_id
      FROM claim_support cs
      JOIN evidence e ON e.id = cs.evidence_id AND e.tombstoned_at IS NULL
     WHERE cs.claim_id = :claim AND cs.removed_at IS NULL
    UNION
    SELECT upward.src, sd.original_source_id
      FROM upward
      JOIN source_derivation sd
        ON sd.derivative_source_id = upward.node AND sd.removed_at IS NULL
),
roots AS (
    SELECT DISTINCT u.src AS src, u.node AS root
      FROM upward u
     WHERE NOT EXISTS (
         SELECT 1 FROM source_derivation sd2
          WHERE sd2.derivative_source_id = u.node AND sd2.removed_at IS NULL
     )
),
root_sets AS (
    -- Ids are UUIDv7, so a comma cannot appear inside one and group_concat stays unambiguous.
    SELECT src, group_concat(DISTINCT root) AS root_ids
      FROM roots
     GROUP BY src
)
SELECT cs.evidence_id     AS evidence_id,
       e.evidence_type    AS evidence_type,
       e.extracted_text   AS extracted_text,
       e.confidence       AS confidence,
       e.segment_ids_json AS segment_ids_json,
       s.id               AS source_id,
       s.title            AS source_title,
       s.citation         AS citation,
       s.created_or_published AS record_date,
       s.repository_reference AS repository_reference,
       s.retrieved_at     AS retrieved_at,
       s.tier             AS tier,
       p.id               AS provider_id,
       p.name             AS provider_name,
       p.kind             AS provider_kind,
       rs.root_ids        AS root_ids,
       cs.quality         AS quality,
       cs.analysis_note   AS analysis_note
  FROM claim_support cs
  JOIN evidence e ON e.id = cs.evidence_id AND e.tombstoned_at IS NULL
  JOIN source   s ON s.id = e.source_id
  JOIN provider p ON p.id = s.provider_id
  LEFT JOIN root_sets rs ON rs.src = s.id
 WHERE cs.claim_id = :claim AND cs.removed_at IS NULL
 ORDER BY cs.created_at, cs.id
"""


@dataclass(frozen=True, slots=True)
class _Direction:
    """One way to read a parent-child claim as an edge.

    The same claim row yields both an ancestor edge and a descendant edge; only which role the
    frontier person plays changes. Keeping it in one place is what makes `parents_of` and
    `children_of` two calls rather than two queries that can drift apart.

    The parent end accepts every stated position -- plain `parent`, or `mother`/`father` when the
    record named them (HUSB/WIFE, ADR-012). The child end is always just a child: GEDCOM has no
    finer word for it, and inventing one would be a migration nobody asked for.
    """

    #: Roles the person we are standing on may hold inside the claim.
    origin_roles: tuple[LineageRole, ...]
    #: Roles of the people discovered by stepping through it.
    target_roles: tuple[LineageRole, ...]
    #: True when walking toward parents, i.e. `from_id` holds the child end of every edge.
    upward: bool

    @property
    def parent_role_expr(self) -> str:
        """Which join column carries the stated position of the parent end of each hop."""
        return "cr_target.role" if self.upward else "cr_origin.role"

    def edge(self, row: sqlite3.Row) -> LineageEdge:
        """Project a walk row onto :class:`LineageEdge`, orienting child and parent correctly."""
        claim_id = str(row["claim_id"])
        from_id = str(row["from_id"])
        to_id = str(row["to_id"])
        return LineageEdge(
            child_id=from_id if self.upward else to_id,
            parent_id=to_id if self.upward else from_id,
            claim_id=claim_id,
            role=read_vocabulary(LineageRole, row["role"], "role", claim_id),
            status=read_vocabulary(ClaimStatus, row["status"], "status", claim_id),
            score=None if row["score"] is None else int(str(row["score"])),
            depth=int(str(row["depth"])),
        )


#: Every word the lifecycle vocabulary currently accepts, bound into each walk so a word outside it
#: can be recognised as unknown instead of merely unmatched.
_KNOWN_STATUSES: Final[tuple[str, ...]] = tuple(str(status) for status in ClaimStatus)

#: Every position a record may state for the parent end of a lineage link (ADR-012).
_PARENT_ROLES: Final[tuple[LineageRole, ...]] = (
    LineageRole.PARENT,
    LineageRole.MOTHER,
    LineageRole.FATHER,
)

_UPWARD: Final[_Direction] = _Direction(
    origin_roles=(LineageRole.CHILD,), target_roles=_PARENT_ROLES, upward=True
)
_DOWNWARD: Final[_Direction] = _Direction(
    origin_roles=_PARENT_ROLES, target_roles=(LineageRole.CHILD,), upward=False
)


def _validate(statuses: Sequence[ClaimStatus], max_depth: int) -> None:
    """Reject a traversal request that cannot be answered honestly.

    An empty `statuses` is refused rather than treated as "no claim asserts anything": the two read
    differently to a researcher, and only one of them is ever meant.
    """
    if not statuses:
        raise ValueError(
            "statuses must contain at least one ClaimStatus; refusing to guess which conclusions "
            "draw this tree"
        )
    if not 1 <= max_depth <= MAX_TRAVERSAL_DEPTH:
        raise ValueError(f"max_depth must be between 1 and {MAX_TRAVERSAL_DEPTH}, got {max_depth}")


def _lineage_params(
    person_id: str, statuses: Sequence[ClaimStatus], direction: _Direction, max_depth: int
) -> dict[str, object]:
    params: dict[str, object] = {
        "person": person_id,
        "max_depth": max_depth,
    }
    for index, role in enumerate(direction.origin_roles):
        params[f"origin{index}"] = str(role)
    for index, role in enumerate(direction.target_roles):
        params[f"target{index}"] = str(role)
    for index, status in enumerate(statuses):
        params[f"status{index}"] = str(status)
    for index, known in enumerate(_KNOWN_STATUSES):
        params[f"known{index}"] = known
    return params


def _lineage_sql(direction: _Direction, status_count: int) -> str:
    requested = ", ".join(f":status{index}" for index in range(status_count))
    known = ", ".join(f":known{index}" for index in range(len(_KNOWN_STATUSES)))
    origin_roles = ", ".join(f":origin{index}" for index in range(len(direction.origin_roles)))
    target_roles = ", ".join(f":target{index}" for index in range(len(direction.target_roles)))
    # Unknown words are kept (and then refused by `read_vocabulary`); known-but-unrequested dropped.
    # When every known status is requested, the predicate is always true.
    if status_count == len(_KNOWN_STATUSES):
        status_filter = "1=1"
    else:
        status_filter = f"(c.status IN ({requested}) OR c.status NOT IN ({known}))"
    return _LINEAGE_SQL_TEMPLATE.format(
        origin_roles=origin_roles,
        target_roles=target_roles,
        parent_role_expr=direction.parent_role_expr,
        status_filter=status_filter,
    )


#: A walk that turns around: from one person, up to parents and down to children, in one query.
#:
#: A sibling is not an ancestor and not a descendant of the root -- it is reached by climbing to the
#: shared parent and coming back down. Two separate walks would answer one person page with two
#: round trips (SPEC §13 says one), so each hop orients itself inside the SQL: whichever end of the
#: claim the record calls the child is the child, whichever end it calls a parent is the parent.
#: `role` reports the stated position of that parent end, exactly as the directed walks do, so
#: projection still reads a stated `mother` rather than re-guessing one (ADR-012).
_RELATIVES_SQL_TEMPLATE: Final[str] = """
WITH RECURSIVE frontier(person_id, depth) AS (
    SELECT :person, 0
    UNION
    SELECT cr_target.person_id, frontier.depth + 1
      FROM frontier
      JOIN claim_role cr_origin ON cr_origin.person_id = frontier.person_id
      JOIN claim c
        ON c.id = cr_origin.claim_id AND c.tombstoned_at IS NULL
      JOIN claim_role cr_target
        ON cr_target.claim_id = c.id
       AND cr_target.person_id <> cr_origin.person_id
       AND ((cr_origin.role = :child_role AND cr_target.role IN ({parent_roles}))
            OR (cr_origin.role IN ({parent_roles}) AND cr_target.role = :child_role))
     WHERE frontier.depth < :max_depth
       AND {status_filter}
),
generation AS (
    SELECT person_id, MIN(depth) AS depth
      FROM frontier
     GROUP BY person_id
)
SELECT c.id AS claim_id,
       CASE WHEN cr_origin.role = :child_role
            THEN cr_origin.person_id ELSE cr_target.person_id END AS child_id,
       CASE WHEN cr_origin.role = :child_role
            THEN cr_target.person_id ELSE cr_origin.person_id END AS parent_id,
       c.status AS status,
       c.score AS score,
       generation.depth + 1 AS depth,
       CASE WHEN cr_origin.role = :child_role
            THEN cr_target.role ELSE cr_origin.role END AS role
  FROM generation
  JOIN claim_role cr_origin ON cr_origin.person_id = generation.person_id
  JOIN claim c
    ON c.id = cr_origin.claim_id AND c.tombstoned_at IS NULL
  JOIN claim_role cr_target
    ON cr_target.claim_id = c.id
   AND cr_target.person_id <> cr_origin.person_id
   AND ((cr_origin.role = :child_role AND cr_target.role IN ({parent_roles}))
        OR (cr_origin.role IN ({parent_roles}) AND cr_target.role = :child_role))
  JOIN generation target_generation
    ON target_generation.person_id = cr_target.person_id
 WHERE generation.depth < :max_depth
   AND cr_target.person_id <> cr_origin.person_id
   AND target_generation.depth >= generation.depth
   AND {status_filter}
 ORDER BY depth, claim_id, parent_id
"""


def _relatives_sql(status_count: int) -> str:
    """Bind the status list into the sideways walk, keeping unknown vocabulary words visible."""
    requested = ", ".join(f":status{index}" for index in range(status_count))
    known = ", ".join(f":known{index}" for index in range(len(_KNOWN_STATUSES)))
    parents = ", ".join(f":parent{index}" for index in range(len(_PARENT_ROLES)))
    if status_count == len(_KNOWN_STATUSES):
        status_filter = "1=1"
    else:
        status_filter = f"(c.status IN ({requested}) OR c.status NOT IN ({known}))"
    return _RELATIVES_SQL_TEMPLATE.format(
        parent_roles=parents,
        status_filter=status_filter,
    )


def _relatives_params(
    person_id: str, statuses: Sequence[ClaimStatus], max_depth: int
) -> dict[str, object]:
    params: dict[str, object] = {
        "person": person_id,
        "max_depth": max_depth,
        "child_role": str(LineageRole.CHILD),
    }
    for index, role in enumerate(_PARENT_ROLES):
        params[f"parent{index}"] = str(role)
    for index, status in enumerate(statuses):
        params[f"status{index}"] = str(status)
    for index, known in enumerate(_KNOWN_STATUSES):
        params[f"known{index}"] = known
    return params


class SqliteGraphStore(GraphStore):
    """Read-only traversal and explainability over the SQLite system of record."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    # ------------------------------------------------------------------ lineage

    def _walk(
        self, person_id: str, statuses: tuple[ClaimStatus, ...], direction: _Direction, depth: int
    ) -> tuple[LineageEdge, ...]:
        rows = self._conn.execute(
            _lineage_sql(direction, len(statuses)),
            _lineage_params(person_id, statuses, direction, depth),
        ).fetchall()
        edges = [direction.edge(row) for row in rows]
        edges.sort(key=lambda e: (e.depth, e.claim_id, e.child_id, e.parent_id))
        return tuple(edges)

    def ancestors(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...], max_depth: int
    ) -> tuple[LineageEdge, ...]:
        _validate(statuses, max_depth)
        return self._walk(person_id, statuses, _UPWARD, max_depth)

    def descendants(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...], max_depth: int
    ) -> tuple[LineageEdge, ...]:
        _validate(statuses, max_depth)
        return self._walk(person_id, statuses, _DOWNWARD, max_depth)

    def relatives(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...], max_depth: int
    ) -> tuple[LineageEdge, ...]:
        _validate(statuses, max_depth)
        rows = self._conn.execute(
            _relatives_sql(len(statuses)),
            _relatives_params(person_id, statuses, max_depth),
        ).fetchall()
        return tuple(
            LineageEdge(
                child_id=str(row["child_id"]),
                parent_id=str(row["parent_id"]),
                claim_id=str(row["claim_id"]),
                role=read_vocabulary(LineageRole, row["role"], "role", str(row["claim_id"])),
                status=read_vocabulary(ClaimStatus, row["status"], "status", str(row["claim_id"])),
                score=None if row["score"] is None else int(str(row["score"])),
                depth=int(str(row["depth"])),
            )
            for row in rows
        )

    def parents_of(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...]
    ) -> tuple[LineageEdge, ...]:
        return self.ancestors(person_id, statuses=statuses, max_depth=1)

    def children_of(
        self, person_id: str, *, statuses: tuple[ClaimStatus, ...]
    ) -> tuple[LineageEdge, ...]:
        return self.descendants(person_id, statuses=statuses, max_depth=1)

    # ------------------------------------------------------------------ explanation

    def explain_claim(self, claim_id: str) -> ClaimExplanation | None:
        """The whole provenance path for one conclusion: support, extract, source, provider, root.

        None for an unknown or retired id, matching every other read in this package. A live claim
        with no support comes back with an empty `supported_by`: unreachable through the
        repositories, reachable through a hand-edited restore, reported truthfully either way.
        """
        row = self._conn.execute(_EXPLAIN_CLAIM_SQL, {"claim": claim_id}).fetchone()
        if row is None:
            return None
        identifier = str(row["id"])
        supports = tuple(
            self._supported_by(identifier, support_row)
            for support_row in self._conn.execute(
                _EXPLAIN_SUPPORTS_SQL, {"claim": claim_id}
            ).fetchall()
        )
        return ClaimExplanation(
            claim_id=identifier,
            claim_type=read_vocabulary(ClaimType, row["claim_type"], "claim_type", identifier),
            subject_person_id=str(row["subject_person_id"]),
            status=read_vocabulary(ClaimStatus, row["status"], "status", identifier),
            score=None if row["score"] is None else int(str(row["score"])),
            supported_by=supports,
        )

    def _supported_by(self, claim_id: str, row: sqlite3.Row) -> SupportedBy:
        evidence_id = str(row["evidence_id"])
        source_id = str(row["source_id"])
        return SupportedBy(
            claim_id=claim_id,
            evidence_id=evidence_id,
            evidence_type=read_vocabulary(
                EvidenceType, row["evidence_type"], "evidence_type", evidence_id
            ),
            extracted_text=str(row["extracted_text"]),
            confidence=None if row["confidence"] is None else int(str(row["confidence"])),
            transcript_segment_ids=json_tuple(str(row["segment_ids_json"])),
            source_id=source_id,
            source_title=str(row["source_title"]),
            citation=str(row["citation"]),
            record_date=row["record_date"],
            repository_reference=row["repository_reference"],
            retrieved_at=str(row["retrieved_at"]),
            tier=read_vocabulary(SourceTier, row["tier"], "tier", source_id),
            provider_id=str(row["provider_id"]),
            provider_name=str(row["provider_name"]),
            provider_kind=read_vocabulary(
                ProviderKind, row["provider_kind"], "kind", str(row["provider_id"])
            ),
            root_original_ids=_root_ids(row["root_ids"], source_id=source_id, claim_id=claim_id),
            quality=None if row["quality"] is None else int(str(row["quality"])),
            analysis_note=str(row["analysis_note"]),
        )


def _root_ids(raw: object, *, source_id: str, claim_id: str) -> tuple[str, ...]:
    """Split the aggregated root originals for one source.

    Sorted so two runs over the same database produce byte-identical explanations: `group_concat`
    makes no promise about order, and an explanation that cannot be reproduced is not evidence.
    """
    if raw is None or not str(raw):
        raise RepositoryError(
            f"claim {claim_id}: source {source_id} has no resolvable root original; its derivation "
            "lineage loops back on itself, so independence cannot be counted for it"
        )
    return tuple(sorted(str(raw).split(",")))

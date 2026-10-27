"""Full-text search over people, their alternate names, sources and evidence (SPEC §9).

The indexes are built by migrations `0003` and `0006` and maintained by triggers; this module only
asks them questions. Three decisions shape every function here.

**User text is never a query language.** FTS5's `MATCH` operand has its own syntax, so a researcher
typing `Seoane OR`, `-foo`, `(unbalanced` or a stray `"` would otherwise get an SQLite syntax error
surfaced in a search box -- and worse, `content:person` or `NEAR(a b)` would silently mean something
they never intended. Every term becomes a quoted phrase with inner quotes doubled, so it can only
ever match text. That quoting is also what makes prefix matching safe (`"seoan"*`).

**Liveness is decided in one place.** Retired rows stay indexed (tombstoning is an UPDATE, and the
trigger re-indexes rather than deletes), so whether a hit counts as live comes from the join back to
the content row -- never from a second copy of that fact inside the index.

**Ranking is SQLite's, not ours.** `bm25()` orders results; smaller means a better match, which is
SQLite's convention and is kept rather than negated so a number here can be compared with one in a
query console. Tuning weights waits for real queries against a real corpus: guessing them now would
be a policy nobody measured (SPEC §5).

Reads only -- writes go through the repositories, and the triggers keep the index honest regardless.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

#: Markers around a matched term inside a snippet. Control characters, because they cannot appear in
#: transcribed parish text or a citation, so the UI swaps them for markup rather than parsing it.
MATCH_OPEN: Final[str] = "\x02"
MATCH_CLOSE: Final[str] = "\x03"

#: Default cap on any one result list. A search that returns 40,000 rows is not a result set; the UI
#: narrows the query, and `limit` exists for exports that know their size.
DEFAULT_LIMIT: Final[int] = 50


@dataclass(frozen=True, slots=True)
class Snippet:
    """One indexed field in which something matched, with hits wrapped in the markers above."""

    field: str
    text: str


@dataclass(frozen=True, slots=True)
class PersonHit:
    person_id: str
    normalized_name: str
    given_name: str | None
    surname: str | None
    retired: bool
    rank: float
    snippets: tuple[Snippet, ...]


@dataclass(frozen=True, slots=True)
class NameVariantHit:
    """A person found under a name their own row does not carry (SPEC §4).

    A Galician woman is indexed under her paternal and her married surname in different records, so
    a search for the married form has to reach the person whose `person` row holds the other one.
    Kept as its own kind rather than merged into :class:`PersonHit` because the matched text is a
    different fact: the person's row does not say "López", a variant row does.
    """

    person_id: str
    variant_name: str
    kind: str | None
    retired: bool
    rank: float
    snippets: tuple[Snippet, ...]


@dataclass(frozen=True, slots=True)
class SourceHit:
    source_id: str
    provider_id: str
    title: str
    citation: str
    tier: int
    retired: bool
    rank: float
    snippets: tuple[Snippet, ...]


@dataclass(frozen=True, slots=True)
class EvidenceHit:
    evidence_id: str
    source_id: str
    evidence_type: str
    extracted_text: str
    confidence: int | None
    retired: bool
    rank: float
    snippets: tuple[Snippet, ...]


@dataclass(frozen=True, slots=True)
class SearchResults:
    """Everything one query found, kept apart by kind so a UI can group without re-sorting."""

    people: tuple[PersonHit, ...] = ()
    name_variants: tuple[NameVariantHit, ...] = ()
    sources: tuple[SourceHit, ...] = ()
    evidence: tuple[EvidenceHit, ...] = ()

    @property
    def total(self) -> int:
        return len(self.people) + len(self.name_variants) + len(self.sources) + len(self.evidence)


# ------------------------------------------------------------------ query building


def _quoted(term: str) -> str:
    """One term as a phrase literal, so it can only match text and never an operator."""
    return '"' + term.replace('"', '""') + '"'


def build_match_expression(query: str, *, match_all: bool = True) -> str | None:
    """Turn what the researcher typed into an FTS5 expression, or None if there is nothing to find.

    Each whitespace-separated term becomes a quoted phrase with prefix matching, so `seoan` finds
    Seoane and `Nunez` finds Núñez (the tokenizer folds accents on both sides). Terms are ANDed by
    default -- typing more narrows the search, which is what a researcher expects -- or ORed when
    `match_all` is False, for the "any of these surnames" question.

    None means an empty or whitespace-only query. Returning everything instead would answer a blank
    box with the whole tree, and a researcher cannot tell that apart from a real result set.
    """
    terms = [term for term in query.split() if term]
    if not terms:
        return None
    joined = " OR " if not match_all else " "
    return joined.join(f"{_quoted(term)}*" for term in terms)


# ------------------------------------------------------------------ shared SQL plumbing

#: Shared ordering. `rank` alone leaves ties, and a tie means an arbitrary order that changes
#: between runs -- so every query breaks them by record id (SPEC §11: reproducible reads).
_SELECT_TAIL: Final[str] = """
 ORDER BY rank, {tie_break}
 LIMIT :limit
"""


def _live_clause(include_retired: bool, alias: str) -> str:
    """The liveness filter for one table's alias -- empty string means show retired rows too."""
    return "" if include_retired else f"AND {alias}.tombstoned_at IS NULL\n"


def _snippets(row: sqlite3.Row, fields: Sequence[str]) -> tuple[Snippet, ...]:
    """Keep only the fields that actually matched.

    A field whose highlighted text carries no marker had nothing to show; returning it would fill an
    evidence panel with unmarked text that looks like a match and is not one.
    """
    found: list[Snippet] = []
    for field in fields:
        text = str(row[f"hl_{field}"])
        if MATCH_OPEN in text:
            found.append(Snippet(field=field, text=text))
    return tuple(found)


# ------------------------------------------------------------------ people

_PERSON_SQL_TEMPLATE: Final[str] = """
SELECT p.id                    AS id,
       p.normalized_name       AS normalized_name,
       p.given_name            AS given_name,
       p.surname               AS surname,
       p.tombstoned_at         AS tombstoned_at,
       bm25(person_fts)        AS rank,
       highlight(person_fts, 0, :open, :close) AS hl_normalized_name,
       highlight(person_fts, 1, :open, :close) AS hl_given_name,
       highlight(person_fts, 2, :open, :close) AS hl_surname
  FROM person_fts
  JOIN person p ON p.rowid = person_fts.rowid
 WHERE person_fts MATCH :query
{live}""" + _SELECT_TAIL.format(tie_break="p.id")

_PERSON_FIELDS: Final[tuple[str, ...]] = ("normalized_name", "given_name", "surname")


def search_people(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = DEFAULT_LIMIT,
    include_retired: bool = False,
    match_all: bool = True,
) -> tuple[PersonHit, ...]:
    """People whose indexed name text matches `query`, best match first."""
    rows = _fetch(
        conn,
        _PERSON_SQL_TEMPLATE.format(live=_live_clause(include_retired, "p")),
        query,
        limit=limit,
        match_all=match_all,
    )
    return tuple(
        PersonHit(
            person_id=str(row["id"]),
            normalized_name=str(row["normalized_name"]),
            given_name=None if row["given_name"] is None else str(row["given_name"]),
            surname=None if row["surname"] is None else str(row["surname"]),
            retired=row["tombstoned_at"] is not None,
            rank=float(str(row["rank"])),
            snippets=_snippets(row, _PERSON_FIELDS),
        )
        for row in rows
    )


# ------------------------------------------------------------------ alternate names

_NAME_VARIANT_SQL_TEMPLATE: Final[str] = """
SELECT nv.person_id            AS person_id,
       nv.variant_name         AS variant_name,
       nv.kind                 AS kind,
       nv.tombstoned_at        AS variant_tombstoned_at,
       p.tombstoned_at         AS person_tombstoned_at,
       bm25(name_variant_fts)  AS rank,
       highlight(name_variant_fts, 0, :open, :close) AS hl_variant_name
  FROM name_variant_fts
  JOIN name_variant nv ON nv.rowid = name_variant_fts.rowid
  JOIN person p ON p.id = nv.person_id
 WHERE name_variant_fts MATCH :query
 {live}""" + _SELECT_TAIL.format(tie_break="nv.person_id, nv.variant_name")

_NAME_VARIANT_FIELDS: Final[tuple[str, ...]] = ("variant_name",)


def search_name_variants(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = DEFAULT_LIMIT,
    include_retired: bool = False,
    match_all: bool = True,
) -> tuple[NameVariantHit, ...]:
    """People reachable under a recorded alternate name -- the married-surname search.

    A hit is retired when either the variant or the person it belongs to is retired: a person who
    was retired is not found by accident through a name row somebody forgot to retire with them.
    """
    rows = _fetch(
        conn,
        _NAME_VARIANT_SQL_TEMPLATE.format(
            live=_live_clause(include_retired, "nv") + _live_clause(include_retired, "p")
        ),
        query,
        limit=limit,
        match_all=match_all,
    )
    return tuple(
        NameVariantHit(
            person_id=str(row["person_id"]),
            variant_name=str(row["variant_name"]),
            kind=None if row["kind"] is None else str(row["kind"]),
            retired=(
                row["variant_tombstoned_at"] is not None or row["person_tombstoned_at"] is not None
            ),
            rank=float(str(row["rank"])),
            snippets=_snippets(row, _NAME_VARIANT_FIELDS),
        )
        for row in rows
    )


# ------------------------------------------------------------------ sources

_SOURCE_SQL_TEMPLATE: Final[str] = """
SELECT s.id                   AS id,
       s.provider_id          AS provider_id,
       s.title                AS title,
       s.citation             AS citation,
       s.tier                 AS tier,
       s.tombstoned_at        AS tombstoned_at,
       bm25(source_fts)       AS rank,
       highlight(source_fts, 0, :open, :close) AS hl_title,
       highlight(source_fts, 1, :open, :close) AS hl_citation
  FROM source_fts
  JOIN source s ON s.rowid = source_fts.rowid
 WHERE source_fts MATCH :query
{live}""" + _SELECT_TAIL.format(tie_break="s.id")

_SOURCE_FIELDS: Final[tuple[str, ...]] = ("title", "citation")


def search_sources(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = DEFAULT_LIMIT,
    include_retired: bool = False,
    match_all: bool = True,
) -> tuple[SourceHit, ...]:
    """Sources whose title or citation matches `query`, best match first."""
    rows = _fetch(
        conn,
        _SOURCE_SQL_TEMPLATE.format(live=_live_clause(include_retired, "s")),
        query,
        limit=limit,
        match_all=match_all,
    )
    return tuple(
        SourceHit(
            source_id=str(row["id"]),
            provider_id=str(row["provider_id"]),
            title=str(row["title"]),
            citation=str(row["citation"]),
            tier=int(str(row["tier"])),
            retired=row["tombstoned_at"] is not None,
            rank=float(str(row["rank"])),
            snippets=_snippets(row, _SOURCE_FIELDS),
        )
        for row in rows
    )


# ------------------------------------------------------------------ evidence

_EVIDENCE_SQL_TEMPLATE: Final[str] = """
SELECT e.id                       AS id,
       e.source_id                AS source_id,
       e.evidence_type            AS evidence_type,
       e.extracted_text           AS extracted_text,
       e.confidence               AS confidence,
       e.tombstoned_at            AS tombstoned_at,
       bm25(evidence_fts)         AS rank,
       highlight(evidence_fts, 0, :open, :close) AS hl_extracted_text
  FROM evidence_fts
  JOIN evidence e ON e.rowid = evidence_fts.rowid
 WHERE evidence_fts MATCH :query
{live}""" + _SELECT_TAIL.format(tie_break="e.id")

_EVIDENCE_FIELDS: Final[tuple[str, ...]] = ("extracted_text",)


def search_evidence(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = DEFAULT_LIMIT,
    include_retired: bool = False,
    match_all: bool = True,
) -> tuple[EvidenceHit, ...]:
    """Extracted quotations matching `query` -- the phrase from one record found in another."""
    rows = _fetch(
        conn,
        _EVIDENCE_SQL_TEMPLATE.format(live=_live_clause(include_retired, "e")),
        query,
        limit=limit,
        match_all=match_all,
    )
    return tuple(
        EvidenceHit(
            evidence_id=str(row["id"]),
            source_id=str(row["source_id"]),
            evidence_type=str(row["evidence_type"]),
            extracted_text=str(row["extracted_text"]),
            confidence=None if row["confidence"] is None else int(str(row["confidence"])),
            retired=row["tombstoned_at"] is not None,
            rank=float(str(row["rank"])),
            snippets=_snippets(row, _EVIDENCE_FIELDS),
        )
        for row in rows
    )


def _fetch(
    conn: sqlite3.Connection,
    sql: str,
    query: str,
    *,
    limit: int,
    match_all: bool,
) -> list[sqlite3.Row]:
    """Run one prepared search statement, or return nothing when the query has no terms in it."""
    expression = build_match_expression(query, match_all=match_all)
    if expression is None:
        return []
    params = {
        "query": expression,
        "limit": max(1, limit),
        "open": MATCH_OPEN,
        "close": MATCH_CLOSE,
    }
    return list(conn.execute(sql, params))


# ------------------------------------------------------------------ the one search box


def search_all(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = DEFAULT_LIMIT,
    include_retired: bool = False,
    match_all: bool = True,
) -> SearchResults:
    """One query across all four indexed surfaces -- the application's global search box."""
    return SearchResults(
        people=search_people(
            conn, query, limit=limit, include_retired=include_retired, match_all=match_all
        ),
        name_variants=search_name_variants(
            conn, query, limit=limit, include_retired=include_retired, match_all=match_all
        ),
        sources=search_sources(
            conn, query, limit=limit, include_retired=include_retired, match_all=match_all
        ),
        evidence=search_evidence(
            conn, query, limit=limit, include_retired=include_retired, match_all=match_all
        ),
    )


# ------------------------------------------------------------------ repair

#: The four indexes, in the order their content tables appear in the schema.
_INDEXED_TABLES: Final[tuple[str, ...]] = (
    "person_fts",
    "name_variant_fts",
    "source_fts",
    "evidence_fts",
)


def rebuild_search_index(conn: sqlite3.Connection) -> tuple[str, ...]:
    """Rebuild every search index from the records it indexes.

    The index is derived data, so this is always safe and never loses anything: the rows are the
    source of truth. It is also cheap -- a personal tree rebuilds in milliseconds -- which is why
    it, rather than a check, is what this module offers.

    **There is deliberately no "is the index current?" function here.** Both candidates were tried
    against SQLite 3.49 and both lie for an external-content index:

    * `COUNT(*)` on the FTS table answers from the content table, so it reports a missing row as
      present -- a stale index looks perfectly healthy.
    * `'integrity-check'` passes both on an index whose rows were never added and on one whose
      content was changed behind its back.

    A check that always says "fine" is worse than none: it buys trust the index has not earned.
    Triggers keep the index in step; this function is the answer when that is doubted -- after a
    restore, after hand-edits to the schema, or whenever results look wrong.
    """
    for name in _INDEXED_TABLES:
        conn.execute(f"INSERT INTO {name} ({name}) VALUES ('rebuild')")
    return _INDEXED_TABLES

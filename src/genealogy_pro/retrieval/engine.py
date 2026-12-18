"""Hybrid lexical + vector retrieval (M4; ADR-034).

Two halves under one ranking. The lexical half is exact and free: the FTS5 indexes the schema
already maintains over titles, citations and quotations, scored with bm25. The vector half catches
the paraphrase — "baptism" finding a record that says only "christened" — and costs a 384-dim model
loaded on CPU. Neither is trusted alone, so the final score is the weighted sum (ADR-034).

Three properties this module owns and cannot push onto its callers:

* **The package fits the model.** Evidence is packed until the loaded model's context would be
  exceeded, never until an arbitrary item count is reached, and the budget travels with the items so
  "three records" is never read as "all the records".
* **A cut is disclosed.** Whatever the budget dropped is reported as ``omitted_evidence``: a silent
  truncation reads like completeness.
* **No evidence answers in its own voice.** Below the score floor, or with too few items to say
  anything, the result carries a refusal reason instead of an empty list a UI could render as a
  finding (SPEC §6 rule 1).
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np

from genealogy_pro.ai.strata import preflight
from genealogy_pro.storage.engine import connect

from .embedding_store import EmbeddingStore

#: Weight for the lexical component in the final score (ADR-034).
W_LEXICAL: Final[float] = 0.4

#: Weight for the vector component in the final score (ADR-034).
W_VECTOR: Final[float] = 0.6

#: Minimum hybrid score for an item to count as a match at all. Because every lexical match keeps
#: ``MATCH_FLOOR`` of its weight, this gate in practice decides how close a *vector-only* neighbour
#: has to be before it joins the answer: a record sharing a word with the question is a match
#: whatever the corpus size does to bm25, and a record sharing only a vague similarity is not.
MIN_SCORE: Final[float] = 0.2

#: The share of the lexical weight any matching row keeps, however rare the matched word is in this
#: corpus. See :func:`_bm25_scores`.
MATCH_FLOOR: Final[float] = 0.5

#: Fewer items than this is a lead, not an answer, and leads are not what this returns.
MIN_EVIDENCE: Final[int] = 3

#: Rough token estimate: 1 token ≈ 4 characters (ADR-034's open item, to be measured).
TOKEN_CHARS: Final[float] = 4.0

#: Budget used when no model is configured or the probe said nothing about context length.
DEFAULT_TOKEN_BUDGET: Final[int] = 2000

#: A question becomes at most this many FTS terms. Past a dozen the extra words are the researcher
#: explaining themselves rather than narrowing the search, and they only widen recall.
MAX_QUERY_TERMS: Final[int] = 12

#: One word of the question. Digits stay: a year is the most useful term a question can carry.
_WORD: Final[re.Pattern[str]] = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    """One result: either a source (a document) or an evidence extract (a quotation).

    No vector rides along. The caller scored against the stored row already, and a numpy array in
    the payload the API serialises is a field nobody can send and a value no test can compare.
    """

    id: str
    kind: str  # "source" or "evidence"
    title: str | None = None
    citation: str | None = None
    text: str = ""
    score: float = 0.0


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    """The package handed to callers (API, CLI, UI): items, budget, disclosure, refusal."""

    items: tuple[EvidenceItem, ...]
    token_count: int
    budget: int
    omitted_evidence: dict[str, int | str | None] = field(
        default_factory=lambda: {"count": 0, "reason": None}
    )
    refusal_reason: str | None = None


def get_token_budget(base_url: str | None = None) -> int:
    """The context length of the loaded model, in tokens.

    Read from the server's own report rather than guessed: a package sized for the wrong window is
    either a truncated answer or a rejected request, and the researcher cannot tell which one they
    got. No model configured, or a probe that says nothing, means the conservative default.
    """
    if not base_url:
        return DEFAULT_TOKEN_BUDGET
    try:
        report = preflight(base_url)
    except Exception:
        return DEFAULT_TOKEN_BUDGET
    for model in report.models:
        if model.context_length:
            return model.context_length
    return DEFAULT_TOKEN_BUDGET


def fts_query(query: str) -> str:
    """Turn a sentence into a safe FTS5 MATCH expression.

    Every word is quoted, so a stray double quote, a hyphen in a place name or the word ``NEAR``
    cannot turn the researcher's question into a syntax error. Words are OR-joined: a research
    question rarely has all of its words inside one record, and bm25 already ranks a record matching
    the rare words above one matching only the common ones.
    """
    terms: list[str] = []
    for word in _WORD.findall(query):
        escaped = word.replace('"', '""')
        term = f'"{escaped}"'
        if term not in terms:
            terms.append(term)
        if len(terms) >= MAX_QUERY_TERMS:
            break
    return " OR ".join(terms)


def _bm25_scores(ranks: Sequence[float]) -> list[float]:
    """bm25 ranks as 0..1 relevance, floored so that a real match is never scored as junk.

    bm25's units are corpus-dependent: in a four-row parish file a word that sits in three of them
    returns a rank of almost zero, because the word is unremarkable *in that file* — not because the
    row fails to answer the question. A purely relative floor would delete those rows, which is how
    a correctly-worded question gets a refusal instead of an answer.

    So the relative score orders the hits (half the rank distance is roughly half as relevant) and
    ``MATCH_FLOOR`` guarantees that any row sharing a word with the question keeps a meaningful
    share. Rarity can demote a record inside the answer; it cannot remove one that plainly answers.
    """
    distances = [-rank for rank in ranks]
    best = max(distances, default=0.0)
    if best <= 0.0:
        # Nothing separated itself from anything else. They all matched, so keep them all, flat.
        return [0.5 for _ in ranks]
    return [min(1.0, max(MATCH_FLOOR, distance / best)) for distance in distances]


def lexical_hits(conn: sqlite3.Connection, query: str, limit: int = 20) -> list[dict[str, Any]]:
    """Lexical hits from the FTS5 indexes over sources and evidence extracts.

    An empty list when the question holds no words at all: the caller decides what "nothing to
    search on" means, rather than asking SQLite what an empty MATCH expression means.
    """
    expression = fts_query(query)
    if not expression:
        return []

    found: list[tuple[dict[str, Any], float]] = []

    # Titles and citations together: the shelfmark and the archive's own name are both things a
    # researcher remembers and searches for (0003_fts.sql).
    sql = """
        SELECT s.id AS id,
               s.title,
               s.citation,
               bm25(source_fts) AS rank
        FROM source_fts
        JOIN source s ON s.rowid = source_fts.rowid
        WHERE source_fts MATCH :q
        ORDER BY rank
        LIMIT :limit
    """
    for row in conn.execute(sql, {"q": expression, "limit": limit}):
        found.append(
            (
                {
                    "id": row["id"],
                    "kind": "source",
                    "title": row["title"],
                    "citation": row["citation"],
                    "text": "",
                },
                float(row["rank"]),
            )
        )

    # The quotations themselves: searching what was extracted is how a phrase from one baptismal
    # entry turns up in a different record years later.
    sql = """
        SELECT e.id AS id,
               s.title,
               s.citation,
               e.extracted_text AS text,
               bm25(evidence_fts) AS rank
        FROM evidence_fts
        JOIN evidence e ON e.rowid = evidence_fts.rowid
        JOIN source s ON s.id = e.source_id
        WHERE evidence_fts MATCH :q
        ORDER BY rank
        LIMIT :limit
    """
    for row in conn.execute(sql, {"q": expression, "limit": limit}):
        found.append(
            (
                {
                    "id": row["id"],
                    "kind": "evidence",
                    "title": row["title"],
                    "citation": row["citation"],
                    "text": row["text"],
                },
                float(row["rank"]),
            )
        )

    # Scored across both indexes at once. ``source_fts`` and ``evidence_fts`` are different corpora
    # of different sizes, and a bm25 number from one is not comparable to a number from the other;
    # the researcher's question gets one answer list, so that list is what "best" means.
    scores = _bm25_scores([rank for _, rank in found])
    for (hit, _rank), score in zip(found, scores, strict=True):
        hit["lexical_score"] = score
    return [hit for hit, _ in found]


def _rows_with_vectors(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every stored row that carries a vector, with its text and provenance.

    A full scan, which is what ADR-034 chose for v1: a few thousand rows fit in memory and in a
    millisecond of numpy. The day it does not, this function is the seam where an approximate
    nearest-neighbour index goes in, and nothing above it changes.
    """
    rows: list[dict[str, Any]] = []
    for row in conn.execute(
        "SELECT id, title, citation, embedding FROM source WHERE embedding IS NOT NULL"
    ):
        arr = EmbeddingStore.bytes_to_array(row["embedding"])
        if arr is None:
            continue
        rows.append(
            {
                "id": row["id"],
                "kind": "source",
                "title": row["title"],
                "citation": row["citation"],
                "text": "",
                "vector": arr,
            }
        )
    for row in conn.execute(
        "SELECT e.id AS id, e.extracted_text AS text, e.embedding AS embedding, "
        "s.title AS title, s.citation AS citation "
        "FROM evidence e JOIN source s ON s.id = e.source_id WHERE e.embedding IS NOT NULL"
    ):
        arr = EmbeddingStore.bytes_to_array(row["embedding"])
        if arr is None:
            continue
        rows.append(
            {
                "id": row["id"],
                "kind": "evidence",
                "title": row["title"],
                "citation": row["citation"],
                "text": row["text"],
                "vector": arr,
            }
        )
    return rows


def vector_hits(
    conn: sqlite3.Connection, query_vec: np.ndarray, limit: int = 20
) -> list[dict[str, Any]]:
    """The top *limit* rows by cosine over every stored vector — candidates FTS cannot see.

    This is the half that answers "christening" with a record that says only "baptism". Without it,
    the vector columns would only ever re-rank records the words already found, and the hybrid
    weights in ADR-034 would be re-weighting a subset of the same list.
    """
    scored: list[tuple[float, dict[str, Any]]] = []
    for row in _rows_with_vectors(conn):
        similarity = _cosine_similarity(query_vec, row["vector"])
        if similarity <= 0.0:
            continue
        scored.append((similarity, row))
    scored.sort(key=lambda pair: pair[0], reverse=True)

    hits: list[dict[str, Any]] = []
    for similarity, row in scored[:limit]:
        hits.append(
            {
                "id": row["id"],
                "kind": row["kind"],
                "title": row["title"],
                "citation": row["citation"],
                "text": row["text"],
                "vector_score": similarity,
            }
        )
    return hits


def merge_candidates(
    lexical: list[dict[str, Any]], vector: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """One candidate per row, carrying both scores when both halves found it.

    Keyed by (kind, id) because a source id and an evidence id can never collide in this schema,
    but the two halves describe the same row in different shapes — and dropping one half's
    contribution is how a record ends up ranked as if only one of them had seen it.
    """
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for hit in [*lexical, *vector]:
        key = (hit["kind"], hit["id"])
        entry = merged.setdefault(
            key,
            {
                "id": hit["id"],
                "kind": hit["kind"],
                "title": hit.get("title"),
                "citation": hit.get("citation"),
                "text": "",
                "lexical_score": 0.0,
                "vector_score": 0.0,
            },
        )
        entry["lexical_score"] = max(entry["lexical_score"], float(hit.get("lexical_score") or 0.0))
        entry["vector_score"] = max(entry["vector_score"], float(hit.get("vector_score") or 0.0))
        # The extract's quotation is the better text of the two shapes; keep it when either half saw
        # an evidence row, and never let a source-side pass blank it out.
        if hit.get("text"):
            entry["text"] = hit["text"]
    return list(merged.values())


def _cosine_similarity(a: np.ndarray | None, b: np.ndarray | None) -> float:
    """Cosine of two 1-D vectors; 0.0 when either is absent, mis-shaped, or has no length."""
    if a is None or b is None:
        return 0.0
    if a.ndim != 1 or b.ndim != 1:
        return 0.0
    # Two models of different width can end up in one database — a re-index left half-finished, or a
    # restore from a build that used another embedding. Comparing them is not a near miss, it is a
    # type error, and numpy says so by refusing the dot product.
    if a.shape != b.shape:
        return 0.0
    denom = float(np.linalg.norm(a)) * float(np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(a, b) / denom)


def _approx_tokens(text: str) -> int:
    """Rough token estimate: 1 token ≈ 4 characters, and even an empty slot costs something."""
    return max(1, len(text) // int(TOKEN_CHARS))


def _corpus_has_vectors(conn: sqlite3.Connection) -> bool:
    """Whether any row carries a vector at all — the only justification for loading the model."""
    sources = conn.execute("SELECT 1 FROM source WHERE embedding IS NOT NULL LIMIT 1").fetchone()
    if sources is not None:
        return True
    return (
        conn.execute("SELECT 1 FROM evidence WHERE embedding IS NOT NULL LIMIT 1").fetchone()
        is not None
    )


def _embed_query(query: str, *, enabled: bool, has_vectors: bool) -> np.ndarray | None:
    """Embed the question — but only when the vector half can change the ranking.

    Two reasons to skip it: the caller asked for lexical-only, or the corpus holds no vectors to
    compare against. Loading a CPU embedding model means downloading a few hundred megabytes on a
    cold machine, and doing that to multiply against nothing is a side effect with no effect on the
    answer.
    """
    if not enabled or not has_vectors:
        return None
    try:
        store = EmbeddingStore()
        raw = store.embed(query, role="query")
    except Exception:
        return None
    return EmbeddingStore.bytes_to_array(raw, dim=store.dim)


def hybrid_search(  # noqa: PLR0913
    db_path: Path,
    query: str,
    *,
    max_results: int = 20,
    token_budget: int | None = None,
    use_embeddings: bool = True,
    base_url: str | None = None,
) -> RetrievalResult:
    """Hybrid search over one database, packed into a token-limited evidence package.

    ``token_budget`` overrides the model-derived budget (the acceptance suite sizes it by hand);
    the vector half runs only when the caller has not switched it off and the retrieved rows
    actually carry vectors. A refusal is a normal return, not an exception: ``refusal_reason`` says
    in one sentence why this system will not answer, which is the difference between an honest
    empty result and a silent one.
    """
    budget = token_budget or get_token_budget(base_url) or DEFAULT_TOKEN_BUDGET

    conn = connect(db_path)
    try:
        lexical_found = lexical_hits(conn, query, limit=max_results * 2)
        query_vec = _embed_query(
            query, enabled=use_embeddings, has_vectors=_corpus_has_vectors(conn)
        )
        vector_found = (
            vector_hits(conn, query_vec, limit=max_results) if query_vec is not None else []
        )
        candidates = merge_candidates(lexical_found, vector_found)
    finally:
        conn.close()

    items: list[EvidenceItem] = []
    for candidate in candidates:
        items.append(
            EvidenceItem(
                id=candidate["id"],
                kind=candidate["kind"],
                title=candidate.get("title"),
                citation=candidate.get("citation"),
                # A source has no quotation to show, so its citation is the text: the most that can
                # honestly be said about a document the researcher has not opened.
                text=candidate.get("text") or candidate.get("citation") or "",
                score=W_LEXICAL * float(candidate["lexical_score"])
                + W_VECTOR * float(candidate["vector_score"]),
            )
        )

    candidates_scored = len(items)
    items.sort(key=lambda item: item.score, reverse=True)
    items = [item for item in items[:max_results] if item.score >= MIN_SCORE]
    # Candidates the researcher never sees: cut by the result cap or by the score floor. Both are
    # omissions, and "0" here would read as "there was nothing else in the archive".
    dropped = candidates_scored - len(items)

    if not items:
        return RetrievalResult(
            items=(),
            token_count=0,
            budget=budget,
            omitted_evidence={
                "count": dropped,
                "reason": "no matches" if not dropped else "below the score floor",
            },
            refusal_reason="nothing in the corpus matches this question well enough to answer",
        )

    chosen: list[EvidenceItem] = []
    token_count = 0
    omitted = 0
    for item in items:
        cost = _approx_tokens(item.text)
        if item.kind == "source":
            cost += _approx_tokens(item.citation or "") + 1
        if token_count + cost > budget:
            omitted += 1
            continue
        token_count += cost
        chosen.append(item)

    disclosure: dict[str, int | str | None] = (
        {"count": omitted, "reason": "token budget cut"}
        if omitted
        else {"count": 0, "reason": None}
    )

    if not chosen:
        return RetrievalResult(
            items=(),
            token_count=0,
            budget=budget,
            omitted_evidence=disclosure,
            refusal_reason="the token budget leaves no room to answer this question",
        )

    if len(chosen) < MIN_EVIDENCE:
        plural = "s" if len(chosen) != 1 else ""
        return RetrievalResult(
            items=tuple(chosen),
            token_count=token_count,
            budget=budget,
            omitted_evidence=disclosure,
            refusal_reason=(
                f"only {len(chosen)} supporting item{plural} found; {MIN_EVIDENCE} is the minimum "
                "this system will answer on"
            ),
        )

    return RetrievalResult(
        items=tuple(chosen),
        token_count=token_count,
        budget=budget,
        omitted_evidence=disclosure,
        refusal_reason=None,
    )


def index_embeddings(
    db_path: Path,
    *,
    store: EmbeddingStore | None = None,
    limit: int | None = None,
    reindex: bool = False,
) -> dict[str, int]:
    """Fill the embedding BLOB of every source and extract that has none (ADR-034's vector half).

    Separate from search on purpose: this is the slow half, it needs the model, and a NULL column is
    the honest way to say "no vector computed yet". A zero vector would read as "maximally unlike
    everything else", which is a claim about the record that nobody actually made.

    ``reindex`` clears the existing vectors first, for a library whose vectors came from another
    model: two models' vectors are never comparable, so keeping the old rows would just make the
    vector half quietly useless.
    """
    embedder = store if store is not None else EmbeddingStore()
    conn = connect(db_path)
    written = {"source": 0, "evidence": 0}
    tail = f" LIMIT {int(limit)}" if limit is not None else ""
    try:
        if reindex:
            conn.execute("UPDATE source SET embedding = NULL")
            conn.execute("UPDATE evidence SET embedding = NULL")
        sources = f"SELECT id, title, citation FROM source WHERE embedding IS NULL{tail}"
        for row in conn.execute(sources):
            text = " ".join(part for part in (row["title"], row["citation"]) if part).strip()
            if not text:
                continue
            conn.execute(
                "UPDATE source SET embedding = ? WHERE id = ?", (embedder.embed(text), row["id"])
            )
            written["source"] += 1

        extracts = f"SELECT id, extracted_text FROM evidence WHERE embedding IS NULL{tail}"
        for row in conn.execute(extracts):
            text = (row["extracted_text"] or "").strip()
            if not text:
                continue
            conn.execute(
                "UPDATE evidence SET embedding = ? WHERE id = ?", (embedder.embed(text), row["id"])
            )
            written["evidence"] += 1
    finally:
        conn.close()
    return written


__all__ = [
    "EmbeddingStore",
    "EvidenceItem",
    "RetrievalResult",
    "fts_query",
    "get_token_budget",
    "hybrid_search",
    "index_embeddings",
    "lexical_hits",
    "merge_candidates",
    "vector_hits",
]

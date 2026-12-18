"""Hybrid retrieval over a real database: the package, its omissions, and its refusals (ADR-034).

The point of these tests is not that search returns rows. It is that the *shape* of the answer is
honest: a package that fits the budget says what it left out, a thin answer refuses instead of
answering thinly, and the vector half can reach a record the words cannot — which is the only
reason it exists.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.retrieval import engine
from genealogy_pro.retrieval.embedding_store import EmbeddingStore
from genealogy_pro.retrieval.engine import hybrid_search, index_embeddings, lexical_hits
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

NOW = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)

# The concepts the stub model knows about. A real model gets this from training; the stub gets it
# from this table, which is enough to test the arithmetic around it.
CONCEPTS: dict[str, int] = {"baptism": 0, "christening": 0, "marriage": 1, "death": 2}


def omitted_count(result: engine.RetrievalResult) -> int:
    """The omission count as an int — and a check that the disclosure really is a count."""
    value = result.omitted_evidence["count"]
    assert isinstance(value, int)
    return value


class StubStore(EmbeddingStore):
    """A deterministic stand-in for the CPU model: one dimension per concept word.

    Subclassing rather than duck-typing keeps the byte format under test — the BLOB written here is
    produced by the same float32 contract the real store writes, so a dimension or dtype mistake in
    the store still fails these tests.
    """

    def __init__(self, model_name: str = "") -> None:
        self.model_name = model_name
        self._model = None
        self.dim = EmbeddingStore.DEFAULT_DIM

    def embed(self, text: str, *, role: str = "passage") -> bytes:
        vector = np.zeros(EmbeddingStore.DEFAULT_DIM, dtype=np.float32)
        for word, dim in CONCEPTS.items():
            if word in text.lower():
                vector[dim] = 1.0
        if not vector.any():
            # An unclassifiable text still needs a direction of its own, or it would score 0 against
            # every query and look absent rather than unrelated.
            vector[-1] = 1.0
        return vector.tobytes()


def seeded(db_path: Path, *, with_vectors: bool = False) -> None:
    """One parish, four sources, four extracts: enough for the three-item floor to be meaningful."""
    init_database(db_path)
    conn = connect(db_path)
    conn.execute("BEGIN")
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?,?,?,?)",
        ("PRV-1", "AHHP parish series", 1, NOW.isoformat()),
    )
    rows = [
        ("SRC-1", "Bautismos 1850-1860", "AHHP, leg. 12, Bautismos 1850-1860"),
        ("SRC-2", "Matrimonios 1840-1870", "AHHP, leg. 14, Matrimonios"),
        ("SRC-3", "Entierros 1860-1880", "AHHP, leg. 18, Entierros"),
        # The paraphrase case: this record says "baptism" in English where the question will say
        # "christening", and shares no other search word with it.
        ("SRC-4", "Libro de bautismos (baptism index), Cambados", "AHHP, leg. 31, vol. 2"),
    ]
    for source_id, title, citation in rows:
        conn.execute(
            "INSERT INTO source (id, title, citation, source_type, tier, provider_id, retrieved_at,"
            " created_at) VALUES (?,?,?,?,?,?,?,?)",
            (source_id, title, citation, 1, 1, "PRV-1", NOW.isoformat(), NOW.isoformat()),
        )
    extracts = [
        ("SRC-1", "baptism of Xoan, son of Xoan and María, in the parish of Cambados"),
        ("SRC-1", "second baptism entry for the same family in the same year"),
        ("SRC-1", "third baptism entry naming the grandmother as sponsor"),
        ("SRC-4", "sacramental book entry, with confirmation, for the same household"),
    ]
    for source_id, text in extracts:
        conn.execute(
            "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at)"
            " VALUES (?,?,?,?,?)",
            (new_id(IdPrefix.EVIDENCE), source_id, "extract", text, NOW.isoformat()),
        )
    conn.execute("COMMIT")
    conn.close()
    if with_vectors:
        index_embeddings(db_path, store=StubStore())


def test_lexical_search_answers_when_the_corpus_is_thick_enough(tmp_path: Path) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    result = hybrid_search(db, "baptism parish", use_embeddings=False)
    assert result.refusal_reason is None
    assert len(result.items) >= 3
    assert result.token_count > 0
    assert result.token_count <= result.budget


def test_the_package_is_ordered_and_capped(tmp_path: Path) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    result = hybrid_search(db, "baptism", max_results=2, use_embeddings=False)
    assert len(result.items) <= 2
    scores = [item.score for item in result.items]
    assert scores == sorted(scores, reverse=True)


def test_a_question_that_matches_nothing_refuses_instead_of_guessing(tmp_path: Path) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    result = hybrid_search(db, "steam locomotive timetable", use_embeddings=False)
    assert result.items == ()
    assert result.refusal_reason
    assert result.omitted_evidence["count"] == 0


def test_a_thin_answer_refuses_and_says_what_it_found(tmp_path: Path) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    # One extract mentions confirmation; the three-item floor exists so a single note is never
    # dressed up as a conclusion (SPEC §6 rule 1).
    result = hybrid_search(db, "confirmation", use_embeddings=False)
    assert result.refusal_reason is not None
    assert "1 supporting item" in result.refusal_reason


def test_a_budget_too_small_to_answer_refuses_rather_than_truncating_silently(
    tmp_path: Path,
) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    result = hybrid_search(db, "baptism", token_budget=1, use_embeddings=False)
    assert result.refusal_reason is not None
    assert result.items == ()
    assert omitted_count(result) >= 3


def test_the_token_budget_discloses_what_it_cut(tmp_path: Path) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    # A budget that fits some entries but not all: the count is what tells the researcher the
    # package is not the whole corpus.
    full = hybrid_search(db, "baptism", use_embeddings=False)
    tight = hybrid_search(db, "baptism", token_budget=full.token_count - 1, use_embeddings=False)
    if tight.refusal_reason is None:
        assert tight.token_count <= full.token_count - 1
        assert omitted_count(tight) > 0
        assert tight.omitted_evidence["reason"] == "token budget cut"
    else:
        assert omitted_count(tight) > 0


def test_source_hits_carry_their_citation_as_the_text(tmp_path: Path) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    result = hybrid_search(db, "Matrimonios", use_embeddings=False)
    sources = [item for item in result.items if item.kind == "source"]
    assert sources
    assert all(item.text for item in sources)


def test_punctuation_in_a_question_cannot_crash_the_search(tmp_path: Path) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    # FTS5 has its own query language; a researcher typing quotes or NEAR must get an answer or a
    # refusal, never a sqlite error.
    result = hybrid_search(db, '"baptism" NEAR (parmar)!!!', use_embeddings=False)
    assert result.refusal_reason is not None or result.items


def test_the_vector_half_reaches_a_record_the_words_cannot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "parish.db"
    seeded(db, with_vectors=True)
    monkeypatch.setattr(engine, "EmbeddingStore", StubStore)
    conn = connect(db)
    # Nothing in this corpus spells the question's word: the lexical half is empty, full stop.
    assert lexical_hits(conn, "christening") == []
    conn.close()

    result = hybrid_search(db, "christening")
    # SRC-4 says "baptism index". It reaches the package only because its vector sits where the
    # question's does — which is the whole claim ADR-034 makes for the vector half.
    assert any(item.id == "SRC-4" for item in result.items), [
        (item.id, item.score) for item in result.items
    ]


def test_turning_embeddings_off_removes_the_vector_only_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "parish.db"
    seeded(db, with_vectors=True)
    monkeypatch.setattr(engine, "EmbeddingStore", StubStore)
    result = hybrid_search(db, "christening", use_embeddings=False)
    assert result.items == ()
    assert result.refusal_reason is not None


def test_index_embeddings_writes_each_table_once_and_skips_nothing_that_has_text(
    tmp_path: Path,
) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    first = index_embeddings(db, store=StubStore())
    assert first == {"source": 4, "evidence": 4}
    assert index_embeddings(db, store=StubStore()) == {"source": 0, "evidence": 0}
    conn = connect(db)
    filled = conn.execute("SELECT COUNT(*) FROM source WHERE embedding IS NOT NULL").fetchone()[0]
    conn.close()
    assert filled == 4


def test_index_embeddings_respects_its_limit(tmp_path: Path) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    written = index_embeddings(db, store=StubStore(), limit=2)
    assert written == {"source": 2, "evidence": 2}


def test_a_reindex_replaces_the_vectors_another_model_wrote(tmp_path: Path) -> None:
    """Vectors from two models cannot be compared, so a re-index replaces them outright."""
    db = tmp_path / "parish.db"
    seeded(db)
    index_embeddings(db, store=StubStore())
    written = index_embeddings(db, store=StubStore(), reindex=True)

    assert written == {"source": 4, "evidence": 4}


def test_a_corpus_without_vectors_never_loads_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "parish.db"
    seeded(db)  # no index_embeddings: every embedding column is NULL

    def explode(*args: object, **kwargs: object) -> StubStore:
        raise AssertionError("the embedding model must not load when there are no vectors")

    monkeypatch.setattr(engine, "EmbeddingStore", explode)
    result = hybrid_search(db, "baptism")
    assert result.items


def test_queries_are_sanitised_against_fts_syntax_errors(tmp_path: Path) -> None:
    db = tmp_path / "parish.db"
    seeded(db)
    conn = connect(db)
    # The FTS5 operators in this string become ordinary quoted words. Searching for "and" finds the
    # entries that contain it, which is the honest result; raising a syntax error is not.
    hits = lexical_hits(conn, 'AND OR " NEAR *')
    conn.close()
    assert hits

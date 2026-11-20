"""The parts of the retrieval engine that are arithmetic, not database (ADR-034).

These run without SQLite so that a broken scoring rule fails here rather than in a 24-case
acceptance matrix. Each test pins one contract the package's honesty depends on: the FTS query must
not let a researcher's punctuation crash the search, the two score halves must land on the same
0..1 scale before they are weighted, and the omission count must survive every path.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import numpy as np
import pytest

from genealogy_pro.retrieval import engine
from genealogy_pro.retrieval.engine import (
    DEFAULT_TOKEN_BUDGET,
    MATCH_FLOOR,
    EvidenceItem,
    _approx_tokens,
    _bm25_scores,
    _cosine_similarity,
    fts_query,
    get_token_budget,
    merge_candidates,
)


def test_fts_query_quotes_every_word_so_punctuation_cannot_be_syntax() -> None:
    # bm25 runs over titles and citations that carry commas, quotes and archive abbreviations, and a
    # bare word like NEAR or a stray quote is FTS5 syntax. A crash here would be a crash caused by
    # the researcher's own typing. Case is left alone on purpose: the unicode61 tokenizer folds it
    # (and accents) on both sides of the match, so lowering here would change nothing except the
    # string a reader compares against.
    assert fts_query('Iglesia de Santa María", NEAR (test)') == (
        '"Iglesia" OR "de" OR "Santa" OR "María" OR "NEAR" OR "test"'
    )


def test_fts_query_deduplicates_and_caps_the_word_list() -> None:
    assert fts_query("baptism baptism baptism") == '"baptism"'
    many = " ".join(f"w{n}" for n in range(40))
    terms = fts_query(many).split(" OR ")
    assert len(terms) == engine.MAX_QUERY_TERMS


def test_fts_query_returns_empty_for_a_question_with_no_words() -> None:
    assert fts_query("") == ""
    assert fts_query("   ??? -- ") == ""


def test_bm25_scores_anchor_on_the_best_hit_of_the_same_query() -> None:
    # bm25 reports negative-is-better and its units drift with corpus size, so the scores are
    # relative. If the sign flips anywhere, the lexical half ranks the worst evidence first.
    assert _bm25_scores([-12.0, -6.0]) == [1.0, 0.5]
    assert _bm25_scores([-12.0, -3.0])[1] == pytest.approx(0.5)


def test_bm25_scores_never_call_a_matching_row_junk_however_common_its_word_is() -> None:
    # In a four-row parish file a word sitting in three rows returns a bm25 rank of almost zero:
    # unremarkable in that file, not unresponsive to the question. Measured on the seeded corpus,
    # so this exact shape is not a hypothetical.
    ranks = [-0.7563, -0.0000, -0.0000, -0.0000]
    scores = _bm25_scores(ranks)
    assert scores == [1.0, MATCH_FLOOR, MATCH_FLOOR, MATCH_FLOOR]
    assert all(score >= MATCH_FLOOR for score in scores)


def test_bm25_scores_carry_the_floor_when_no_hit_separates_itself() -> None:
    assert _bm25_scores([0.4, 0.4, 0.4]) == [0.5, 0.5, 0.5]
    assert _bm25_scores([]) == []


def test_bm25_scores_never_leave_the_zero_to_one_interval() -> None:
    for scores in (_bm25_scores([-1.0, 0.0, 5.0]), _bm25_scores([-1000.0, -0.001])):
        assert all(0.0 <= score <= 1.0 for score in scores)


def test_cosine_similarity_handles_missing_and_mismatched_vectors() -> None:
    unit = np.ones(4, dtype=np.float32) / 2.0
    assert _cosine_similarity(unit, unit) == pytest.approx(1.0)
    assert _cosine_similarity(unit, None) == 0.0
    assert _cosine_similarity(unit, np.zeros(4, dtype=np.float32)) == 0.0
    assert _cosine_similarity(unit, np.ones(6, dtype=np.float32)) == 0.0
    assert _cosine_similarity(unit, np.ones((2, 4), dtype=np.float32)) == 0.0


def test_token_estimate_never_returns_zero_for_an_empty_slot() -> None:
    # A zero-cost entry would let the packer add unlimited rows once the budget was spent.
    assert _approx_tokens("") == 1
    assert _approx_tokens("abcd" * 10) == 10


def test_merge_candidates_keeps_both_scores_for_one_row() -> None:
    lexical = [
        {
            "id": "EVI-1",
            "kind": "evidence",
            "title": "T",
            "citation": "C",
            "text": "quote",
            "lexical_score": 0.8,
        }
    ]
    vector = [
        {
            "id": "EVI-1",
            "kind": "evidence",
            "title": "T",
            "citation": "C",
            "text": "quote",
            "vector_score": 0.6,
        }
    ]
    merged = merge_candidates(lexical, vector)
    assert len(merged) == 1
    assert merged[0]["lexical_score"] == pytest.approx(0.8)
    assert merged[0]["vector_score"] == pytest.approx(0.6)
    assert merged[0]["text"] == "quote"


def test_merge_candidates_does_not_fold_a_source_into_an_evidence_row() -> None:
    # Ids are unique per kind here; folding them together would attribute one record's text to
    # another record's provenance.
    merged = merge_candidates(
        [
            {
                "id": "SRC-1",
                "kind": "source",
                "title": "A",
                "citation": "C1",
                "text": "",
                "lexical_score": 0.5,
            }
        ],
        [
            {
                "id": "EVI-1",
                "kind": "evidence",
                "title": "A",
                "citation": "C1",
                "text": "q",
                "vector_score": 0.9,
            }
        ],
    )
    assert {(entry["kind"], entry["id"]) for entry in merged} == {
        ("source", "SRC-1"),
        ("evidence", "EVI-1"),
    }


def test_token_budget_comes_from_the_model_that_will_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = SimpleNamespace(models=[SimpleNamespace(context_length=6000)])
    monkeypatch.setattr(engine, "preflight", lambda base_url=None: report)
    assert get_token_budget("http://example") == 6000


def test_token_budget_falls_back_when_no_model_has_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = SimpleNamespace(models=[SimpleNamespace(context_length=None)])
    monkeypatch.setattr(engine, "preflight", lambda base_url=None: report)
    assert get_token_budget("http://example") == DEFAULT_TOKEN_BUDGET


def test_token_budget_falls_back_when_the_model_cannot_be_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(base_url: str | None = None) -> object:
        raise RuntimeError("strata is not running")

    monkeypatch.setattr(engine, "preflight", boom)
    assert get_token_budget(None) == DEFAULT_TOKEN_BUDGET


def test_evidence_item_is_serialisable_without_a_vector() -> None:
    item = EvidenceItem(id="SRC-1", kind="source", title="T", citation="C", text="", score=0.5)
    assert "embedding" not in {field.name for field in dataclasses.fields(item)}

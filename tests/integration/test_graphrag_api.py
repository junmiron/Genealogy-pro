"""M4 over HTTP and over the command line: one answer, two surfaces (ADR-034).

The CLI and the API call the same functions on purpose. Two surfaces that build an evidence package
separately drift, and a researcher who sees one shape in the browser and another in a terminal
stops trusting both. Every parity assertion here compares the two payloads field by field.

A refusal is a normal answer: it exits 0 and comes back 200 with a reason. A missing database is a
failure: non-zero exit, reason on stderr, no traceback.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.app.main import create_app
from genealogy_pro.retrieval import engine
from tests.integration.test_retrieval_engine import seeded


@pytest.fixture()
def corpus(tmp_path: Path) -> Path:
    db = tmp_path / "parish.db"
    seeded(db)
    return db


def client_for(db: Path) -> TestClient:
    return TestClient(create_app(db))


def test_the_endpoint_answers_with_the_evidence_package(corpus: Path) -> None:
    body = (
        client_for(corpus)
        .post("/api/graphrag/query", json={"question": "baptism", "use_embeddings": False})
        .json()
    )
    assert body["question"] == "baptism"
    assert len(body["results"]) >= 3
    assert body["refusal_reason"] is None
    assert body["token_count"] > 0
    assert body["token_count"] <= body["token_budget"]
    assert body["omitted_evidence"]["count"] == 0


def test_an_empty_question_is_rejected_before_it_reaches_the_engine(corpus: Path) -> None:
    response = client_for(corpus).post("/api/graphrag/query", json={"question": ""})
    assert response.status_code == 422


def test_a_question_the_corpus_cannot_answer_is_a_normal_200(corpus: Path) -> None:
    response = client_for(corpus).post(
        "/api/graphrag/query", json={"question": "steam locomotive timetable"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["results"] == []
    assert body["refusal_reason"]


def test_a_budget_too_small_refuses_on_both_surfaces_rather_than_truncating(
    corpus: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = (
        client_for(corpus)
        .post(
            "/api/graphrag/query",
            json={"question": "baptism", "token_budget": 1, "use_embeddings": False},
        )
        .json()
    )
    assert api["refusal_reason"]
    assert api["results"] == []

    code = main(
        [
            "retrieval",
            "query",
            "baptism",
            "--db",
            str(corpus),
            "--token-budget",
            "1",
            "--no-embeddings",
        ]
    )
    assert code == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["refusal_reason"] == api["refusal_reason"]
    assert payload["results"] == []


def test_the_command_line_and_the_api_print_the_same_package(
    corpus: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    question = "baptism parish"
    api = (
        client_for(corpus)
        .post(
            "/api/graphrag/query",
            json={"question": question, "use_embeddings": False, "token_budget": 800},
        )
        .json()
    )
    code = main(
        [
            "retrieval",
            "query",
            question,
            "--db",
            str(corpus),
            "--no-embeddings",
            "--token-budget",
            "800",
        ]
    )
    assert code == EXIT_OK
    printed = json.loads(capsys.readouterr().out)
    assert printed == api


def test_a_missing_database_fails_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    absent = tmp_path / "nope.db"
    code = main(["retrieval", "query", "baptism", "--db", str(absent)])
    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert "no database" in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""


def test_the_endpoint_and_the_command_line_plan_the_same_way(
    corpus: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    question = "Who witnessed the baptism of Xoan in 1884?"
    api = client_for(corpus).post("/api/research/plan", json={"question": question}).json()
    code = main(["research", "plan", question, "--db", str(corpus)])
    assert code == EXIT_OK
    printed = json.loads(capsys.readouterr().out)

    assert printed["tasks"] == api["tasks"]
    assert printed["tasks"][0]["id"] == "task001"
    assert printed["question"] == api["question"] == question


def test_the_gap_report_reports_the_corpus_not_the_plan(corpus: Path) -> None:
    body = (
        client_for(corpus)
        .post("/api/research/plan", json={"question": "baptism of Xoan in 1884"})
        .json()
    )

    observed = set(body["observed_evidence"])
    assert observed == {"source", "evidence_extract"}

    missing = body["gap_report"]["missing"]
    assert isinstance(missing, list)
    # Retrieval delivered documents and quotations, so the plan's remaining gaps are the parts only
    # a researcher can produce.
    assert "source" not in missing
    assert "evidence_extract" not in missing
    assert set(missing) == {"claim", "proof_argument"}


def test_a_plan_for_an_unanswerable_question_says_so_in_its_gaps(corpus: Path) -> None:
    body = (
        client_for(corpus)
        .post("/api/research/plan", json={"question": "steam locomotive timetable"})
        .json()
    )
    assert body["observed_evidence"] == []
    missing = body["gap_report"]["missing"]
    assert isinstance(missing, list)
    assert {"source", "evidence_extract"} <= set(missing)


def test_index_reports_the_rows_it_written_and_refuses_quietly_when_the_model_is_absent(
    corpus: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class NoModel:
        DEFAULT_MODEL = "stub-model"

        def __init__(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("sentence-transformers is not installed")

    monkeypatch.setattr(engine, "EmbeddingStore", NoModel)
    # `retrieval index` is where a missing optional model is allowed to surface: the search path
    # never loads one unless vectors already exist.
    code = main(["retrieval", "index", "--db", str(corpus)])
    assert code == EXIT_FAILURE
    assert "sentence-transformers" in capsys.readouterr().err

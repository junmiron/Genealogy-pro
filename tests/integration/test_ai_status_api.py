"""SPEC §14 acceptance 7 as the browser sees it: the AI status route reports absence without error.

The CLI already degrades (Task 1.17). A screen needs the same fact in a different form — and the
route has to survive the very condition it is describing: a model server that is down is a state to
display, not an exception to raise. Every assertion here is about that distinction, plus the two
things SPEC §6 §1 makes non-negotiable: a capability appears only when the probe demonstrated it,
and the affordances that are off are named rather than silently absent.

The cache is tested with a counting stub, because SPEC §6 §1 says the preflight is "cached" and a
dashboard that re-probed a Strata gateway (model list, engine config, a vision probe per model) on
every paint would be slower than the thing it is reporting on.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.storage.migrator import init_database

#: What the panel has to name when nothing was demonstrated at all.
ALL_OFF = [
    "page transcription",
    "field extraction",
    "place resolution",
    "proof argument drafting",
    "embedding search",
]


@contextmanager
def stub_strata(
    model_ids: list[str] | None = None,
    engine_context: int | None = 8192,
    vision_responses: dict[str, str] | None = None,
    embeddings: set[str] | None = None,
) -> Iterator[tuple[str, list[str]]]:
    """A stand-in Strata gateway for tests.

    The server answers:
    - GET /v1/models          -> list of model ids
    - GET /api/engine         -> context length (or 404 to deny)
    - POST /v1/chat/completions -> vision probe
    - POST /v1/embeddings     -> embeddings probe

    Returns the base URL and a list of every path the gateway saw.
    """
    if model_ids is None:
        model_ids = ["qwen-vlm", "bge-embed"]
    if vision_responses is None:
        vision_responses = {"qwen-vlm": "red"}
    if embeddings is None:
        embeddings = {"bge-embed"}

    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.path)
            if self.path == "/v1/models":
                self._json({"object": "list", "data": [{"id": mid} for mid in model_ids]})
            elif self.path == "/api/engine":
                if engine_context is None:
                    self.send_error(404)
                else:
                    self._json({"expert": [{"id": "ctx.length", "value": engine_context}]})
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            seen.append(self.path)
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            model_id = body.get("model", "")

            if self.path.endswith("/chat/completions"):
                if model_id in vision_responses:
                    self._json(
                        {
                            "choices": [
                                {
                                    "message": {"content": vision_responses[model_id]},
                                    "finish_reason": "stop",
                                }
                            ]
                        }
                    )
                else:
                    self.send_error(404)
            elif self.path.endswith("/v1/embeddings"):
                if model_id in embeddings:
                    self._json({"data": [{"embedding": [0.0]}]})
                else:
                    self.send_error(404)
            else:
                self.send_error(404)

        def _json(self, payload: Any, status: int = 200) -> None:
            raw = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}", seen
    finally:
        httpd.shutdown()
        thread.join(timeout=5)


def _client(tmp_path: Path) -> TestClient:
    db = tmp_path / "status.db"
    init_database(db)
    return TestClient(create_app(db))


def test_a_dead_server_is_a_state_and_not_an_error(tmp_path: Path) -> None:
    """SPEC 14 acceptance 7: the panel answers 200 and says what is off, rather than 500ing."""
    client = _client(tmp_path)
    response = client.get(
        "/api/ai/status", params={"backend": "strata", "base_url": "http://127.0.0.1:1"}
    )

    assert response.status_code == 200, "an unreachable model server is reported, not raised"
    body = response.json()
    assert body["available"] is False
    assert body["reason"], "the report says why, not merely that it failed"
    assert body["models"] == []
    assert body["off"] == ALL_OFF, "every affordance is named, so none is silently missing"
    assert "%" not in response.text, "SPEC 10: nothing here is presented as a percentage"


def test_a_server_with_a_vision_model_reports_transcription_as_on(tmp_path: Path) -> None:
    """A demonstrated capability is the only reason an affordance is not in `off`."""
    client = _client(tmp_path)
    with stub_strata(
        model_ids=["qwen-vlm"],
        engine_context=16384,
        vision_responses={"qwen-vlm": "Red"},
        embeddings=set(),
    ) as (base_url, _seen):
        body = client.get(
            "/api/ai/status", params={"backend": "strata", "base_url": base_url}
        ).json()

    assert body["available"] is True
    model = body["models"][0]
    assert model["vision"] is True, "the probe showed the model looking at a picture"
    assert model["embeddings"] is False, "no embeddings route answered, so none is claimed"
    assert body["off"] == ["embedding search"], "only the undemonstrated affordance is off"


def test_a_server_that_answers_but_has_nothing_loaded_is_off_not_ready(tmp_path: Path) -> None:
    """Reachable with zero models must read as 'nothing to use', not as 'AI available'."""
    client = _client(tmp_path)
    with stub_strata(model_ids=[], engine_context=None) as (base_url, _seen):
        body = client.get(
            "/api/ai/status", params={"backend": "strata", "base_url": base_url}
        ).json()

    assert body["available"] is True
    assert body["models"] == []
    assert body["off"] == ALL_OFF
    assert "the gateway is reachable but no model is loaded" in (body["note"] or ""), (
        "the panel says the catalog was empty, so the researcher knows where to look"
    )


def test_the_strata_shape_reports_what_its_own_probe_proved(tmp_path: Path) -> None:
    """The route is registry-driven: Strata's discovery differs, the report shape does not.

    Strata's `/v1/models` lists loaded instances and says nothing about vision, so vision can only
    come from the pixel probe — here a stub that answers it. That is the difference SPEC §6 §1 is
    about: the panel may report a capability only for the evidence that demonstrated it.
    """
    client = _client(tmp_path)
    with stub_strata(
        model_ids=["q2_0"],
        engine_context=131072,
        vision_responses={"q2_0": "Red"},
        embeddings=set(),
    ) as (base_url, _seen):
        body = client.get(
            "/api/ai/status", params={"backend": "strata", "base_url": base_url}
        ).json()

    assert body["available"] is True
    model = body["models"][0]
    assert model["model_id"] == "q2_0"
    assert model["context_length"] == 131072, (
        "the engine config is where Strata's context comes from"
    )
    assert model["vision"] is True, "the probe pixel was read, so vision is claimed"
    assert "page transcription" not in body["off"]


def test_an_unknown_backend_is_a_422_that_names_the_ones_that_exist(tmp_path: Path) -> None:
    """A typo is corrected by the response, not by an exception the caller has to guess at."""
    client = _client(tmp_path)
    response = client.get("/api/ai/status", params={"backend": "ollama"})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "ollama" in detail
    assert "lmstudio" in detail and "strata" in detail, "the answer says what is allowed"


def test_the_probe_is_asked_once_and_the_second_answer_is_the_cache(tmp_path: Path) -> None:
    """SPEC 6 §1: the preflight is cached. Counting the stub proves it; matching text would not."""
    client = _client(tmp_path)
    with stub_strata(
        model_ids=["text-only"],
        engine_context=4096,
        vision_responses={"text-only": "Red"},
        embeddings={"text-only"},
    ) as (base_url, seen):
        first = client.get(
            "/api/ai/status", params={"backend": "strata", "base_url": base_url}
        ).json()
        probes_after_first = len(seen)
        second = client.get(
            "/api/ai/status", params={"backend": "strata", "base_url": base_url}
        ).json()

        assert first["cached"] is False and second["cached"] is True
        assert len(seen) == probes_after_first, "the cached answer asked the server nothing new"

        client.get(
            "/api/ai/status",
            params={"backend": "strata", "base_url": base_url, "refresh": "true"},
        )
        assert len(seen) > probes_after_first, "refresh=true re-probes, as its name promises"


def test_the_default_backend_is_named_when_nobody_asks_for_one(tmp_path: Path) -> None:
    """The panel has to say which server it is talking about, even at a bare GET."""
    client = _client(tmp_path)
    body = client.get("/api/ai/status").json()
    assert body["backend"] == "strata"
    assert body["base_url"], "the address the probe used is part of the report"


def test_the_status_route_writes_nothing(tmp_path: Path) -> None:
    """SPEC 6 rule 1: a status read cannot change a claim, a queue or a log."""
    db = tmp_path / "status.db"
    init_database(db)
    client = TestClient(create_app(db))
    client.get("/api/ai/status")
    conn = sqlite3.connect(db)
    try:
        for table in (
            "claim",
            "evidence",
            "proposed_evidence",
            "provenance_log",
            "transcript_segment",
        ):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    finally:
        conn.close()

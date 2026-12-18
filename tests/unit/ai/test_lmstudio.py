"""Task 1.9: the LM Studio bridge — preflight, client, budgeting, fixtures, guard.

The app must degrade *visibly* when the server is off (AD-4): preflight returns a
named, guidance-carrying state rather than raising or pretending. And the AI layer
must be structurally unable to write conclusions (SPEC §6 rule 1): the only database
connection this package can open is read-only, and the package imports nothing that
could route around that.
"""

from __future__ import annotations

import ast
import json
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from genealogy_pro.ai.guard import open_read_only
from genealogy_pro.ai.lmstudio import (
    DEFAULT_BASE_URL,
    AiProtocolError,
    AiRequestError,
    ChatClient,
    FixtureTransport,
    HttpTransport,
    RecordingTransport,
    TokenBudget,
    _from_native,
    base_url_from_env,
    budget_from_context,
    preflight,
)

AI_ROOT = Path(__file__).resolve().parents[3] / "src" / "genealogy_pro" / "ai"

NATIVE_MODELS: list[dict[str, Any]] = [
    {
        "id": "some-vlm-that-happens-to-be-loaded",
        "object": "model",
        "type": "llm",
        "state": "loaded",
        "max_context_length": 16384,
        "loaded_context_length": 8192,
        "mmproj": {"file_name": "mmproj.gguf"},
    },
    {
        "id": "an-embedding-model",
        "object": "model",
        "type": "embeddings",
        "state": "loaded",
        "max_context_length": 512,
    },
    {
        "id": "installed-but-not-loaded",
        "object": "model",
        "type": "llm",
        "state": "installed",
        "max_context_length": 4096,
    },
]


class _Stub(BaseHTTPRequestHandler):
    """Canned LM Studio: native catalog, OpenAI listing, chat echo, scripted failures."""

    script: ClassVar[dict[str, int]] = {}  # path -> forced status code

    def do_GET(self) -> None:  # BaseHTTPRequestHandler API
        forced = type(self).script.get(self.path)
        if forced:
            self.send_error(forced)
        elif self.path == "/api/v0/models":
            self._json(NATIVE_MODELS)
        elif self.path == "/v1/models":
            self._json(
                {
                    "object": "list",
                    "data": [{"id": m["id"], "object": "model"} for m in NATIVE_MODELS],
                }
            )
        elif self.path == "/not-json":
            #: A gateway behind a proxy can answer 200 with an HTML error page.
            raw = b"<html><body>the model server is restarting</body></html>"
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.script.get(self.path):
            self.send_error(self.script[self.path])
            return
        if self.path == "/v1/chat/completions":
            self._json(
                {
                    "id": "cmpl-1",
                    "model": body.get("model", ""),
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                    "usage": {"prompt_tokens": 11, "completion_tokens": 7},
                }
            )
        elif self.path == "/v1/embeddings":
            self._json(
                {
                    "data": [
                        {"index": i, "embedding": [0.5, 0.25]} for i in range(len(body["input"]))
                    ]
                }
            )
        else:
            self.send_error(404)

    def _json(self, payload: Any) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args: Any) -> None:  # silence the stub
        pass


@pytest.fixture()
def server() -> Any:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    thread.join(timeout=5)


# ------------------------------------------------------------------ configuration


def test_base_url_defaults_to_the_documented_port_and_honours_the_env_override() -> None:
    assert base_url_from_env({}) == DEFAULT_BASE_URL
    assert base_url_from_env({"GPRO_LMSTUDIO_BASE_URL": "http://127.0.0.1:1235/v1/"}).endswith(
        ":1235"
    )
    assert "/v1" not in base_url_from_env({"GPRO_LMSTUDIO_BASE_URL": "http://127.0.0.1:1235/v1"})


# ------------------------------------------------------------------ preflight


def test_preflight_reads_capabilities_from_the_native_catalog(server: str) -> None:
    result = preflight(server, transport=HttpTransport())
    assert result.available
    assert result.chat_model == "some-vlm-that-happens-to-be-loaded"
    assert result.vision_model is not None and result.vision_model.vision
    assert result.vision_model.context_length == 8192  # what is LOADED, not what exists
    assert result.embeddings_model is not None
    assert all(m.loaded for m in result.selected_models())
    assert "installed-but-not-loaded" in [m.model_id for m in result.models]  # listed, not selected


def test_preflight_falls_back_to_the_openai_listing_when_native_is_blind(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The OpenAI endpoint answers, but cannot see vision or context — say so honestly."""
    monkeypatch.setattr(_Stub, "script", {"/api/v0/models": 404}, raising=False)
    result = preflight(server, transport=HttpTransport())
    assert result.available
    assert result.note is not None and "capabilities" in result.note.lower()
    assert result.vision_model is None  # unknown is never claimed as available


@pytest.mark.parametrize("dead", ["http://127.0.0.1:1", "http://127.0.0.1:1/v1"])
def test_preflight_reports_a_dead_server_as_a_named_state_not_an_exception(dead: str) -> None:
    result = preflight(dead, transport=HttpTransport(), timeout=1.0)
    assert not result.available
    assert result.reason and "127.0.0.1" in result.reason
    assert result.guidance and "LM Studio" in result.guidance  # AD-4: guidance, not a stack trace
    assert result.models == ()


def test_preflight_survives_a_server_that_answers_garbage(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(HttpTransport, "request", lambda self, *a, **k: {"unexpected": True})
    result = preflight(server, transport=HttpTransport(), timeout=2.0)
    assert not result.available
    assert result.reason  # named, again: garbage is also a visible state


# ------------------------------------------------------------------ budgeting


def test_budget_is_context_minus_reserve_not_context_plus_wishful_thinking() -> None:
    budget = budget_from_context(8192, response_reserve=1024)
    assert budget == TokenBudget(context_total=8192, response_reserve=1024, prompt_tokens=7168)


def test_unknown_context_falls_back_to_the_documented_default_of_8192() -> None:
    budget = budget_from_context(None)
    assert budget.context_total == 8192
    assert budget.prompt_tokens < budget.context_total  # reserve always stands aside


@pytest.mark.parametrize("context", [0, -5, 10, 1024])
def test_a_model_too_small_to_be_useful_is_refused_not_squeezed(context: int) -> None:
    with pytest.raises(AiRequestError):
        budget_from_context(context, response_reserve=1024)


# ------------------------------------------------------------------ client


def test_chat_and_embeddings_go_through_the_one_slot(server: str) -> None:
    client = ChatClient(HttpTransport(), server)
    answer = client.chat(
        [{"role": "user", "content": "transcribe"}],
        model="some-vlm-that-happens-to-be-loaded",
        budget=budget_from_context(8192),
    )
    assert answer.content == "ok"
    assert answer.model == "some-vlm-that-happens-to-be-loaded"
    vectors = client.embed(["a", "b"], model="an-embedding-model")
    assert len(vectors) == 2 and len(vectors[0]) == 2


def test_extractions_run_at_temperature_zero_by_contract(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}
    real = HttpTransport.request

    def spy(
        self: HttpTransport, method: str, url: str, payload: Any = None, timeout: float = 30.0
    ) -> Any:
        seen.update(payload or {})
        return real(self, method, url, payload, timeout)

    monkeypatch.setattr(HttpTransport, "request", spy)
    ChatClient(HttpTransport(), server).chat(
        [{"role": "user", "content": "x"}], model="m", budget=budget_from_context(8192)
    )
    assert seen["temperature"] == 0
    assert seen["max_tokens"]  # the reserve actually reaches the wire


def test_the_client_serialises_its_one_concurrency_slot(server: str) -> None:
    client = ChatClient(HttpTransport(), server)

    class LockProbe(HttpTransport):
        saw_lock_held: ClassVar[list[bool]] = []

        def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
            LockProbe.saw_lock_held.append(client.slot.locked())
            return super().request(method, url, payload, timeout)

    client._transport = LockProbe()  # probing our own object; a seam, not a product exception
    client.chat([{"role": "user", "content": "x"}], model="m", budget=budget_from_context(8192))
    assert LockProbe.saw_lock_held == [True]


def test_http_failure_becomes_a_named_request_error(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_Stub, "script", {"/v1/chat/completions": 500}, raising=False)
    with pytest.raises(AiRequestError):
        ChatClient(HttpTransport(), server).chat(
            [{"role": "user", "content": "x"}], model="m", budget=budget_from_context(8192)
        )


def test_a_200_that_is_not_the_promised_shape_is_a_protocol_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(HttpTransport, "request", lambda self, *a, **k: {"choices": []})
    with pytest.raises(AiProtocolError):
        ChatClient(HttpTransport(), "http://x").chat(
            [{"role": "user", "content": "x"}], model="m", budget=budget_from_context(8192)
        )


# ------------------------------------------------------------------ fixtures harness


def test_a_recorded_conversation_replays_byte_identical_offline(
    tmp_path: Path, server: str
) -> None:
    """The replay harness is how every AI test runs with no server: same bytes, same answer."""
    live = RecordingTransport(HttpTransport(), tmp_path)
    client = ChatClient(live, server)
    messages = [{"role": "user", "content": "read this parish line"}]
    first = client.chat(messages, model="m", budget=budget_from_context(8192))
    assert list(tmp_path.glob("*.json")), "recording wrote nothing"

    replay = ChatClient(FixtureTransport(tmp_path), "http://recorded-at-me")
    for _ in range(2):  # twice: determinism means *twice*
        again = replay.chat(messages, model="m", budget=budget_from_context(8192))
        assert again.content == first.content


def test_replay_refuses_an_unrecorded_request_instead_of_inventing_an_answer(
    tmp_path: Path,
) -> None:
    (tmp_path / "manifest.json").write_text(json.dumps({"entries": {}}), encoding="utf-8")
    with pytest.raises(AiRequestError, match="no recorded fixture"):
        FixtureTransport(tmp_path).request("POST", "http://x/v1/chat/completions", {"fresh": True})


# ------------------------------------------------------------------ the guard


def test_the_guard_connection_reads_and_cannot_write(tmp_path: Path) -> None:
    db = tmp_path / "family.db"
    writable = sqlite3.connect(db)
    writable.execute("CREATE TABLE person (id TEXT PRIMARY KEY)")
    writable.execute("INSERT INTO person VALUES ('P-1')")
    writable.commit()
    writable.close()

    readonly = open_read_only(db)
    assert readonly.execute("SELECT id FROM person").fetchall()[0][0] == "P-1"
    for statement in (
        "INSERT INTO person VALUES ('P-2')",
        "UPDATE person SET id='X'",
        "DELETE FROM person",
    ):
        with pytest.raises(sqlite3.OperationalError):
            readonly.execute(statement)


def test_open_read_only_refuses_to_invent_a_missing_database(tmp_path: Path) -> None:
    with pytest.raises(sqlite3.OperationalError):
        open_read_only(tmp_path / "never-created.db")


def test_the_ai_package_imports_nothing_that_could_write() -> None:
    """Boundary (SPEC §6 rule 1): ai/ may see domain and nothing internal that writes.

    AST-enforced rather than review-enforced, because a future import is invisible in a diff
    of another file while this test fails in the same commit.
    """
    forbidden_packages = {"storage", "evidence", "app", "capture", "providers"}
    for source in AI_ROOT.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            targets: list[str] = []
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                targets = [node.module]
            for target in targets:
                parts = target.split(".")
                if parts[0] == "genealogy_pro":
                    assert len(parts) > 1 and parts[1] not in forbidden_packages, (
                        f"{source.name} imports {target}: the AI layer may not reach writers"
                    )
                if source.name != "guard.py":
                    assert parts[0] != "sqlite3", f"{source.name} touches sqlite3 directly"


# ------------------------------------------------------------------ malformed answers
#
# SPEC §11 names these as the mandatory contract tests for the bridge: a server that answers
# 200 with a body that is not the shape it promised must be refused, not quietly accepted. Each
# case below is a real shape a real server can return — a truncated stream, a model that answers
# with `null`, an embeddings endpoint that returns fewer vectors than were asked for.


class _Canned:
    """A transport that returns one fixed body, so a test can hand the client a specific answer."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[tuple[str, str, Any]] = []

    def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
        self.calls.append((method, url, payload))
        return self.answer


def test_chat_refuses_an_empty_message_list_before_touching_the_server() -> None:
    transport = _Canned({"choices": [{"message": {"content": "should never be read"}}]})
    client = ChatClient(transport)

    with pytest.raises(AiRequestError, match="at least one message"):
        client.chat([], model="m", budget=budget_from_context(8192))

    assert transport.calls == []


def test_chat_refuses_an_answer_with_no_choices(server: str) -> None:
    """A 200 whose body has no `choices` is not an answer; treating it as one would turn a server
    hiccup into an empty transcription the researcher believes."""
    client = ChatClient(_Canned({"id": "cmpl-2", "model": "m"}))

    with pytest.raises(AiProtocolError, match="no choices"):
        client.chat(
            [{"role": "user", "content": "transcribe"}], model="m", budget=budget_from_context(8192)
        )


def test_chat_refuses_a_choice_whose_content_is_not_text() -> None:
    client = ChatClient(_Canned({"choices": [{"message": {"role": "assistant", "content": None}}]}))

    with pytest.raises(AiProtocolError, match="no message content"):
        client.chat(
            [{"role": "user", "content": "transcribe"}], model="m", budget=budget_from_context(8192)
        )


def test_embedding_a_empty_list_of_texts_is_a_no_op() -> None:
    """No text means no vectors, and there is nothing for the server to be asked about."""
    transport = _Canned({"data": []})

    assert ChatClient(transport).embed([], model="m") == ()
    assert transport.calls == []


def test_embeddings_refuse_an_entry_that_is_not_a_vector() -> None:
    client = ChatClient(_Canned({"data": [{"index": 0, "embedding": "0.5,0.25"}]}))

    with pytest.raises(AiProtocolError, match="not a list of numbers"):
        client.embed(["one name"], model="m")


def test_embeddings_refuse_a_short_answer() -> None:
    """Silently returning fewer vectors than were asked for would make a similarity search compare
    a name against nothing and report a score anyway."""
    client = ChatClient(_Canned({"data": [{"index": 0, "embedding": [0.1, 0.2]}]}))

    with pytest.raises(AiProtocolError, match="asked for 2 embeddings, got 1"):
        client.embed(["a", "b"], model="m")


class _CatalogTransport:
    """Answers the model catalog with a body that includes an entry no model can be."""

    def __init__(self, entries: list[Any]) -> None:
        self.entries = entries

    def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
        if url.endswith("/api/v0/models") or url.endswith("/v1/models"):
            return {"data": self.entries}
        raise AssertionError(f"unexpected call to {url}")


def test_a_catalog_entry_with_no_name_is_not_reported_as_a_model() -> None:
    """A server that lists a row without an id has not named anything. Reporting it as a model
    would let `gpro ai preflight` tell the researcher to enable something that does not exist."""
    result = preflight(
        "http://127.0.0.1:1234/v1",
        transport=_CatalogTransport([{"id": "real-model", "state": "loaded"}, {"state": "loaded"}]),
    )

    assert result.available
    assert [model.model_id for model in result.selected_models()] == ["real-model"]


def test_a_second_recording_adds_to_the_manifest_it_already_wrote(tmp_path: Path) -> None:
    """A recording is a library, not a one-off dump: the second answer has to be added to the
    index the first created, or `gpro ai replay` would only ever find the last request."""
    directory = tmp_path / "fixtures"
    transport = RecordingTransport(_Canned({"data": [{"id": "m", "state": "loaded"}]}), directory)

    transport.request("GET", "http://127.0.0.1:1234/api/v0/models")
    transport.request("POST", "http://127.0.0.1:1234/v1/chat/completions", {"model": "m"})

    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["entries"]) == 2


def test_a_catalog_row_that_is_not_an_object_is_not_a_model() -> None:
    """The native endpoint answers with a bare list. A row that is not an object names nothing,
    and counting it as a model would make `gpro ai preflight` recommend something that is not
    there."""
    result = preflight("http://127.0.0.1:1234/v1", transport=_Canned(["not a model", None]))

    assert not result.available


def test_a_server_with_only_embedding_models_has_no_chat_model_to_offer() -> None:
    """Vision and embeddings are not the same thing as a chat model. Preflight must not pick an
    embedding model as the thing that transcribes a page (SPEC §6 rule 5 says nothing runs at all
    when the capability is absent)."""
    result = preflight(
        "http://127.0.0.1:1234/v1",
        transport=_Canned([{"id": "embed-only", "type": "embeddings", "state": "loaded"}]),
    )

    assert result.available
    assert result.chat_model is None
    assert result.embeddings_model is not None


def test_embeddings_refuse_an_answer_that_is_not_a_data_list() -> None:
    """A server that answers `{"error": ...}` with status 200 has not produced vectors; treating
    that as an empty result would make a similarity search silently score nothing."""
    client = ChatClient(_Canned({"message": "no data here"}))

    with pytest.raises(AiProtocolError, match="no data list"):
        client.embed(["a name"], model="m")


def test_a_200_that_is_not_json_is_a_protocol_error_not_a_crash(server: str) -> None:
    """SPEC §11's contract row names malformed JSON explicitly.

    A proxy page served with status 200 is not a model answer. Returning `None` and letting the
    caller index into it would turn a server hiccup into an AttributeError somewhere deeper,
    which is the failure mode the contract exists to prevent.
    """
    with pytest.raises(AiProtocolError, match="was not JSON"):
        HttpTransport().request("GET", f"{server}/not-json")


def test_a_boolean_context_is_not_a_context() -> None:
    """True is an int in Python; a boolean is not a stated window."""
    fallback = _from_native(
        {"id": "m", "loaded_context_length": True, "max_context_length": 131072}
    )
    assert fallback is not None and fallback.context_length == 131072
    only_bool = _from_native({"id": "m", "loaded_context_length": True})
    assert only_bool is not None and only_bool.context_length is None

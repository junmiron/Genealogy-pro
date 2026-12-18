"""Task 1.19: the Strata probe — capabilities a gateway proves, not capabilities it advertises.

Strata has no native model catalog like LM Studio's `/api/v0/models`. It answers three unrelated
questions, and this module reads each from where it actually lives: `/v1/models` says what is
loaded, `/api/engine` says how much context that model was configured with, and vision is settled
by sending a picture and seeing whether the model described it. The second is a claim the server
can make; the third is a demonstration. SPEC §6 §1 forbids claiming a capability the server did not
report, and a field the gateway never wrote is not a report.
"""

from __future__ import annotations

import json
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from genealogy_pro.ai.lmstudio import AiRequestError, HttpTransport, ModelCapabilities
from genealogy_pro.ai.strata import (
    _PROBE_PNG,
    _VISION_PROBE_EXPECTED,
    _VISION_PROBE_TEXT,
    DEFAULT_BASE_URL,
    ENV_BASE_URL,
    _answer_content,
    _choose_context,
    _context_from_engine,
    _context_from_listing_entry,
    _engine_is_running,
    _ListedModel,
    _models_from_listing,
    _solid_pixel_png,
    base_url_from_env,
    preflight,
    vision_probe,
)
from genealogy_pro.ai.transcription import MAX_TRANSCRIPTION_TOKENS, transcription_budget


def _png_chunks(data: bytes) -> list[tuple[str, bytes]]:
    """Walk a PNG's chunk list without a decoder: signature, then (tag, bytes) until IEND."""
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    body, chunks = data[8:], []
    while body:
        length = int.from_bytes(body[:4], "big")
        tag = body[4:8].decode("ascii")
        payload = body[8 : 8 + length]
        crc = int.from_bytes(body[8 + length : 12 + length], "big")
        assert crc == zlib.crc32(tag.encode("ascii") + payload) & 0xFFFFFFFF, (
            f"{tag} chunk is corrupt"
        )
        chunks.append((tag, payload))
        body = body[12 + length :]
    return chunks


class _StrataStub(BaseHTTPRequestHandler):
    """A gateway shaped like Strata: a listing, an engine config, a chat that can or cannot look."""

    models: ClassVar[list[str]] = ["q2_0"]
    listing_entries: ClassVar[list[dict[str, Any]] | None] = None
    engine: ClassVar[dict[str, Any]] = {
        "engine": {"running": True},
        "expert": [{"id": "ctx.length", "value": "128K"}],
    }
    engine_unreachable: ClassVar[bool] = False
    vision_reply: ClassVar[str | None] = "Red"
    embeddings: ClassVar[bool] = False

    def do_GET(self) -> None:  # BaseHTTPRequestHandler API
        if self.path == "/v1/models":
            entries = (
                type(self).listing_entries
                if type(self).listing_entries is not None
                else [{"id": m, "object": "model"} for m in type(self).models]
            )
            self._json({"object": "list", "data": entries})
        elif self.path == "/api/engine":
            if type(self).engine_unreachable:
                self.send_error(404, "no engine endpoint on this gateway")
                return
            self._json(type(self).engine)
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", 0))
        body: dict[str, Any] = json.loads(self.rfile.read(length) or b"{}")
        messages = body.get("messages") or []
        content = messages[0]["content"] if messages else ""
        if isinstance(content, list) and any(part.get("image_url") for part in content):
            if type(self).vision_reply is None:
                self.send_error(409, "this instance was started without a vision encoder")
                return
            self._json(
                {
                    "model": body.get("model", ""),
                    "choices": [
                        {"message": {"role": "assistant", "content": type(self).vision_reply}}
                    ],
                }
            )
            return
        if self.path == "/v1/embeddings":
            if not type(self).embeddings:
                self.send_error(404, "No route for POST /v1/embeddings")
                return
            self._json({"data": [{"embedding": [0.1, 0.2]} for _ in body["input"]]})
            return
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
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _StrataStub)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    thread.join(timeout=5)


# ------------------------------------------------------------------ the probe's own bytes


def test_the_probe_image_is_a_real_png_a_decoder_can_read() -> None:
    """The claim 'show the model a pixel' needs the pixel to exist."""
    chunks = dict(_png_chunks(_PROBE_PNG))
    width, height, depth, colour = struct.unpack(">IIBB", chunks["IHDR"][:10])
    assert (width, height, depth, colour) == (1, 1, 8, 2)
    assert _solid_pixel_png(0, 255, 0) != _PROBE_PNG  # the colour is in the bytes, not in the name


def test_the_probe_asks_for_the_one_thing_the_probe_picture_can_answer() -> None:
    """A probe whose question does not match its picture proves nothing."""
    assert "colour" in _VISION_PROBE_TEXT.lower()
    assert _VISION_PROBE_EXPECTED == "red"


# ------------------------------------------------------------------ configuration


def test_base_url_defaults_and_strips_a_trailing_v1() -> None:
    assert base_url_from_env({}) == DEFAULT_BASE_URL
    root = base_url_from_env({ENV_BASE_URL: "http://127.0.0.1:9000/v1/"})
    assert root == "http://127.0.0.1:9000"


# ------------------------------------------------------------------ what preflight can know


def test_a_loaded_model_is_reported_with_the_context_the_engine_configured(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_StrataStub, "engine", {"expert": [{"id": "ctx.length", "value": "128K"}]})
    result = preflight(server, transport=HttpTransport())
    assert result.available
    assert result.chat_model == "q2_0"
    assert result.models[0].context_length == 131072  # 128 * 1024, not "128K" as a string


def test_vision_is_reported_only_when_the_model_describes_the_picture(server: str) -> None:
    result = preflight(server, transport=HttpTransport())
    vision = result.vision_model
    assert vision is not None and vision.vision
    assert result.note is None  # nothing was refused, so there is nothing to caveat


def test_a_gateway_that_refuses_the_image_reports_no_vision_with_the_refusal(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_StrataStub, "vision_reply", None)
    result = preflight(server, transport=HttpTransport())
    assert result.available  # the server is up; only this one capability is absent
    assert result.vision_model is None
    assert "vision refused" in (result.note or "")
    assert "409" in (result.note or "")  # the named reason, not a shrug


def test_a_model_that_answers_but_cannot_read_is_not_credited_with_vision(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_StrataStub, "vision_reply", "I cannot see images")
    result = preflight(server, transport=HttpTransport())
    assert result.vision_model is None
    assert "did not read the probe pixel" in (result.note or "")


def test_embeddings_are_claimed_only_when_the_endpoint_answers(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert preflight(server, transport=HttpTransport()).models[0].embeddings is False
    monkeypatch.setattr(_StrataStub, "embeddings", True)
    assert preflight(server, transport=HttpTransport()).models[0].embeddings


def test_a_reachable_gateway_with_nothing_loaded_says_so_without_claiming_a_model(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_StrataStub, "models", [])
    result = preflight(server, transport=HttpTransport())
    assert result.available
    assert result.models == ()
    assert result.chat_model is None
    assert "no model is loaded" in (result.note or "")


def test_a_dead_strata_port_is_a_named_state_with_a_fix_not_an_exception() -> None:
    result = preflight("http://127.0.0.1:1", transport=HttpTransport(), timeout=1.0)
    assert not result.available
    assert result.reason and "127.0.0.1" in result.reason
    assert result.guidance and "Strata" in result.guidance
    assert "GPRO_STRATA_BASE_URL" in result.guidance


def test_a_gateway_answering_in_an_unknown_shape_is_unavailable_not_assumed_healthy(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(HttpTransport, "request", lambda self, *a, **k: {"unexpected": True})
    result = preflight(server, transport=HttpTransport())
    assert not result.available
    assert "shape" in (result.reason or "")


# ---------------------------------------------------------------- the parsing, arc by arc


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (None, None),
        ({}, None),
        ({"expert": "not a list"}, None),
        ({"expert": [{"id": "ctx.length", "value": 4096}]}, 4096),
        ({"expert": [{"id": "ctx.length", "value": True}]}, None),
        ({"expert": [{"id": "ctx.length", "value": 0}]}, None),
        ({"expert": [{"id": "ctx.length", "value": "1.5M"}]}, 1572864),
        ({"expert": [{"id": "ctx.length", "value": "128k"}]}, 131072),
        ({"expert": [{"id": "ctx.length", "value": "banana"}]}, None),
        ({"expert": [{"id": "other", "value": "128K"}]}, None),
        ({"expert": ["not a dict"]}, None),
    ],
)
def test_the_engine_context_is_read_only_when_it_says_a_number(
    payload: Any, expected: int | None
) -> None:
    assert _context_from_engine(payload) == expected


def test_an_unreachable_engine_config_is_reported_as_unknown_context(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gateway lists a model but its engine endpoint is gone.

    Context length is a number the budget is built from. Guessing it when the server did not say
    it would let the corridor promise more than the model can hold, so the report names the gap
    instead of filling it (SPEC 6 rule 1).
    """
    monkeypatch.setattr(_StrataStub, "engine_unreachable", True)
    result = preflight(server, transport=HttpTransport())

    assert result.available
    assert result.note is not None and "context length unknown" in result.note
    assert "/api/engine" in result.note


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        ({"meta": {"n_ctx": 131072}}, 131072),
        ({"context_length": 262144}, 262144),
        ({"meta": {"n_ctx": 65536}, "context_length": 262144}, 65536),
        ({"meta": {"n_ctx": "bad"}, "context_length": 262144}, 262144),
        ({"meta": {"n_ctx": True}, "context_length": 262144}, 262144),
        ({"meta": "not a dict", "context_length": 262144}, 262144),
        ({"context_length": "128K"}, None),
        ({"context_length": "262144"}, None),
        ({"context_length": 128.0}, None),
        ({"context_length": 0}, None),
        ({"context_length": -1}, None),
        ({"context_length": True}, None),
        ({}, None),
    ],
)
def test_a_listing_entry_states_its_context_or_says_nothing(
    entry: dict[str, Any], expected: int | None
) -> None:
    """n_ctx is the loaded window and wins; only a positive non-boolean int is a statement."""
    assert _context_from_listing_entry(entry) == expected


def test_the_listing_context_is_used_when_the_engine_cannot_state_one(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_StrataStub, "engine_unreachable", True)
    monkeypatch.setattr(_StrataStub, "listing_entries", [{"id": "m", "meta": {"n_ctx": 131072}}])
    result = preflight(server, transport=HttpTransport())

    assert result.models[0].context_length == 131072
    assert "context length read from /v1/models where stated" in (result.note or "")
    assert "/api/engine unreachable" in (result.note or "")
    assert (
        transcription_budget(result.models[0].context_length).response_reserve
        == MAX_TRANSCRIPTION_TOKENS
    )


def test_the_listing_context_sizes_the_budget_when_the_engine_is_unreachable(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The delta spec's first scenario: 262144 from the listing reaches the reserve."""
    monkeypatch.setattr(_StrataStub, "engine_unreachable", True)
    monkeypatch.setattr(_StrataStub, "listing_entries", [{"id": "m", "context_length": 262144}])
    result = preflight(server, transport=HttpTransport())

    assert result.models[0].context_length == 262144
    assert "context length read from /v1/models where stated" in (result.note or "")
    assert (
        transcription_budget(result.models[0].context_length).response_reserve
        == MAX_TRANSCRIPTION_TOKENS
    )


def test_the_context_note_comes_before_the_vision_note(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The note is one joined string; order is part of what the operator reads."""
    monkeypatch.setattr(_StrataStub, "engine_unreachable", True)
    monkeypatch.setattr(_StrataStub, "listing_entries", [{"id": "m", "context_length": 65536}])
    monkeypatch.setattr(_StrataStub, "vision_reply", None)
    note = preflight(server, transport=HttpTransport()).note or ""

    assert note.index("context length read") < note.index("vision refused")


def test_an_engine_that_answers_without_a_context_falls_back_to_the_listing(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_StrataStub, "engine", {"expert": []})
    monkeypatch.setattr(_StrataStub, "listing_entries", [{"id": "m", "context_length": 262144}])
    result = preflight(server, transport=HttpTransport())

    assert result.models[0].context_length == 262144
    assert "reported no usable ctx.length" in (result.note or "")
    assert (
        transcription_budget(result.models[0].context_length).response_reserve
        == MAX_TRANSCRIPTION_TOKENS
    )


def test_the_engine_context_wins_over_the_listing(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        _StrataStub,
        "engine",
        {"engine": {"running": True}, "expert": [{"id": "ctx.length", "value": 32768}]},
    )
    monkeypatch.setattr(
        _StrataStub, "listing_entries", [{"id": "a", "context_length": 262144}, {"id": "b"}]
    )
    result = preflight(server, transport=HttpTransport())

    assert [m.context_length for m in result.models] == [32768, 32768]
    assert "context length" not in (result.note or "")


def test_a_smaller_listing_context_lowers_the_response_reserve(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_StrataStub, "engine_unreachable", True)
    monkeypatch.setattr(_StrataStub, "listing_entries", [{"id": "m", "context_length": 4096}])
    result = preflight(server, transport=HttpTransport())

    assert result.models[0].context_length == 4096
    assert transcription_budget(result.models[0].context_length).response_reserve == 1024


ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ({"engine": {"running": True}}, True),
        ({"engine": {"running": False}}, False),
        ({"engine": {}}, False),
        ({"engine": {"running": "true"}}, False),
        ({"expert": []}, False),
        (None, False),
    ],
)
def test_a_running_engine_is_a_typed_statement(answer: Any, expected: bool) -> None:
    assert _engine_is_running(answer) == expected


@pytest.mark.parametrize(
    "case",
    [
        {
            "engine": {
                "engine": {"running": False},
                "expert": [{"id": "ctx.length", "value": 131072}],
            },
            "listing": [{"id": "m", "context_length": 32768}],
            "expected": 32768,
            "note": "the smaller of /api/engine and context_length",
        },
        {
            "engine": {
                "engine": {"running": False},
                "expert": [{"id": "ctx.length", "value": 32768}],
            },
            "listing": [{"id": "m", "context_length": 262144}],
            "expected": 32768,
            "note": "the smaller of /api/engine and context_length",
        },
        {
            "engine": {
                "engine": {"running": False},
                "expert": [{"id": "ctx.length", "value": 131072}],
            },
            "listing": [{"id": "m", "meta": {"n_ctx": 65536}}],
            "expected": 65536,
            "note": "meta.n_ctx",
        },
        {
            "engine": {"expert": [{"id": "ctx.length", "value": 131072}]},
            "listing": [{"id": "m", "context_length": 32768}],
            "expected": 32768,
            "note": "the smaller of /api/engine and context_length",
        },
    ],
    ids=["engine-above-listing", "engine-below-listing", "runtime-window", "no-running-flag"],
)
def test_a_pending_engine_context_is_not_trusted_over_the_listing(
    server: str, monkeypatch: pytest.MonkeyPatch, case: dict[str, Any]
) -> None:
    monkeypatch.setattr(_StrataStub, "engine", case["engine"])
    monkeypatch.setattr(_StrataStub, "listing_entries", case["listing"])
    result = preflight(server, transport=HttpTransport())

    assert result.models[0].context_length == case["expected"]
    assert case["note"] in (result.note or "")


def test_an_engine_only_value_that_is_pending_is_reported_as_unconfirmed(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        _StrataStub,
        "engine",
        {"engine": {"running": False}, "expert": [{"id": "ctx.length", "value": 131072}]},
    )
    result = preflight(server, transport=HttpTransport())

    assert result.models[0].context_length == 131072
    assert "unconfirmed /api/engine" in (result.note or "")


def test_the_recorded_engine_answer_is_pending_so_the_listing_wins() -> None:
    """The recorded Strata engine says running is false while it states 128K."""
    fixture = json.loads((ROOT / "tests/fixtures/llm/strata.json").read_text(encoding="utf-8"))
    answer = next(
        call["answer"]
        for call in fixture["calls"]
        if str(call.get("url", "")).endswith("/api/engine")
    )
    listed = _ListedModel(
        capabilities=ModelCapabilities(
            model_id="m", loaded=True, context_length=32768, vision=False, embeddings=False
        ),
        n_ctx=None,
        context_length=32768,
    )

    assert _engine_is_running(answer) is False
    assert _context_from_engine(answer) == 131072
    assert _choose_context(listed, 131072, False)[0] == 32768


def test_listing_context_is_kept_per_entry(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_StrataStub, "engine_unreachable", True)
    monkeypatch.setattr(
        _StrataStub, "listing_entries", [{"id": "a", "meta": {"n_ctx": 65536}}, {"id": "b"}]
    )
    result = preflight(server, transport=HttpTransport())

    assert {m.model_id: m.context_length for m in result.models} == {"a": 65536, "b": None}


@pytest.mark.parametrize("value", ["128K", 0, -1, True, None])
def test_a_listing_context_that_is_not_a_positive_integer_is_not_a_context(
    server: str, monkeypatch: pytest.MonkeyPatch, value: object
) -> None:
    entry = {"id": "m"} if value is None else {"id": "m", "context_length": value}
    monkeypatch.setattr(_StrataStub, "engine_unreachable", True)
    monkeypatch.setattr(_StrataStub, "listing_entries", [entry])
    result = preflight(server, transport=HttpTransport())

    assert result.models[0].context_length is None
    assert "context length unknown" in (result.note or "")


def test_a_listing_entry_that_is_not_a_model_is_skipped_not_invented() -> None:
    models = _models_from_listing({"data": [{"id": "ok"}, {"no_id": 1}, "string", None]})
    assert models is not None
    assert [m.capabilities.model_id for m in models] == ["ok"]
    assert models[0].capabilities.vision is False
    assert models[0].capabilities.context_length is None


def test_a_listing_with_no_data_key_is_not_a_listing() -> None:
    assert _models_from_listing({"data": "not a list"}) is None
    assert _models_from_listing([]) is None


def test_answer_content_reports_only_text_the_reply_actually_carried() -> None:
    for shape in (
        None,
        {},
        {"choices": []},
        {"choices": [{}]},
        {"choices": [{"message": {}}]},
        {"choices": [{"message": {"content": 7}}]},
        {"choices": "not a list"},
    ):
        assert _answer_content(shape) is None, f"{shape!r} carries no text and must report none"
    assert _answer_content({"choices": [{"message": {"content": "ok"}}]}) == "ok"


def test_a_warming_up_instance_is_asked_twice_before_it_is_called_blind(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty reply is not the same evidence as a refusal, so it is retried once.

    The stub counts attempts: the first chat returns no content, the second answers. A single
    attempt would have reported `vision: False` for a model that can see.
    """
    attempts: list[str] = []

    class _Warming(BaseHTTPRequestHandler):
        def do_POST(self):
            attempts.append("x")
            content = None if len(attempts) == 1 else "Red"
            raw = json.dumps(
                {"model": "q2_0", "choices": [{"message": {"content": content}}]}
            ).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Warming)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        reply = vision_probe(
            HttpTransport(), f"http://127.0.0.1:{httpd.server_address[1]}", "q2_0", timeout=5.0
        )
        assert reply == "Red"
        assert len(attempts) == 2
    finally:
        httpd.shutdown()
        thread.join(timeout=5)


def test_a_probe_request_that_fails_is_not_swallowed_into_a_false(server: str) -> None:
    """The probe raises; the caller is the place that decides what a refusal means.

    Otherwise `vision_probe` would return None for both "the server said no" and "the network died",
    and preflight would report a capability gap where there is only a connection problem.
    """
    with pytest.raises(AiRequestError):
        vision_probe(HttpTransport(), "http://127.0.0.1:1", "q2_0", timeout=1.0)


def test_a_context_of_zero_is_not_a_context(server: str) -> None:
    """`0K` is not 0 tokens of room; treating it as one would size a budget from nothing."""
    assert _context_from_engine({"expert": [{"id": "ctx.length", "value": "0K"}]}) is None


def test_a_probe_answered_twice_with_nothing_is_reported_as_no_vision(server: str) -> None:
    """The retry has an exit. Two empty answers means we have no evidence, not a guess."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _SilentGateway)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        assert (
            vision_probe(
                HttpTransport(), f"http://127.0.0.1:{httpd.server_address[1]}", "q2_0", timeout=5.0
            )
            is None
        )
        result = preflight(f"http://127.0.0.1:{httpd.server_address[1]}", transport=HttpTransport())
        assert result.available and result.vision_model is None
        assert "did not read the probe pixel" in (result.note or "")
    finally:
        httpd.shutdown()
        thread.join(timeout=5)


class _SilentGateway(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/v1/models":
            self._json({"object": "list", "data": [{"id": "q2_0"}]})
        elif self.path == "/api/engine":
            self._json({"expert": []})
        else:
            self.send_error(404)

    def do_POST(self):
        self._json({"model": "q2_0", "choices": [{"message": {"content": ""}}]})

    def _json(self, payload):
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass

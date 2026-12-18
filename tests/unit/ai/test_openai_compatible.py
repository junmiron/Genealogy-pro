"""The generic OpenAI-compatible backend: the listing answers, no vendor endpoint is asked."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar

import pytest

from genealogy_pro.ai import openai_compatible
from genealogy_pro.ai.lmstudio import HttpTransport


class _Gateway(BaseHTTPRequestHandler):
    """A plain OpenAI-compatible server: listing, chat, embeddings, and nothing else."""

    requested: ClassVar[list[str]] = []

    def do_GET(self) -> None:  # BaseHTTPRequestHandler API
        type(self).requested.append(self.path)
        if self.path == "/v1/models":
            self._json({"object": "list", "data": [{"id": "q2_0", "meta": {"n_ctx": 65536}}]})
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        type(self).requested.append(self.path)
        length = int(self.headers.get("content-length", 0))
        self.rfile.read(length)
        if self.path == "/v1/chat/completions":
            self._json({"choices": [{"message": {"content": "Red"}}]})
        elif self.path == "/v1/embeddings":
            self._json({"data": [{"embedding": [0.1]}]})
        else:
            self.send_error(404)

    def _json(self, payload: Any) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture()
def server() -> Any:
    _Gateway.requested = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Gateway)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    thread.join(timeout=5)


def test_base_url_defaults_and_strips_a_trailing_v1() -> None:
    assert openai_compatible.base_url_from_env({}) == openai_compatible.DEFAULT_BASE_URL
    root = openai_compatible.base_url_from_env(
        {openai_compatible.ENV_BASE_URL: "http://127.0.0.1:9000/v1/"}
    )
    assert root == "http://127.0.0.1:9000"


def test_a_generic_gateway_is_probed_without_a_vendor_endpoint(server: str) -> None:
    result = openai_compatible.preflight(server, transport=HttpTransport())

    assert result.available
    assert result.models[0].context_length == 65536
    assert result.models[0].vision is True
    assert result.models[0].embeddings is True
    assert result.note is None
    assert "/api/engine" not in _Gateway.requested


def test_a_dead_generic_port_is_a_named_state_not_an_exception() -> None:
    result = openai_compatible.preflight("http://127.0.0.1:1", timeout=1.0)

    assert not result.available
    assert result.reason and "127.0.0.1" in result.reason
    assert result.guidance and openai_compatible.ENV_BASE_URL in result.guidance

"""The cloud backend: bearer auth to the configured host, HTTPS rule, key never echoed."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from genealogy_pro.ai import cloud
from genealogy_pro.ai.cloud import CloudConfig, load_config, preflight, validate_config
from genealogy_pro.ai.lmstudio import Preflight

SECRET = "sk-cloud-secret-123"


class _CloudStub(BaseHTTPRequestHandler):
    seen_auth: ClassVar[list[str]] = []
    paths: ClassVar[list[str]] = []

    def do_GET(self) -> None:  # BaseHTTPRequestHandler API
        type(self).paths.append(self.path)
        type(self).seen_auth.append(self.headers.get("Authorization", ""))
        if self.path == "/v1/models":
            self._json(
                {
                    "object": "list",
                    "data": [
                        {"id": "cloud-8b", "context_length": 32768},
                        {"id": "other-model", "context_length": 8192},
                    ],
                }
            )
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        type(self).paths.append(self.path)
        type(self).seen_auth.append(self.headers.get("Authorization", ""))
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
    _CloudStub.seen_auth = []
    _CloudStub.paths = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _CloudStub)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    thread.join(timeout=5)


def _config(root: str, *, key: str = SECRET, model: str = "cloud-8b") -> CloudConfig:
    return CloudConfig(base_url=root, model=model, api_key=key)


def test_bearer_token_is_sent_only_to_the_configured_host_and_model_is_filtered(
    server: str,
) -> None:
    result = preflight(config=_config(server))

    assert result.available is True
    assert [m.model_id for m in result.models] == ["cloud-8b"]
    assert result.models[0].context_length == 32768
    assert result.models[0].vision is True
    assert result.models[0].embeddings is True
    assert _CloudStub.seen_auth and set(_CloudStub.seen_auth) == {f"Bearer {SECRET}"}


def test_key_is_hidden_from_repr_reports_and_failures(server: str) -> None:
    cfg = _config(server, key=SECRET)
    assert SECRET not in repr(cfg)
    result = preflight(config=cfg)
    assert SECRET not in repr(result)
    no_key = preflight(config=_config(server, key=""))
    assert not no_key.available and no_key.reason and "API key" in no_key.reason
    dead = preflight(config=_config("http://127.0.0.1:1"), timeout=1.0)
    assert isinstance(dead, Preflight) and not dead.available
    assert SECRET not in (dead.reason or "") and SECRET not in (dead.guidance or "")


def test_validation_enforces_https_missing_key_and_model() -> None:
    assert validate_config(CloudConfig()) is not None
    assert "HTTPS" in (validate_config(CloudConfig("http://example.com", "m", "k")) or "")
    assert validate_config(CloudConfig("http://127.0.0.1:8080", "m", "k")) is None
    assert validate_config(CloudConfig("https://example.com", "", "k")) is not None
    assert validate_config(CloudConfig("https://example.com", "m", "")) is not None
    assert "HTTPS" in (validate_config(CloudConfig("ftp://example.com", "m", "k")) or "")


def test_configured_model_missing_from_listing_is_reported(server: str) -> None:
    result = preflight(config=_config(server, model="not-there"))
    assert not result.available
    assert result.reason and "not-there" in result.reason
    assert SECRET not in result.reason


def test_settings_and_env_supply_the_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GPRO_DESKTOP_HOME", str(tmp_path / "home"))
    monkeypatch.delenv(cloud.ENV_BASE_URL, raising=False)
    monkeypatch.delenv(cloud.ENV_MODEL, raising=False)
    monkeypatch.delenv(cloud.ENV_API_KEY, raising=False)
    from genealogy_pro.app.settings import SettingsStore  # noqa: PLC0415 - app bridge test

    store = SettingsStore()
    store.set_cloud("https://provider.example/v1", "model-x")
    cfg = load_config({})
    assert cfg.base_url == "https://provider.example"
    assert cfg.model == "model-x"
    assert cfg.api_key == ""
    overrides = load_config({cloud.ENV_MODEL: "env-model", cloud.ENV_API_KEY: "env-key"})
    assert overrides.model == "env-model"
    assert overrides.api_key == "env-key"

"""HTTP, rate-limit and cache behavior shared by provider connectors."""

import io
from collections.abc import Mapping
from email.message import Message
from urllib.error import HTTPError

import pytest

from genealogy_pro.providers.base import (
    ProviderProtocolError,
    ProviderUnavailableError,
    RateLimit,
)
from genealogy_pro.providers.http import (
    CachedJsonClient,
    HttpResponse,
    RateLimiter,
    UrllibJsonTransport,
)


class FakeTransport:
    def __init__(self, responses: list[HttpResponse]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, Mapping[str, str]]] = []

    def get_json(self, url: str, *, headers: Mapping[str, str], timeout: float) -> HttpResponse:
        self.calls.append((url, headers))
        assert timeout > 0
        return self.responses.pop(0)


def test_rate_limiter_sleeps_when_the_bucket_is_empty() -> None:
    now = 0.0

    def clock() -> float:
        return now

    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)
        nonlocal now
        now += seconds

    limiter = RateLimiter(
        RateLimit(requests_per_second=2.0, burst=1),
        clock=clock,
        sleep=fake_sleep,
    )
    limiter.acquire()
    limiter.acquire()
    assert slept == [0.5]


def test_client_applies_user_agent_and_caches_success() -> None:
    transport = FakeTransport([HttpResponse(200, {"ok": True})])
    client = CachedJsonClient(
        transport,
        RateLimit(requests_per_second=10, burst=10, user_agent="GPRO-test"),
        cache_ttl_seconds=10,
    )
    first = client.get("https://example.test/a")
    second = client.get("https://example.test/a")
    assert first.payload == {"ok": True}
    assert second is first
    assert client.request_count == 1
    assert transport.calls == [("https://example.test/a", {"user-agent": "GPRO-test"})]


def test_client_does_not_cache_errors() -> None:
    transport = FakeTransport(
        [HttpResponse(500, {"error": "upstream"}), HttpResponse(200, {"ok": True})]
    )
    client = CachedJsonClient(transport, RateLimit(requests_per_second=10, burst=10))
    assert client.get("https://example.test/a").status == 500
    assert client.get("https://example.test/a").status == 200
    assert client.request_count == 2


def http_error(code: int, raw: bytes) -> HTTPError:
    return HTTPError(
        "https://example.test",
        code,
        "provider error",
        Message(),
        io.BytesIO(raw),
    )


def test_transport_translates_network_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(*args, **kwargs):
        raise OSError("unreachable")

    monkeypatch.setattr("genealogy_pro.providers.http.urlopen", fake_urlopen)
    with pytest.raises(ProviderUnavailableError, match="could not reach"):
        UrllibJsonTransport().get_json("https://example.test", headers={}, timeout=1)


def test_transport_parses_json_error_bodies(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(*args, **kwargs):
        raise http_error(404, b'{"error_code":2}')

    monkeypatch.setattr("genealogy_pro.providers.http.urlopen", fake_urlopen)
    response = UrllibJsonTransport().get_json("https://example.test", headers={}, timeout=1)
    assert response == HttpResponse(status=404, payload={"error_code": 2})


def test_transport_rejects_non_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(*args, **kwargs):
        raise http_error(200, b"not json")

    monkeypatch.setattr("genealogy_pro.providers.http.urlopen", fake_urlopen)
    with pytest.raises(ProviderProtocolError, match="did not return UTF-8 JSON"):
        UrllibJsonTransport().get_json("https://example.test", headers={}, timeout=1)

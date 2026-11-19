"""HTTP plumbing for archive providers.

The connector code never calls ``urlopen`` directly. Transport, rate limiting and caching are
explicit seams so contract tests can prove that polite public-archive behavior exists even while
the deterministic suite remains offline.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from threading import RLock
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .base import (
    JsonValue,
    ProviderProtocolError,
    ProviderUnavailableError,
    RateLimit,
)


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status: int
    payload: JsonValue


class HttpTransport(Protocol):
    def get_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout: float,
    ) -> HttpResponse: ...


class UrllibJsonTransport:
    """GETs one JSON endpoint using urllib. No third-party HTTP dependency."""

    def get_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout: float,
    ) -> HttpResponse:
        request = Request(url, method="GET")
        request.add_header("accept", "application/json")
        for name, value in headers.items():
            request.add_header(name, value)
        try:
            with urlopen(request, timeout=timeout) as response:
                raw = response.read()
                status = int(response.status)
        except HTTPError as error:
            raw = error.read()
            status = int(error.code)
        except (URLError, OSError) as error:
            raise ProviderUnavailableError(f"could not reach {url}: {error}") from error

        try:
            parsed: JsonValue = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as error:
            raise ProviderProtocolError(f"{url} did not return UTF-8 JSON") from error
        return HttpResponse(status=status, payload=parsed)


class RateLimiter:
    """Token bucket sized by the provider's published ceiling."""

    def __init__(
        self,
        limit: RateLimit,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._limit = limit
        self._clock = clock
        self._sleep = sleep
        self._tokens = float(limit.burst)
        self._last = clock()
        self._lock = RLock()

    def acquire(self) -> None:
        with self._lock:
            self._refill()
            if self._tokens < 1:
                wait = (1 - self._tokens) / self._limit.requests_per_second
                if wait > 0:
                    self._sleep(wait)
                self._refill()
            if self._tokens < 1:
                raise ProviderUnavailableError(
                    f"rate limiter cannot admit a request at {self._limit.requests_per_second}/s"
                )
            self._tokens -= 1

    def _refill(self) -> None:
        now = self._clock()
        elapsed = max(0.0, now - self._last)
        self._last = now
        capacity = float(self._limit.burst)
        self._tokens = min(
            capacity,
            self._tokens + elapsed * self._limit.requests_per_second,
        )


class CachedJsonClient:
    """Read-only JSON GET with provider politeness and a short cache."""

    def __init__(
        self,
        transport: HttpTransport,
        rate_limit: RateLimit,
        *,
        cache_ttl_seconds: float = 3600.0,
        timeout: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._transport = transport
        self._rate_limit = rate_limit
        self._timeout = timeout
        self._clock = clock
        self._cache_ttl_seconds = cache_ttl_seconds
        self._limiter = RateLimiter(rate_limit, clock=clock)
        self._cache: dict[str, tuple[float, HttpResponse]] = {}
        self._request_count = 0

    def get(self, url: str) -> HttpResponse:
        cached = self._cache.get(url)
        if cached is not None and cached[0] > self._clock():
            return cached[1]

        self._limiter.acquire()
        response = self._transport.get_json(
            url,
            headers={"user-agent": self._rate_limit.user_agent},
            timeout=self._timeout,
        )
        self._request_count += 1
        if 200 <= response.status < 300:
            self._cache[url] = (self._clock() + self._cache_ttl_seconds, response)
        return response

    @property
    def request_count(self) -> int:
        return self._request_count

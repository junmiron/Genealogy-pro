"""Assisted-search sessions: one browser, one source, one user, one thread.

The browser is the source's own page, opened only where the access profile permits it. Every
request is checked against the hosts the recipe declares, the session dies after five minutes or
at the first ending, and nothing from a challenge is kept: the image is relayed, the answer is
typed into the page, and the closing context discards both.

Playwright's sync API is bound to one thread, so all browser work runs on a single worker thread
and the public methods only submit to it.
"""

from __future__ import annotations

import base64
import contextlib
import secrets
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar
from urllib.parse import urlsplit

from genealogy_pro.providers.browser import assisted_permitted
from genealogy_pro.providers.recipes.base import Challenge, PageKind, Recipe, SearchQuery

SESSION_TIMEOUT_SECONDS: float = 300.0
#: How long one page may take before Playwright gives up; the caller sees an error, not a hang.
PAGE_TIMEOUT_MS: int = 20_000

#: A page that is not the source's own is refused, but data/blob URLs carry the relayed image.
_INERT_SCHEMES: frozenset[str] = frozenset({"data", "about", "blob"})

ChallengeKind = Literal["image", "widget", "unknown"]

_T = TypeVar("_T")


class AssistedSearchError(RuntimeError):
    """Anything that ends a search badly; the message is shown to the user."""


class BrowserUnavailable(AssistedSearchError):
    pass


class SourceNotPermitted(AssistedSearchError):
    pass


class SessionLimitReached(AssistedSearchError):
    pass


class SessionNotFound(AssistedSearchError):
    pass


class SessionExpired(AssistedSearchError):
    pass


class HostNotAllowed(AssistedSearchError):
    pass


@dataclass(frozen=True, slots=True)
class ChallengeView:
    """The challenge as the browser draws it: a relayed picture, or a kind it cannot relay."""

    kind: ChallengeKind
    image: str | None
    note: str


@dataclass(frozen=True, slots=True)
class SearchView:
    """One read of the session: what the page is, and what it yielded."""

    session_id: str
    kind: PageKind
    message: str
    challenge: ChallengeView | None = None
    rows: str = ""


@dataclass
class _Session:
    id: str
    recipe: Recipe
    allowed_hosts: frozenset[str]
    expires_at: float
    playwright: Any
    browser: Any
    context: Any
    page: Any
    blocked_hosts: list[str] = field(default_factory=list)


def _launch(headless: bool) -> tuple[Any, Any]:
    """The real browser. Imported here so the module loads without the assisted extra."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415 - optional dependency

    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(headless=headless)
    return playwright, browser


def _host_of(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme in _INERT_SCHEMES:
        return None
    return parts.hostname


class AssistedSearchManager:
    """At most one live session, with an unguessable id and a fixed lifetime."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        timeout: float = SESSION_TIMEOUT_SECONDS,
        launcher: Callable[[bool], tuple[Any, Any]] = _launch,
    ) -> None:
        self._clock = clock
        self._timeout = timeout
        self._launcher = launcher
        self._lock = threading.RLock()
        self._session: _Session | None = None
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="assisted-search")

    # -- public API -----------------------------------------------------------------

    def start(
        self,
        recipe: Recipe,
        query: SearchQuery,
        *,
        method: str,
        headless: bool = True,
    ) -> SearchView:
        """Open the source, fill the search and read the first page."""
        if not assisted_permitted(method):
            raise SourceNotPermitted(
                f"the source's method is {method!r}; only an assisted, installed source "
                "may be searched in the app"
            )
        with self._lock:
            self._expire()
            if self._session is not None:
                raise SessionLimitReached("another assisted search is still open")
            return self._submit(self._start_on_thread, recipe, query, headless)

    def status(self, session_id: str) -> SearchView:
        with self._lock:
            session = self._require(session_id)
            return self._submit(self._view_on_thread, session)

    def answer(self, session_id: str, answer: str) -> SearchView:
        """Type the user's captcha answer into the same page and read what comes back."""
        with self._lock:
            session = self._require(session_id)
            return self._submit(self._answer_on_thread, session, answer)

    def close(self, session_id: str) -> None:
        with self._lock:
            session = self._require(session_id)
            self._session = None
            self._submit(self._close_on_thread, session)

    def shutdown(self) -> None:
        """Close whatever is open; safe to call when nothing is."""
        with self._lock:
            if self._session is not None:
                session, self._session = self._session, None
                self._submit(self._close_on_thread, session)
        self._worker.shutdown(wait=False)

    # -- internals ------------------------------------------------------------------

    def _submit(self, fn: Callable[..., _T], *args: object, **kwargs: object) -> _T:
        return self._worker.submit(fn, *args, **kwargs).result()

    def _expire(self) -> None:
        session = self._session
        if session is not None and self._clock() >= session.expires_at:
            self._session = None
            self._submit(self._close_on_thread, session)
            raise SessionExpired("the assisted search expired after five minutes")

    def _require(self, session_id: str) -> _Session:
        self._expire()
        session = self._session
        if session is None or session.id != session_id:
            raise SessionNotFound("no open assisted search has that id")
        return session

    def _start_on_thread(self, recipe: Recipe, query: SearchQuery, headless: bool) -> SearchView:
        playwright, browser = self._launcher(headless)
        session: _Session | None = None
        try:
            context = browser.new_context()
            session = _Session(
                id=secrets.token_urlsafe(24),
                recipe=recipe,
                allowed_hosts=frozenset(recipe.allowed_hosts),
                expires_at=self._clock() + self._timeout,
                playwright=playwright,
                browser=browser,
                context=context,
                page=context.new_page(),
            )
            self._session = session
            session.page.set_default_timeout(PAGE_TIMEOUT_MS)
            context.route("**/*", lambda route: self._guard(session, route))
            session.page.goto(recipe.search_url(query), wait_until="domcontentloaded")
            recipe.fill(session.page, query)
            recipe.submit(session.page)
            session.page.wait_for_load_state("domcontentloaded")
            return self._read(session)
        except AssistedSearchError:
            if session is not None:
                self._session = None
                self._close_on_thread(session)
            else:
                _stop(playwright, browser)
            raise
        except Exception as exc:  # a browser error is a failed search, never a crash
            blocked = session.blocked_hosts if session is not None else []
            if session is not None:
                self._session = None
                self._close_on_thread(session)
            else:
                _stop(playwright, browser)
            if blocked:
                raise HostNotAllowed(
                    f"the search tried to leave the source's hosts: {blocked[0]}"
                ) from exc
            raise AssistedSearchError(str(exc)) from exc

    def _guard(self, session: _Session, route: Any) -> None:  # noqa: ANN401 - Playwright Route
        """Refuse every request to a host the recipe did not declare."""
        host = _host_of(route.request.url)
        if host is None or host in session.allowed_hosts:
            route.continue_()
            return
        session.blocked_hosts.append(route.request.url)
        route.abort()

    def _check_hosts(self, session: _Session) -> None:
        current = _host_of(session.page.url)
        if session.blocked_hosts or (current is not None and current not in session.allowed_hosts):
            offender = session.blocked_hosts[0] if session.blocked_hosts else session.page.url
            self._session = None
            self._close_on_thread(session)
            raise HostNotAllowed(f"the search tried to leave the source's hosts: {offender}")

    def _view_on_thread(self, session: _Session) -> SearchView:
        return self._read(session)

    def _read(self, session: _Session) -> SearchView:
        self._check_hosts(session)
        kind = session.recipe.classify(session.page)
        challenge: ChallengeView | None = None
        if kind == "challenge":
            found = session.recipe.challenge(session.page)
            if found is not None:
                challenge = self._challenge_view(session, found)
        rows = session.recipe.rows(session.page) if kind == "results" else ""
        view = SearchView(
            session_id=session.id,
            kind=kind,
            message=_message(kind),
            challenge=challenge,
            rows=rows,
        )
        if kind in {"results", "no_results", "blocked", "unrecognized"}:
            self._session = None
            self._close_on_thread(session)
        return view

    def _challenge_view(self, session: _Session, challenge: Challenge) -> ChallengeView:
        if challenge.kind == "image" and challenge.image_selector:
            element = session.page.locator(challenge.image_selector).first
            picture = base64.b64encode(element.screenshot()).decode("ascii")
            return ChallengeView(kind="image", image=picture, note=challenge.note)
        return ChallengeView(kind=challenge.kind, image=None, note=challenge.note)

    def _answer_on_thread(self, session: _Session, answer: str) -> SearchView:
        challenge = session.recipe.challenge(session.page)
        if challenge is None or not challenge.input_selector or not challenge.submit_selector:
            raise AssistedSearchError(
                "this page has no captcha with a text answer; use a visible window or paste"
            )
        session.page.locator(challenge.input_selector).first.fill(answer)
        session.page.locator(challenge.submit_selector).first.click()
        session.page.wait_for_load_state("domcontentloaded")
        return self._read(session)

    def _close_on_thread(self, session: _Session) -> None:
        _stop(session.playwright, session.browser, session.context)


def _stop(
    playwright: Any,  # noqa: ANN401 - Playwright objects, optional extra
    browser: Any,  # noqa: ANN401
    context: Any | None = None,  # noqa: ANN401
) -> None:
    """Close the context, the browser and the driver; one failure does not skip the rest."""
    for teardown in (
        context.close if context is not None else None,
        browser.close,
        playwright.stop,
    ):
        if teardown is None:
            continue
        with contextlib.suppress(Exception):
            teardown()


def _message(kind: PageKind) -> str:
    if kind == "results":
        return "the results were read"
    if kind == "no_results":
        return "the source found nothing for this search"
    if kind == "challenge":
        return "the source asks for a captcha"
    if kind == "blocked":
        return "the source refused the browser; the item stays manual"
    return "the page was not recognized: a failure, not an empty result"

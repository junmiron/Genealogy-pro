"""The assisted-search session against local fixture pages -- no live site involved.

Host limits, the captcha relay, the timeout and cleanup are only real in a real Chromium, so this
browser-tier file proves them there. The CEMLA recipe is exercised on synthetic pages modelled on
the structure the audit saw, holding invented passengers.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from genealogy_pro.app import assisted as assisted_module
from genealogy_pro.app.assisted import (
    AssistedSearchError,
    AssistedSearchManager,
    HostNotAllowed,
    SessionExpired,
    SessionLimitReached,
    SessionNotFound,
    SourceNotPermitted,
)
from genealogy_pro.providers.recipes import cemla
from genealogy_pro.providers.recipes.base import SearchQuery
from genealogy_pro.review.arrivals import parse_arrivals

#: A 1x1 transparent PNG, enough for the captcha element to have something to screenshot.
PNG: bytes = bytes.fromhex(
    "89504e470d0a1a0a0000000d494844520000000100000001080600000"
    "01f15c4890000000a49444154789c63000100000500010d0a2db4000000"
    "0049454e44ae426082"
)

SEARCH_HTML = """<html><body>
<form method="get" action="/search">
  <input name="Lastname"><input name="Name">
  <img class="bd-captcha" src="/captcha.png" alt="captcha">
  <input name="Captcha">
  <button type="submit">Buscar</button>
</form></body></html>"""

RESULTS_HTML = """<html><body><table class="results">
<tr><th>Apellido</th><th>Nombre</th><th>Edad</th><th>Lugar de Nacimiento</th>
<th>Fecha de Arribo</th><th>Barco</th><th>Puerto</th></tr>
<tr><td>MIRON</td><td>ARNOLDO</td><td>19</td><td>PONTEVEDRA</td>
<td>1903/05/28</td><td>CAP ROCA</td><td>VIGO</td></tr>
<tr><td>MIRON</td><td>AURORA</td><td>8</td><td>PONTEVEDRA</td>
<td>1903/05/28</td><td>CAP ROCA</td><td>VIGO</td></tr>
</table></body></html>"""

EMPTY_HTML = "<html><body><p>No se encontraron resultados para su búsqueda.</p></body></html>"
BLOCKED_HTML = "<html><body><h1>Access Denied</h1></body></html>"
WEIRD_HTML = "<html><body><p>Un formulario distinto.</p></body></html>"
WIDGET_HTML = """<html><body>
<div id="captcha-widget">Complete the challenge</div></body></html>"""


class _Pages(BaseHTTPRequestHandler):
    """One local source: a search form with a captcha, results, empty, blocked and odd pages."""

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        query = parse_qs(parts.query)
        if parts.path == "/captcha.png":
            self._send(PNG, "image/png")
            return
        if parts.path == "/redirect":
            port = self.server.server_address[1]
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{port}/search")
            self.end_headers()
            return
        fixed = {
            "/results": RESULTS_HTML,
            "/empty": EMPTY_HTML,
            "/blocked": BLOCKED_HTML,
            "/weird": WEIRD_HTML,
            "/widget": WIDGET_HTML,
        }
        if parts.path in fixed:
            self._send(fixed[parts.path].encode("utf-8"), "text/html")
            return
        answered = query.get("Captcha", [""])[0] == "1234"
        self._send((RESULTS_HTML if answered else SEARCH_HTML).encode("utf-8"), "text/html")

    def _send(self, data: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture()
def base() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Pages)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        thread.join(timeout=5)


class FixtureRecipe:
    """CEMLA's page functions, opened against the local fixture instead of the real host."""

    source_id = "fixture"
    allowed_hosts = ("127.0.0.1",)

    def __init__(self, base: str) -> None:
        self.base = base

    def search_url(self, _query: SearchQuery) -> str:
        return f"{self.base}/search"

    fill = staticmethod(cemla.fill)
    classify = staticmethod(cemla.classify)
    challenge = staticmethod(cemla.challenge)
    submit = staticmethod(cemla.submit)
    rows = staticmethod(cemla.rows)


@pytest.fixture()
def manager() -> Iterator[AssistedSearchManager]:
    instance = AssistedSearchManager()
    try:
        yield instance
    finally:
        instance.shutdown()


def _recipe_at(base: str, path: str) -> FixtureRecipe:
    class DirectRecipe(FixtureRecipe):
        def search_url(self, _query: SearchQuery) -> str:
            return f"{base}{path}"

    return DirectRecipe(base)


def test_a_search_relays_the_captcha_and_reads_the_rows(
    manager: AssistedSearchManager, base: str
) -> None:
    view = manager.start(FixtureRecipe(base), SearchQuery(surname="Miron"), method="assisted")

    assert view.kind == "challenge"
    assert view.challenge is not None
    assert view.challenge.kind == "image"
    assert view.challenge.image is not None, "the captcha is relayed as a picture"

    done = manager.answer(view.session_id, "1234")

    assert done.kind == "results"
    parsed = parse_arrivals(done.rows)
    assert len(parsed.rows) == 2, "the rows reach the same reader as pasted results"
    # The ending closed the session: nothing is left to read or keep.
    with pytest.raises(SessionNotFound):
        manager.status(view.session_id)


def test_a_redirect_to_another_host_is_refused(manager: AssistedSearchManager, base: str) -> None:
    with pytest.raises(HostNotAllowed):
        manager.start(_recipe_at(base, "/redirect"), SearchQuery(surname="M"), method="assisted")

    # The refusal cleaned up: the next search opens normally.
    view = manager.start(FixtureRecipe(base), SearchQuery(surname="M"), method="assisted")
    assert view.kind == "challenge"
    manager.close(view.session_id)


def test_the_session_expires_after_five_minutes(base: str) -> None:
    now = [1000.0]
    instance = AssistedSearchManager(clock=lambda: now[0])
    try:
        view = instance.start(FixtureRecipe(base), SearchQuery(surname="M"), method="assisted")
        now[0] += 301
        with pytest.raises(SessionExpired):
            instance.status(view.session_id)
        with pytest.raises(SessionNotFound):
            instance.status(view.session_id)
    finally:
        instance.shutdown()


def test_one_session_at_a_time(manager: AssistedSearchManager, base: str) -> None:
    first = manager.start(FixtureRecipe(base), SearchQuery(surname="M"), method="assisted")
    with pytest.raises(SessionLimitReached):
        manager.start(FixtureRecipe(base), SearchQuery(surname="M"), method="assisted")
    manager.close(first.session_id)


def test_a_manual_source_never_opens_a_browser(base: str) -> None:
    launched: list[bool] = []
    instance = AssistedSearchManager(
        launcher=lambda headless: launched.append(headless) or (None, None)
    )
    with pytest.raises(SourceNotPermitted):
        instance.start(FixtureRecipe(base), SearchQuery(surname="M"), method="manual")
    assert launched == []


def test_a_widget_challenge_is_not_relayed_and_can_reopen_visibly(base: str) -> None:
    requested: list[bool] = []

    def launcher(headless: bool) -> tuple[object, object]:
        requested.append(headless)
        return assisted_module._launch(headless=True)

    instance = AssistedSearchManager(launcher=launcher)
    try:
        view = instance.start(
            _recipe_at(base, "/widget"), SearchQuery(surname="M"), method="assisted"
        )
        assert view.kind == "challenge"
        assert view.challenge is not None
        assert view.challenge.kind == "widget"
        assert view.challenge.image is None
        with pytest.raises(AssistedSearchError):
            instance.answer(view.session_id, "anything")

        instance.close(view.session_id)
        instance.start(
            _recipe_at(base, "/widget"), SearchQuery(surname="M"), method="assisted", headless=False
        )
        assert requested == [True, False], "the visible-window fallback asks for a headed browser"
    finally:
        instance.shutdown()


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("/results", "results"),
        ("/empty", "no_results"),
        ("/blocked", "blocked"),
        ("/weird", "unrecognized"),
        ("/search", "challenge"),
    ],
)
def test_each_page_is_classified(
    manager: AssistedSearchManager, base: str, path: str, kind: str
) -> None:
    view = manager.start(_recipe_at(base, path), SearchQuery(surname="M"), method="assisted")
    assert view.kind == kind

"""The audit script observes and stops -- tested on local fixture pages, never on the network.

Every page here is served from a localhost fixture server, and the browser stand-in turns the
served HTML into the same `PageObservation` the Playwright observer produces. What is tested is
the script's discipline: a forbidding source is not contacted, a captcha or login marker stops
the walk for that source, a 403 is recorded rather than retried, robots.txt is read and
reported, and requests are spaced.
"""

from __future__ import annotations

import json
import sys
import threading
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_sources import (  # noqa: E402
    TEST_GIVEN_NAME,
    TEST_SURNAME,
    PageObservation,
    audit_pack,
    audit_source,
    fetch_robots,
    observe_html,
)


class _Handler(SimpleHTTPRequestHandler):
    requested: ClassVar[list[str]] = []

    def do_GET(self) -> None:  # BaseHTTPRequestHandler API
        type(self).requested.append(self.path)
        if self.path == "/403.html":
            body = b"<html><title>Forbidden</title><body>no</body></html>"
            self.send_response(403)
            self.send_header("content-type", "text/html")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture()
def site(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    """A local fixture site with the pages every case names."""
    pages = tmp_path / "site"
    pages.mkdir()
    (pages / "plain.html").write_text(
        '<html><title>Search</title><body><form action="/search" method="get">'
        '<input name="apellido"><input name="nombre"></form></body></html>',
        encoding="utf-8",
    )
    (pages / "captcha.html").write_text(
        "<html><title>Buscador</title><body><p>Ingrese el captcha para continuar</p>"
        '<img src="captcha.png"></body></html>',
        encoding="utf-8",
    )
    (pages / "login.html").write_text(
        '<html><title>Acceso</title><body><form action="/login" method="post">'
        '<input name="usuario"><input name="password"></form></body></html>',
        encoding="utf-8",
    )
    (pages / "403.html").write_text("forbidden", encoding="utf-8")
    (pages / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")

    handler = partial(_Handler, directory=str(pages))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", pages
    finally:
        server.shutdown()
        thread.join(timeout=5)


def local_observer(url: str) -> PageObservation:
    """Fetch a localhost fixture page and observe it the way the browser observer would."""
    try:
        with urlopen(url, timeout=10) as answer:  # localhost fixture only
            status, html = answer.status, answer.read().decode("utf-8", errors="replace")
    except HTTPError as error:
        status, html = error.code, error.read().decode("utf-8", errors="replace")
    return observe_html(url, status=status, html=html)


def register(base: str, page: str, **access: object) -> dict[str, object]:
    return {
        "id": "example",
        "name": "Example Register",
        "base_url": f"{base}/{page}",
        "search_url_template": f"{base}/{page}?apellido={{surname}}&nombre={{given_name}}",
        "access": {"checked_on": "2026-12-14", **access},
    }


def test_the_fixed_test_name_is_used_and_never_a_database_name(site: tuple[str, Path]) -> None:
    base, _ = site
    seen: list[str] = []

    def observe(url: str) -> PageObservation:
        seen.append(url)
        return local_observer(url)

    audit_source(register(base, "plain.html"), observe=observe, robots=fetch_robots)

    assert seen
    assert all(TEST_SURNAME in url and TEST_GIVEN_NAME in url for url in seen[1:]) or all(
        TEST_SURNAME in url for url in seen[1:]
    )


def test_a_plain_form_is_recorded(site: tuple[str, Path]) -> None:
    base, _ = site

    report = audit_source(register(base, "plain.html"), observe=local_observer)

    page = report["pages"][-1]
    assert page["status"] == 200
    assert page["forms"][0]["inputs"] == ["apellido", "nombre"]
    assert "stopped_at" not in report


def test_a_captcha_stops_the_source(site: tuple[str, Path]) -> None:
    base, _ = site

    report = audit_source(register(base, "captcha.html"), observe=local_observer)

    assert "captcha" in report["pages"][-1]["markers"]
    assert "stopped_at" in report
    assert "not passed" in report["stopped_at"]


def test_a_login_stops_the_source(site: tuple[str, Path]) -> None:
    base, _ = site

    report = audit_source(register(base, "login.html"), observe=local_observer)

    assert "login" in report["pages"][-1]["markers"]
    assert "stopped_at" in report


def test_a_403_is_recorded_rather_than_retried(site: tuple[str, Path]) -> None:
    base, _ = site
    calls: list[str] = []

    def observe(url: str) -> PageObservation:
        calls.append(url)
        return local_observer(url)

    report = audit_source(register(base, "403.html"), observe=observe)

    assert report["pages"][-1]["status"] == 403
    assert len(calls) == 1  # the search URL was never opened after the block
    assert "stopped_at" in report


def test_robots_is_read_and_reported(site: tuple[str, Path]) -> None:
    base, _ = site

    observed = fetch_robots(f"{base}/plain.html")

    assert observed.status == 200
    assert observed.disallow_all is True
    assert "Disallow: /" in (observed.text or "")


def test_a_forbidding_source_is_not_contacted(site: tuple[str, Path]) -> None:
    base, _ = site
    _Handler.requested = []

    def observe(url: str) -> PageObservation:
        raise AssertionError(f"a forbidding source must not be contacted: {url}")

    report = audit_source(register(base, "plain.html", terms="forbids"), observe=observe)

    assert "skipped" in report
    assert report["skipped"].startswith("the recorded terms forbid")
    assert _Handler.requested == []


def test_requests_are_spaced(site: tuple[str, Path]) -> None:
    base, _ = site
    waits: list[float] = []

    audit_source(
        register(base, "plain.html"),
        observe=local_observer,
        spacing=3.0,
        sleep=waits.append,
    )

    assert waits == [3.0]


def test_audit_pack_writes_a_report_and_edits_no_pack(
    site: tuple[str, Path], tmp_path: Path
) -> None:
    base, _ = site
    packs = tmp_path / "packs"
    (packs / "xx").mkdir(parents=True)
    pack_file = packs / "xx" / "pack.yaml"
    pack_file.write_text(
        yaml.safe_dump(
            {
                "id": "xx",
                "languages": ["es"],
                "record_types": [{"id": "immigration_record", "tier": 1}],
                "open_registers": [
                    register(base, "plain.html"),
                    register(base, "403.html", terms="forbids"),
                ],
            }
        ),
        encoding="utf-8",
    )
    before = pack_file.read_bytes()
    out = tmp_path / "reports"

    path = audit_pack(
        "xx",
        packs_dir=packs,
        out_dir=out,
        observe=local_observer,
        sleep=lambda _seconds: None,
    )

    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["pack"] == "xx"
    assert report["test_name"] == {"surname": TEST_SURNAME, "given_name": TEST_GIVEN_NAME}
    assert len(report["sources"]) == 2
    assert "skipped" in report["sources"][1]
    assert pack_file.read_bytes() == before  # the script never edits a pack

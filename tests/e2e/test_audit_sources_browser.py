"""The audit's real browser observer, against a local page -- no live site involved.

The offline tests in tests/integration stand in for the browser; this one proves the
Playwright path itself works (a local form is opened, its inputs read, no barrier invented).
"""

from __future__ import annotations

import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_sources import observe_with_playwright  # noqa: E402


def test_the_browser_observer_reads_a_local_form(tmp_path: Path) -> None:
    (tmp_path / "form.html").write_text(
        '<html><title>Buscador</title><body><form action="/buscar" method="get">'
        '<input name="apellido"><input name="nombre"></form></body></html>',
        encoding="utf-8",
    )
    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/form.html"
        observed = observe_with_playwright(url)
    finally:
        server.shutdown()
        thread.join(timeout=5)

    assert observed.status == 200
    assert observed.error is None
    assert observed.title == "Buscador"
    assert observed.forms[0]["action"] == "/buscar"
    assert observed.forms[0]["inputs"] == ["apellido", "nombre"]
    assert observed.markers == ()

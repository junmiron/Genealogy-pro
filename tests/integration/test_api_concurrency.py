"""The app shell must answer concurrent reads (Task 1.17; SPEC §13 "UI reads while import writes").

uvicorn dispatches a sync route's dependency on one worker of its thread pool and the route body on
another. A per-request SQLite connection that refuses to cross that boundary is not a theoretical
problem: the dashboard's first paint fetches coverage, the review queue and health at once, and
until the dependency opened the connection with Python's thread guard lifted, 34 of 50 concurrent
requests answered 500 with "SQLite objects created in a thread can only be used in that same
thread".

The second test keeps the exemption scoped: the guard stays on for every other caller, so a CLI
command or a repository that shares one connection across threads is still caught.
"""

from __future__ import annotations

import socket
import sqlite3
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
import uvicorn

from genealogy_pro.app.main import create_app
from genealogy_pro.storage.engine import connect

#: The endpoints a browser hits on first paint, hammered at once.
CONCURRENT_PATHS = ("/api/health", "/api/coverage", "/api/review/queue", "/api/conflicts")
REQUESTS_PER_PATH = 15


def _free_port() -> int:
    """A port the OS has just handed us, so parallel test runs never collide."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
def served_app(tmp_path: Path) -> Iterator[str]:
    """Run the real server on a real socket, then stop it."""
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(tmp_path / "concurrent.db"), host="127.0.0.1", port=port)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.monotonic() + 15.0
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("the test server never bound a port")

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)


def _get(url: str) -> int:
    return httpx.get(url, timeout=10.0).status_code


def test_concurrent_reads_all_answer_without_a_thread_fault(served_app: str) -> None:
    urls = [served_app + path for path in CONCURRENT_PATHS for _ in range(REQUESTS_PER_PATH)]

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(_get, urls))

    assert len(codes) == len(CONCURRENT_PATHS) * REQUESTS_PER_PATH
    failures = sorted(set(codes) - {200})
    assert not failures, f"the API answered {failures} under concurrent load"


def test_a_plain_connection_still_refuses_to_cross_threads(tmp_path: Path) -> None:
    """The guard is off only where the thread pool needs it, not everywhere."""
    conn = connect(tmp_path / "cli.db")
    opener = threading.get_ident()

    def use_from_another_thread() -> None:
        conn.execute("SELECT 1").fetchone()

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(use_from_another_thread).result()
    except sqlite3.ProgrammingError:
        return  # expected: this caller owns its connection, and no other thread may touch it
    finally:
        conn.close()

    pytest.fail(f"one connection reached a thread other than {opener}; SPEC §12 wants that caught")

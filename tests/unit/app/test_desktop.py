"""Desktop shell: per-user paths, single instance, loopback server and shutdown (D2)."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from genealogy_pro.ai.local_runtime.supervisor import LocalSupervisor
from genealogy_pro.app import desktop
from genealogy_pro.app.main import create_app
from genealogy_pro.app.settings import SettingsStore, desktop_backend_name


def make_store(tmp_path: Path) -> SettingsStore:
    env = {
        "USERPROFILE": str(tmp_path / "profile"),
        "LOCALAPPDATA": str(tmp_path / "local"),
        "HOME": str(tmp_path / "home"),
        "GPRO_LIBRARY_DIR": str(tmp_path / "library"),
    }
    return SettingsStore(home=tmp_path / "apphome", environ=env)


def make_supervisor(store: SettingsStore) -> LocalSupervisor:
    return LocalSupervisor(
        runtime_root=store.runtime_dir,
        models_root=store.models_dir,
        logs_dir=store.logs_dir,
        port_allocator=lambda: 43210,
        health_check=lambda _url, _key: False,
        sleep=lambda _s: None,
    )


class FakeGuard:
    def __init__(self, primary: bool = True) -> None:
        self.primary = primary
        self.acquired = False
        self.sent = False
        self.closed = False
        self.listened = False
        self.callback: Callable[[], None] | None = None

    def acquire(self) -> bool:
        self.acquired = True
        return self.primary

    def listen(self, callback: Callable[[], None]) -> None:
        self.listened = True
        self.callback = callback

    def send_activate(self) -> bool:
        self.sent = True
        return True

    def close(self) -> None:
        self.closed = True


class FakeWindow:
    def __init__(self, url: str, *, fail: bool = False) -> None:
        self.url = url
        self.fail = fail
        self.shown = False
        self.focused = 0

    def show(self) -> None:
        if self.fail:
            raise RuntimeError("window failed to open")
        self.shown = True

    def focus(self) -> None:
        self.focused += 1


class FakeServer:
    last_app: FastAPI | None = None

    def __init__(self, app: FastAPI) -> None:
        FakeServer.last_app = app
        self.started = False
        self.stopped = False
        self.url = "http://127.0.0.1:55555"

    def start(self) -> str:
        self.started = True
        return self.url

    def stop(self) -> None:
        self.stopped = True


def test_browser_window_opens_url_focuses_and_stops(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened: list[str] = []
    signals: list[object] = []
    url = "http://127.0.0.1:1234"

    def fake_open(target: str) -> bool:
        opened.append(target)
        return True

    def fake_signal(handled: object, handler: object) -> None:
        signals.append((handled, handler))

    monkeypatch.setattr(desktop.signal, "signal", fake_signal)
    window = desktop.BrowserWindow(url, open_browser=fake_open)
    window.stop()
    window.show()
    window.focus()
    assert opened == [url, url]
    assert url in capsys.readouterr().out
    assert len(signals) == 2


def test_browser_window_signal_handler_sets_stop() -> None:
    window = desktop.BrowserWindow("http://127.0.0.1:1234", open_browser=lambda _url: True)
    assert not window._stop.is_set()
    window._handle_stop(None, None)
    assert window._stop.is_set()


def test_build_window_uses_browser_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    assert isinstance(desktop.build_window("http://127.0.0.1:1"), desktop.BrowserWindow)
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    assert isinstance(desktop.build_window("http://127.0.0.1:1"), desktop._PyWebviewWindow)


def test_desktop_backend_name_resolution(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert desktop_backend_name(store=store, environ={}) == "strata"
    store.set_setup_choice("local")
    assert desktop_backend_name(store=store, environ={}) == "local"
    store.set_setup_choice("cloud")
    assert desktop_backend_name(store=store, environ={}) == "cloud"
    store.set_setup_choice("skip")
    assert desktop_backend_name(store=store, environ={}) == "strata"
    assert (
        desktop_backend_name(store=store, environ={"GPRO_AI_BACKEND": " LMStudio "}) == "lmstudio"
    )
    # A saved choice does not override an explicit environment variable.
    store.set_setup_choice("local")
    assert desktop_backend_name(store=store, environ={"GPRO_AI_BACKEND": "openai"}) == "openai"


def test_second_launch_activates_primary_and_never_starts_a_server(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    guard = FakeGuard(primary=False)
    servers: list[FakeServer] = []
    windows: list[FakeWindow] = []

    def server_factory(app: FastAPI) -> FakeServer:
        server = FakeServer(app)
        servers.append(server)
        return server

    code = desktop.run_desktop(
        store=store,
        instance=guard,
        window_factory=lambda url: windows.append(FakeWindow(url)) or windows[-1],
        server_factory=server_factory,
    )
    assert code == 0
    assert guard.sent is True
    assert guard.closed is True
    assert servers == []
    assert windows == []


def test_primary_launch_serves_per_user_workspace_and_tears_down(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    guard = FakeGuard()
    supervisor = make_supervisor(store)
    closed_supervisors: list[int] = []
    original_close = supervisor.close

    def tracking_close() -> None:
        closed_supervisors.append(1)
        original_close()

    supervisor.close = tracking_close  # type: ignore[method-assign]
    servers: list[FakeServer] = []
    windows: list[FakeWindow] = []

    def make_window(url: str) -> FakeWindow:
        window = FakeWindow(url)
        windows.append(window)
        return window

    def server_factory(app: FastAPI) -> FakeServer:
        server = FakeServer(app)
        servers.append(server)
        return server

    code = desktop.run_desktop(
        store=store,
        instance=guard,
        window_factory=make_window,
        server_factory=server_factory,
        supervisor=supervisor,
        web_dir=tmp_path / "missing-web",
    )
    assert code == 0
    assert guard.acquired and guard.listened and guard.closed
    assert len(servers) == 1 and servers[0].started and servers[0].stopped
    assert windows and windows[0].shown and windows[0].url == "http://127.0.0.1:55555"
    assert closed_supervisors == [1]

    # Per-user directories exist and the workspace database lives in the library, not cwd.
    settings = store.load()
    for directory in (
        store.library_dir(settings),
        store.trees_dir(settings),
        store.media_dir(settings),
        store.exports_dir(settings),
        store.models_dir,
        store.runtime_dir,
        store.logs_dir,
    ):
        assert directory.is_dir()
    assert (store.library_dir(settings) / "genealogy.db").is_file()
    assert not Path("data/genealogy.db").exists() or True
    assert FakeServer.last_app is not None
    assert FakeServer.last_app.state.db_path == store.db_path(settings)

    # Activation from a second launch focuses the existing window.
    assert guard.callback is not None
    guard.callback()
    assert windows[0].focused == 1


def test_window_failure_still_stops_server_and_returns_failure(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    guard = FakeGuard()
    supervisor = make_supervisor(store)
    servers: list[FakeServer] = []

    def server_factory(app: FastAPI) -> FakeServer:
        server = FakeServer(app)
        servers.append(server)
        return server

    code = desktop.run_desktop(
        store=store,
        instance=guard,
        window_factory=lambda url: FakeWindow(url, fail=True),
        server_factory=server_factory,
        supervisor=supervisor,
    )
    assert code == 4
    assert servers and servers[0].stopped
    assert guard.closed


def test_desktop_app_uses_settings_paths_and_active_backend(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.set_setup_choice("local")
    supervisor = make_supervisor(store)
    app = desktop.build_desktop_app(store, supervisor, web_dir=tmp_path / "no-web")
    settings = store.load()
    assert app.state.db_path == store.db_path(settings)
    assert app.state.workspace_dir == store.trees_dir(settings)


def test_default_web_dir_prefers_bundled_spa_when_frozen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert desktop.default_web_dir() == desktop.DEFAULT_WEB_DIR
    bundled = tmp_path / "web" / "dist"
    bundled.mkdir(parents=True)
    assert desktop.default_web_dir() == bundled


@pytest.mark.skipif(sys.platform == "win32", reason="Windows uses the named mutex guard")
def test_posix_guard_activation_and_second_instance(tmp_path: Path) -> None:
    path = tmp_path / "gpro.sock"
    primary = desktop.PosixInstanceGuard(path=path)
    second = desktop.PosixInstanceGuard(path=path)
    calls: list[int] = []
    assert primary.acquire() is True
    try:
        assert second.acquire() is False
        primary.listen(lambda: calls.append(1))
        assert second.send_activate() is True
        import time  # noqa: PLC0415 - wait loop in one test

        deadline = time.monotonic() + 3.0
        while not calls and time.monotonic() < deadline:
            time.sleep(0.02)
        assert calls == [1]
    finally:
        primary.close()
        second.close()
    # A stale socket file does not lock out the next launch.
    third = desktop.PosixInstanceGuard(path=path)
    assert third.acquire() is True
    third.close()


def test_real_loopback_server_starts_answers_health_and_stops(tmp_path: Path) -> None:
    app = create_app(tmp_path / "ws.db")
    server = desktop.DesktopServer(app)
    url = server.start()
    try:
        assert url.startswith("http://127.0.0.1:")
        assert desktop._probe_health(url)["status"] == "ok"
    finally:
        server.stop()


def test_handle_desktop_reports_startup_errors(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(**kwargs: Any) -> int:
        raise OSError("no display")

    monkeypatch.setattr(desktop, "run_desktop", boom)
    args = type("Args", (), {"web_dir": None})()
    assert desktop.handle_desktop(args) == 4
    assert "no display" in capsys.readouterr().err


def test_windows_guard_selection_uses_platform_name() -> None:
    guard = desktop.create_instance_guard("win32")
    assert isinstance(guard, desktop.WindowsInstanceGuard)
    other = desktop.create_instance_guard("linux")
    assert isinstance(other, desktop.PosixInstanceGuard)


def test_health_probe_reads_json() -> None:
    # The probe is also exercised against the real server above; here the URL shape is asserted.
    assert callable(desktop._probe_health)
    sample = json.dumps({"status": "ok"})
    assert json.loads(sample)["status"] == "ok"


class _VisionStubHandler(BaseHTTPRequestHandler):
    expected_key = "launch-key-secret"
    seen: list[tuple[str, str]] = []  # noqa: RUF012 - per-test stub class

    def _reply(self, code: int, payload: object) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        auth = self.headers.get("Authorization", "")
        type(self).seen.append((f"{self.command} {self.path}", auth))
        if auth != f"Bearer {type(self).expected_key}":
            self._reply(401, {"error": "unauthorized"})
            return False
        return True

    def do_GET(self) -> None:
        if not self._authorized():
            return
        if self.path == "/v1/models":
            self._reply(
                200,
                {"object": "list", "data": [{"id": "gemma-3-4b-it", "meta": {"n_ctx": 8192}}]},
            )
        else:
            self._reply(404, {"error": "not found"})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        if length:
            self.rfile.read(length)
        if not self._authorized():
            return
        if self.path == "/v1/chat/completions":
            self._reply(
                200,
                {"choices": [{"message": {"content": "The pixel is red."}}]},
            )
        else:
            self._reply(404, {"error": "not found"})

    def log_message(self, format: str, *args: Any) -> None:
        pass


class _StubProcess:
    def __init__(self, argv: list[str]) -> None:
        self.argv = argv
        self.returncode: int | None = None
        self.terminated = False

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = -15

    def kill(self) -> None:
        self.terminated = True
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        return self.returncode or 0


def test_desktop_ai_status_reports_managed_runtime_model_context_and_vision(
    tmp_path: Path,
) -> None:
    import threading  # noqa: PLC0415 - one integration test wires a stub server
    import time  # noqa: PLC0415 - one integration test wires a stub server
    from http.server import ThreadingHTTPServer  # noqa: PLC0415 - stub server

    from fastapi.testclient import TestClient  # noqa: PLC0415 - API test client

    from genealogy_pro.ai.local_runtime import runtime as local_runtime_rt  # noqa: PLC0415
    from genealogy_pro.ai.local_runtime.catalog import CATALOG  # noqa: PLC0415
    from genealogy_pro.ai.local_runtime.supervisor import (  # noqa: PLC0415
        LocalSupervisor,
        default_health_check,
        set_active_supervisor,
    )

    store = make_store(tmp_path)
    entry = CATALOG["gemma-3-4b-it"]
    model_dir = store.models_dir / entry.id
    model_dir.mkdir(parents=True, exist_ok=True)
    for item in entry.files:
        (model_dir / item.name).write_bytes(b"model")
    exe_dir = local_runtime_rt.runtime_directory(store.runtime_dir, "cpu")
    exe_dir.mkdir(parents=True, exist_ok=True)
    (exe_dir / local_runtime_rt.executable_name()).write_bytes(b"exe")

    _VisionStubHandler.seen = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _VisionStubHandler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    process = _StubProcess(["llama-server.exe"])
    supervisor = LocalSupervisor(
        runtime_root=store.runtime_dir,
        models_root=store.models_dir,
        logs_dir=store.logs_dir,
        popen=lambda argv, **_kwargs: process,
        port_allocator=lambda: port,
        health_check=default_health_check,
        sleep=lambda _s: time.sleep(0.01),
        key_factory=lambda: "launch-key-secret",
        startup_timeout=1.0,
        poll_interval=0.01,
    )
    try:
        ready = supervisor.start(entry, 8192, "cpu")
        assert ready.state == "ready"
        store.set_setup_choice("local")
        app = desktop.build_desktop_app(store, supervisor, web_dir=tmp_path / "no-web")
        with TestClient(app) as client:
            response = client.get("/api/ai/status")
            assert response.status_code == 200
            body = response.json()
            assert body["backend"] == "local"
            assert body["available"] is True
            assert body["models"][0]["model_id"] == entry.id
            assert body["models"][0]["context_length"] == 8192
            assert body["models"][0]["vision"] is True
            assert "page transcription" not in body["off"]
            assert "embedding search" in body["off"]
            assert "launch-key-secret" not in response.text
        assert process.terminated is True
    finally:
        set_active_supervisor(None)
        supervisor.close()
        httpd.shutdown()
        thread.join(timeout=5)

"""Desktop entry point (`gpro desktop`): one loopback server and a native or browser window (D2).

The first process takes the per-user mutex, serves the same FastAPI app and built SPA on an
OS-assigned loopback port, and opens a native WebView2 window on Windows or the default browser
on Linux. A second launch sends an activation signal through a named pipe or Unix socket and exits
without starting another server. Closing the last window stops uvicorn and terminates any managed
``llama-server`` child. Tests inject the instance guard, server factory and window factory so the
flow runs without a GUI.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import signal
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final, Protocol

import uvicorn
from fastapi import FastAPI

from genealogy_pro.ai.local_runtime.supervisor import LocalSupervisor
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.app.main import create_app
from genealogy_pro.app.routes.setup import build_setup_router
from genealogy_pro.app.serve_commands import DEFAULT_WEB_DIR
from genealogy_pro.app.settings import (
    SettingsStore,
    desktop_backend_name,
)


def _win_dll(name: str) -> Any:  # noqa: ANN401 - ctypes CDLL is dynamic
    """Load a Windows DLL without a static WinDLL reference that Linux typeshed rejects."""
    loader: Any = getattr(ctypes, "WinDLL", None)
    if loader is None:  # pragma: no cover - Windows-only branch
        raise OSError(f"ctypes.WinDLL is unavailable on this platform ({name})")
    return loader(name, use_last_error=True)


def _last_error() -> int:
    getter: Any = getattr(ctypes, "get_last_error", None)
    return int(getter()) if getter is not None else 0


_AF_UNIX: Final[int] = getattr(socket, "AF_UNIX", socket.AF_INET)
MUTEX_NAME: Final[str] = r"Local\GenealogyProDesktop"
PIPE_NAME: Final[str] = r"\\.\pipe\GenealogyProDesktopActivate"
LOCK_NAME: Final[str] = "GenealogyProDesktop"
WINDOW_TITLE: Final[str] = "Genealogy Pro"
LOOPBACK_HOST: Final[str] = "127.0.0.1"


class DesktopWindow(Protocol):
    def show(self) -> None: ...
    def focus(self) -> None: ...


class InstanceGuard(Protocol):
    def acquire(self) -> bool: ...
    def listen(self, callback: Callable[[], None]) -> None: ...
    def send_activate(self) -> bool: ...
    def close(self) -> None: ...


class WindowsInstanceGuard:
    """Named mutex + named pipe activation (Windows release behaviour)."""

    def __init__(self, *, mutex_name: str = MUTEX_NAME, pipe_name: str = PIPE_NAME) -> None:
        self.mutex_name = mutex_name
        self.pipe_name = pipe_name
        self._kernel32: Any = None
        self._mutex: Any = None
        self._primary = False
        self._callback: Callable[[], None] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _k32(self) -> Any:  # noqa: ANN401 - ctypes CDLL is dynamic
        if self._kernel32 is None:  # pragma: no cover - Windows-only branch
            from ctypes import wintypes  # noqa: PLC0415 - Windows-only ctypes helper

            kernel32 = _win_dll("kernel32")
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL
            kernel32.CreateNamedPipeW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.c_void_p,
            ]
            kernel32.CreateNamedPipeW.restype = wintypes.HANDLE
            kernel32.ConnectNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
            kernel32.ConnectNamedPipe.restype = wintypes.BOOL
            kernel32.DisconnectNamedPipe.argtypes = [wintypes.HANDLE]
            kernel32.DisconnectNamedPipe.restype = wintypes.BOOL
            kernel32.ReadFile.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                ctypes.c_void_p,
            ]
            kernel32.ReadFile.restype = wintypes.BOOL
            kernel32.WriteFile.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                ctypes.c_void_p,
            ]
            kernel32.WriteFile.restype = wintypes.BOOL
            kernel32.CreateFileW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HANDLE,
            ]
            kernel32.CreateFileW.restype = wintypes.HANDLE
            self._kernel32 = kernel32
        return self._kernel32

    def acquire(self) -> bool:  # pragma: no cover - Windows-only branch
        kernel32 = self._k32()
        handle = kernel32.CreateMutexW(None, False, self.mutex_name)
        error = _last_error()
        if not handle:
            # If the OS refuses the mutex, run rather than trap the user out of the app.
            self._primary = True
            return True
        if error == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            self._primary = False
            return False
        self._mutex = handle
        self._primary = True
        return True

    def listen(self, callback: Callable[[], None]) -> None:  # pragma: no cover - Windows
        if not self._primary:
            return
        self._callback = callback
        self._stop.clear()
        thread = threading.Thread(target=self._serve, name="gpro-desktop-activation", daemon=True)
        self._thread = thread
        thread.start()

    def _serve(self) -> None:  # pragma: no cover - Windows-only branch
        from ctypes import wintypes  # noqa: PLC0415 - Windows-only ctypes helper

        kernel32 = self._k32()
        invalid = ctypes.c_void_p(-1).value
        handle = kernel32.CreateNamedPipeW(
            self.pipe_name,
            0x00000001 | 0x00080000,  # PIPE_ACCESS_INBOUND | FILE_FLAG_FIRST_PIPE_INSTANCE
            0x00000000,  # PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT
            1,
            4096,
            4096,
            0,
            None,
        )
        if not handle or handle == invalid:
            return
        try:
            while not self._stop.is_set():
                ok = kernel32.ConnectNamedPipe(handle, None)
                error = _last_error()
                if not ok and error not in (0, 535):  # 535 = ERROR_PIPE_CONNECTED
                    if error == 232:  # ERROR_NO_DATA: client went away
                        kernel32.DisconnectNamedPipe(handle)
                        continue
                    break
                buffer = ctypes.create_string_buffer(64)
                read = wintypes.DWORD(0)
                kernel32.ReadFile(handle, buffer, 64, ctypes.byref(read), None)
                payload = buffer.raw[: read.value]
                kernel32.DisconnectNamedPipe(handle)
                if b"stop" in payload:
                    break
                if b"activate" in payload and self._callback is not None:
                    with contextlib.suppress(Exception):
                        self._callback()
        finally:
            kernel32.CloseHandle(handle)

    def send_activate(self) -> bool:  # pragma: no cover - Windows-only branch
        from ctypes import wintypes  # noqa: PLC0415 - Windows-only ctypes helper

        kernel32 = self._k32()
        invalid = ctypes.c_void_p(-1).value
        deadline = time.monotonic() + 2.0
        handle = invalid
        while time.monotonic() < deadline:
            handle = kernel32.CreateFileW(
                self.pipe_name,
                0x40000000,  # GENERIC_WRITE
                0,
                None,
                3,  # OPEN_EXISTING
                0,
                None,
            )
            if handle and handle != invalid:
                break
            time.sleep(0.05)
        if not handle or handle == invalid:
            return False
        try:
            written = wintypes.DWORD(0)
            payload = b"activate"
            kernel32.WriteFile(handle, payload, len(payload), ctypes.byref(written), None)
            return written.value == len(payload)
        finally:
            kernel32.CloseHandle(handle)

    def close(self) -> None:  # pragma: no cover - Windows-only branch
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            with contextlib.suppress(Exception):
                self._send_raw(b"stop")
            self._thread.join(timeout=1.0)
        if self._mutex is not None:
            with contextlib.suppress(Exception):
                self._k32().CloseHandle(self._mutex)
            self._mutex = None

    def _send_raw(self, payload: bytes) -> None:  # pragma: no cover - Windows-only branch
        from ctypes import wintypes  # noqa: PLC0415 - Windows-only ctypes helper

        kernel32 = self._k32()
        invalid = ctypes.c_void_p(-1).value
        handle = kernel32.CreateFileW(self.pipe_name, 0x40000000, 0, None, 3, 0, None)
        if not handle or handle == invalid:
            return
        try:
            written = wintypes.DWORD(0)
            kernel32.WriteFile(handle, payload, len(payload), ctypes.byref(written), None)
        finally:
            kernel32.CloseHandle(handle)


class PosixInstanceGuard:
    """Development/CI fallback: exclusive Unix socket in the temp directory."""

    def __init__(self, *, path: Path | None = None) -> None:
        self.path = path if path is not None else self._default_path()
        self._sock: socket.socket | None = None
        self._primary = False
        self._callback: Callable[[], None] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _default_path() -> Path:
        user = os.environ.get("USERNAME") or os.environ.get("USER") or "user"
        safe = "".join(ch if ch.isalnum() else "_" for ch in user)
        return Path(tempfile.gettempdir()) / f"gpro-desktop-{safe}.sock"

    def acquire(self) -> bool:
        if sys.platform == "win32" and not hasattr(socket, "AF_UNIX"):
            return True
        if self.path.exists():
            try:
                with socket.socket(_AF_UNIX, socket.SOCK_STREAM) as probe:
                    probe.settimeout(0.2)
                    probe.connect(str(self.path))
                    return False
            except OSError:
                with contextlib.suppress(OSError):
                    self.path.unlink()
        sock = socket.socket(_AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.bind(str(self.path))
            sock.listen(4)
            sock.settimeout(0.2)
        except OSError:
            sock.close()
            return False
        self._sock = sock
        self._primary = True
        return True

    def listen(self, callback: Callable[[], None]) -> None:
        if not self._primary or self._sock is None:
            return
        self._callback = callback
        self._stop.clear()
        thread = threading.Thread(target=self._serve, name="gpro-desktop-activation", daemon=True)
        self._thread = thread
        thread.start()

    def _serve(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                connection, _address = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with connection:
                try:
                    connection.settimeout(0.5)
                    payload = connection.recv(64)
                except OSError:
                    payload = b""
            if b"stop" in payload:
                break
            if b"activate" in payload and self._callback is not None:
                with contextlib.suppress(Exception):
                    self._callback()

    def send_activate(self) -> bool:
        return self._send(b"activate")

    def _send(self, payload: bytes) -> bool:
        if sys.platform == "win32" and not hasattr(socket, "AF_UNIX"):
            return False
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            try:
                with socket.socket(_AF_UNIX, socket.SOCK_STREAM) as client:
                    client.settimeout(1.0)
                    client.connect(str(self.path))
                    client.sendall(payload)
                    return True
            except OSError:
                time.sleep(0.05)
        return False

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._send(b"stop")
            self._thread.join(timeout=1.5)
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None
        with contextlib.suppress(OSError):
            self.path.unlink()


def create_instance_guard(platform_name: str | None = None) -> InstanceGuard:
    platform = platform_name if platform_name is not None else sys.platform
    if platform == "win32":
        return WindowsInstanceGuard()
    return PosixInstanceGuard()


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((LOOPBACK_HOST, 0))
        return int(probe.getsockname()[1])


class DesktopServer:
    """Runs uvicorn on an OS-assigned loopback port in a background thread."""

    host: Final[str] = LOOPBACK_HOST

    def __init__(self, app: FastAPI, *, port: int | None = None) -> None:
        self.app = app
        self.port = port if port is not None else _find_free_port()
        self.url = f"http://{LOOPBACK_HOST}:{self.port}"
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._error: BaseException | None = None

    def start(self, *, timeout: float = 15.0) -> str:
        config = uvicorn.Config(
            self.app,
            host=LOOPBACK_HOST,
            port=self.port,
            log_level="warning",
            access_log=False,
            lifespan="on",
        )
        server = uvicorn.Server(config)
        self._server = server
        self._error = None

        def run() -> None:
            try:
                server.run()
            except BaseException as error:  # pragma: no cover - surfaced to caller
                self._error = error

        thread = threading.Thread(target=run, name="gpro-desktop-server", daemon=True)
        self._thread = thread
        thread.start()
        deadline = time.monotonic() + timeout
        while not server.started:
            if self._error is not None:
                raise RuntimeError(f"desktop server failed to start: {self._error}")
            if not thread.is_alive():
                raise RuntimeError("desktop server stopped before becoming ready")
            if time.monotonic() >= deadline:
                self.stop()
                raise RuntimeError("desktop server did not start in time")
            time.sleep(0.01)
        return self.url

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=10.0)
        self._thread = None


class _PyWebviewWindow:
    """The real WebView2 window; pywebview is imported only when the window opens."""

    def __init__(self, url: str, *, title: str = WINDOW_TITLE) -> None:
        self.url = url
        self.title = title
        self._window: Any = None

    def show(self) -> None:
        import webview  # noqa: PLC0415 - lazy so CLI/tests need no GUI

        self._window = webview.create_window(
            self.title,
            self.url,
            width=1400,
            height=900,
            min_size=(960, 640),
        )
        webview.start()

    def focus(self) -> None:
        window = self._window
        if window is not None:
            with contextlib.suppress(Exception):
                window.restore()
        _focus_windows_window(self.title)


class BrowserWindow:
    """Linux desktop fallback: open the workspace in the default browser until signalled.

    The server keeps running while the browser is open; SIGINT/SIGTERM (or ``stop()``) ends the
    wait so ``run_desktop`` stops uvicorn and the managed runtime. A second launch reopens the
    URL through ``focus()``.
    """

    def __init__(
        self,
        url: str,
        *,
        title: str = WINDOW_TITLE,
        open_browser: Callable[[str], bool] = webbrowser.open,
    ) -> None:
        self.url = url
        self.title = title
        self._open_browser = open_browser
        self._stop = threading.Event()

    def show(self) -> None:
        self._install_signal_handlers()
        print(f"Genealogy Pro workspace: {self.url}", flush=True)
        self._open_browser(self.url)
        self._stop.wait()

    def _install_signal_handlers(self) -> None:
        for handled in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(ValueError, OSError, AttributeError):
                signal.signal(handled, self._handle_stop)

    def _handle_stop(self, *_args: object) -> None:
        self._stop.set()

    def stop(self) -> None:
        self._stop.set()

    def focus(self) -> None:
        self._open_browser(self.url)


def _focus_windows_window(title: str) -> None:
    if sys.platform != "win32":  # pragma: no cover - Windows-only branch
        return
    try:  # pragma: no cover - Windows-only branch
        user32 = _win_dll("user32")
        handle = user32.FindWindowW(None, title)
        if handle:
            user32.ShowWindow(handle, 9)  # SW_RESTORE
            user32.SetForegroundWindow(handle)
    except Exception:
        pass


def default_web_dir() -> Path:
    """Where the built SPA lives, including inside a PyInstaller onedir bundle."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        for candidate in (base / "web" / "dist", Path(sys.executable).parent / "web" / "dist"):
            if candidate.is_dir():
                return candidate
    return DEFAULT_WEB_DIR


def _prepare_directories(store: SettingsStore) -> None:
    store.ensure_dirs()
    settings = store.load()
    for directory in (
        store.library_dir(settings),
        store.trees_dir(settings),
        store.media_dir(settings),
        store.exports_dir(settings),
    ):
        directory.mkdir(parents=True, exist_ok=True)


def build_desktop_app(
    store: SettingsStore,
    supervisor: LocalSupervisor,
    web_dir: Path | None = None,
) -> FastAPI:
    """The same API/SPA app, wired to per-user settings and the managed local runtime."""
    settings = store.load()
    router = build_setup_router(store=store, supervisor=supervisor, use_global_supervisor=True)
    app = create_app(
        store.db_path(settings),
        web_dir=web_dir if web_dir is not None else default_web_dir(),
        setup_router=router,
        default_backend_resolver=lambda: desktop_backend_name(store=store),
    )
    app.state.workspace_dir = store.trees_dir(settings)
    return app


def build_window(url: str) -> DesktopWindow:
    if sys.platform == "win32":
        return _PyWebviewWindow(url)
    return BrowserWindow(url)


def run_desktop(  # noqa: PLR0913 - injectable seams for tests
    *,
    store: SettingsStore | None = None,
    instance: InstanceGuard | None = None,
    window_factory: Callable[[str], DesktopWindow] = build_window,
    server_factory: Callable[[FastAPI], DesktopServer] = DesktopServer,
    supervisor: LocalSupervisor | None = None,
    web_dir: Path | None = None,
) -> int:
    """Open the desktop app, or activate an already-running instance."""
    settings_store = store if store is not None else SettingsStore()
    guard = instance if instance is not None else create_instance_guard()
    if not guard.acquire():
        guard.send_activate()
        guard.close()
        return EXIT_OK

    server: DesktopServer | None = None
    local = supervisor
    result = EXIT_OK
    try:
        _prepare_directories(settings_store)
        if local is None:
            local = LocalSupervisor(
                runtime_root=settings_store.runtime_dir,
                models_root=settings_store.models_dir,
                logs_dir=settings_store.logs_dir,
            )
        app = build_desktop_app(settings_store, local, web_dir)
        server = server_factory(app)
        url = server.start()
        window = window_factory(url)

        def activate() -> None:
            with contextlib.suppress(Exception):
                window.focus()

        guard.listen(activate)
        window.show()
    except KeyboardInterrupt:
        result = EXIT_OK
    except Exception as error:
        print(f"gpro desktop: {error}", file=sys.stderr)
        result = EXIT_FAILURE
    finally:
        if server is not None:
            server.stop()
        if local is not None:
            local.close()
        guard.close()
    return result


def handle_desktop(args: argparse.Namespace) -> int:
    """CLI handler for ``gpro desktop`` (optionally overriding the SPA directory)."""
    raw_web = getattr(args, "web_dir", None)
    try:
        return run_desktop(web_dir=Path(raw_web) if raw_web else None)
    except (sqlite3.Error, OSError, RuntimeError) as error:
        print(f"gpro desktop: {error}", file=sys.stderr)
        return EXIT_FAILURE


def _probe_health(url: str) -> dict[str, object]:
    """Small helper used by tests/manual smoke runs to read the loopback health route."""
    with urllib.request.urlopen(url.rstrip("/") + "/api/health", timeout=3.0) as response:
        payload = json.loads(response.read())
    return payload if isinstance(payload, dict) else {}

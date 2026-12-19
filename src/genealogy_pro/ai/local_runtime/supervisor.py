"""Supervises one managed ``llama-server`` child process.

The supervisor starts the engine on a free loopback port with a fresh random ``--api-key`` per
launch, polls its ``/v1/models`` endpoint with that key until it is ready, captures stderr to
``logs/runtime.log``, retries at most once and reports every failure as a state with a plain
reason and guidance. Tests inject the process factory, port allocator, health check and clock.
"""

from __future__ import annotations

import contextlib
import json
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final

from genealogy_pro.ai.lmstudio import HttpTransport, Preflight, Transport
from genealogy_pro.ai.local_runtime import runtime
from genealogy_pro.ai.local_runtime.catalog import ModelEntry

LOOPBACK_HOST: Final[str] = "127.0.0.1"
STARTUP_TIMEOUT: Final[float] = 180.0
POLL_INTERVAL: Final[float] = 0.25
STOP_GRACE_SECONDS: Final[float] = 5.0

STATE_NOT_INSTALLED: Final[str] = "not_installed"
STATE_RUNTIME_MISSING: Final[str] = "runtime_missing"
STATE_DOWNLOADING: Final[str] = "downloading"
STATE_STARTING: Final[str] = "starting"
STATE_READY: Final[str] = "ready"
STATE_STOPPED: Final[str] = "stopped"
STATE_FAILED: Final[str] = "failed"

_OOM_MARKERS: Final[tuple[str, ...]] = (
    "out of memory",
    "outofmemory",
    "failed to allocate",
    "cannot allocate",
    "cannot create tensor",
    "ggml_backend_alloc",
    "insufficient memory",
)

_START_FAILURE_GUIDANCE: Final[str] = (
    "Open Settings and retry local AI, or choose Cloud AI or Skip. "
    "The workspace stays available without a model."
)
_DOWNLOAD_GUIDANCE: Final[str] = "Download the local AI files again from Settings."

PopenFactory = Callable[..., Any]


@dataclass(frozen=True, slots=True)
class RuntimeStatus:
    """The runtime state exposed through the setup API; never contains the launch key."""

    state: str = STATE_NOT_INSTALLED
    backend: str | None = None
    model_id: str | None = None
    context: int | None = None
    port: int | None = None
    download_entry: str | None = None
    bytes_received: int = 0
    total_bytes: int = 0
    reason: str | None = None
    guidance: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "state": self.state,
            "backend": self.backend,
            "model_id": self.model_id,
            "context": self.context,
            "port": self.port,
            "download_entry": self.download_entry,
            "bytes_received": self.bytes_received,
            "total_bytes": self.total_bytes,
            "reason": self.reason,
            "guidance": self.guidance,
        }


def default_port_allocator() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((LOOPBACK_HOST, 0))
        return int(probe.getsockname()[1])


def generate_api_key() -> str:
    return secrets.token_urlsafe(32)


def default_health_check(base_url: str, api_key: str) -> bool:
    """Poll ``/v1/models`` with the launch key; an unauthorized or silent server is not ready."""
    request = urllib.request.Request(
        base_url.rstrip("/") + "/v1/models",
        headers={"Authorization": f"Bearer {api_key}", "accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=2.0) as response:
            if int(getattr(response, "status", 200)) != 200:
                return False
            payload = json.loads(response.read())
    except (OSError, ValueError, urllib.error.URLError):
        return False
    data = payload.get("data") if isinstance(payload, dict) else None
    return isinstance(data, list) and len(data) >= 1


def _read_tail(path: Path, limit: int = 8192) -> str:
    try:
        with open(path, "rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - limit))
            return handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def classify_failure(log_text: str, exit_code: int | None) -> tuple[str, str]:
    """Turn stderr output and an exit code into a visible reason and recovery guidance."""
    lowered = log_text.lower()
    if any(marker in lowered for marker in _OOM_MARKERS):
        return (
            "the model did not fit in available memory",
            "Choose a smaller model in AI setup, or choose Cloud AI or Skip. "
            "The workspace stays available without a model.",
        )
    if any(marker in lowered for marker in ("bind", "address already in use", "listen")):
        return (
            "the local AI server could not bind its loopback port"
            + (f" (exit code {exit_code})" if exit_code is not None else ""),
            _START_FAILURE_GUIDANCE,
        )
    return (
        "the local AI server exited during startup"
        + (f" (exit code {exit_code})" if exit_code is not None else ""),
        _START_FAILURE_GUIDANCE,
    )


def _win_job_create() -> int | None:
    """Best-effort Windows Job Object with ``KILL_ON_JOB_CLOSE``; ``None`` off Windows."""
    if sys.platform != "win32":  # pragma: no cover - Windows-only branch
        return None
    try:  # pragma: no cover - Windows-only branch
        import ctypes  # noqa: PLC0415 - Windows-only ctypes helper
        from ctypes import wintypes  # noqa: PLC0415 - Windows-only ctypes helper

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None

        class _IoCounters(ctypes.Structure):
            _fields_ = [
                (name, ctypes.c_ulonglong)
                for name in (
                    "ReadOperationCount",
                    "WriteOperationCount",
                    "OtherOperationCount",
                    "ReadTransferCount",
                    "WriteTransferCount",
                    "OtherTransferCount",
                )
            ]

        class _BasicLimits(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
                ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_void_p),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class _ExtendedLimits(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _BasicLimits),
                ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        ok = kernel32.SetInformationJobObject(
            job,
            9,
            ctypes.byref(limits),
            ctypes.sizeof(limits),
        )
        if not ok:
            kernel32.CloseHandle(job)
            return None
        return int(job)
    except Exception:  # pragma: no cover - defensive
        return None


def _win_job_assign(  # pragma: no cover - Windows-only branch
    job: int,
    process: Any,  # noqa: ANN401 - Popen or test double
) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes  # noqa: PLC0415 - Windows-only ctypes helper
        from ctypes import wintypes  # noqa: PLC0415 - Windows-only ctypes helper

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        handle = getattr(process, "_handle", None)
        if handle is not None:
            kernel32.AssignProcessToJobObject(job, int(handle))
    except Exception:
        pass


def _win_job_close(job: int) -> None:  # pragma: no cover - Windows-only branch
    if sys.platform != "win32":
        return
    try:
        import ctypes  # noqa: PLC0415 - Windows-only ctypes helper
        from ctypes import wintypes  # noqa: PLC0415 - Windows-only ctypes helper

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle(job)
    except Exception:
        pass


def build_command(  # noqa: PLR0913 - the complete argv source
    *,
    executable: Path,
    entry: ModelEntry,
    weights: Path,
    mmproj: Path,
    context: int,
    port: int,
    api_key: str,
    backend: str,
) -> list[str]:
    """The exact ``llama-server`` argv for one supervised launch (D8)."""
    _ = entry
    argv = [
        str(executable),
        "--model",
        str(weights),
        "--mmproj",
        str(mmproj),
        "--host",
        LOOPBACK_HOST,
        "--port",
        str(port),
        "--api-key",
        api_key,
        "-c",
        str(context),
        "-ngl",
        "999",
        "-np",
        "1",
    ]
    if backend == "vulkan":
        argv.extend(["-dev", "Vulkan0"])
    elif backend == "cuda13":
        argv.extend(["--device", "CUDA0"])
    return argv


@dataclass
class _AttemptResult:
    ready: bool
    oom: bool
    reason: str
    guidance: str
    retry: bool = False


class LocalSupervisor:
    """Owns at most one ``llama-server`` child and publishes its state."""

    def __init__(  # noqa: PLR0913 - injectable process, clock and port seams
        self,
        *,
        runtime_root: Path,
        models_root: Path,
        logs_dir: Path,
        popen: PopenFactory = subprocess.Popen,
        port_allocator: Callable[[], int] = default_port_allocator,
        health_check: Callable[[str, str], bool] = default_health_check,
        sleep: Callable[[float], None] = time.sleep,
        key_factory: Callable[[], str] = generate_api_key,
        startup_timeout: float = STARTUP_TIMEOUT,
        poll_interval: float = POLL_INTERVAL,
        stop_grace: float = STOP_GRACE_SECONDS,
    ) -> None:
        self.runtime_root = Path(runtime_root)
        self.models_root = Path(models_root)
        self.logs_dir = Path(logs_dir)
        self._popen = popen
        self._port_allocator = port_allocator
        self._health_check = health_check
        self._sleep = sleep
        self._key_factory = key_factory
        self.startup_timeout = startup_timeout
        self.poll_interval = poll_interval
        self.stop_grace = stop_grace
        self._lock = threading.RLock()
        self._status = RuntimeStatus()
        self._process: Any | None = None
        self._job: int | None = None
        self._api_key: str | None = None
        self._log_path = self.logs_dir / "runtime.log"

    # -- status -----------------------------------------------------------------------------

    @property
    def status(self) -> RuntimeStatus:
        with self._lock:
            return self._status

    @property
    def log_path(self) -> Path:
        return self._log_path

    @property
    def base_url(self) -> str | None:
        with self._lock:
            status = self._status
            if status.state != STATE_READY or status.port is None:
                return None
            return f"http://{LOOPBACK_HOST}:{status.port}"

    @property
    def api_key(self) -> str | None:
        with self._lock:
            if self._status.state != STATE_READY:
                return None
            return self._api_key

    @property
    def headers(self) -> dict[str, str]:
        key = self.api_key
        return {"Authorization": f"Bearer {key}"} if key else {}

    def _update(self, **changes: object) -> RuntimeStatus:
        with self._lock:
            self._status = replace(self._status, **changes)  # type: ignore[arg-type]
            return self._status

    # -- download bookkeeping ---------------------------------------------------------------

    def mark_downloading(
        self, entry_id: str, bytes_received: int = 0, total_bytes: int = 0
    ) -> RuntimeStatus:
        return self._update(
            state=STATE_DOWNLOADING,
            download_entry=entry_id,
            bytes_received=bytes_received,
            total_bytes=total_bytes,
            reason=None,
            guidance=None,
        )

    def update_download(self, bytes_received: int, total_bytes: int) -> RuntimeStatus:
        return self._update(bytes_received=bytes_received, total_bytes=total_bytes)

    def fail(self, reason: str, guidance: str | None = None) -> RuntimeStatus:
        return self._update(
            state=STATE_FAILED,
            reason=reason,
            guidance=guidance or _START_FAILURE_GUIDANCE,
        )

    def mark_stopped(self) -> RuntimeStatus:
        return self._update(state=STATE_STOPPED, port=None, reason=None, guidance=None)

    def _model_paths(self, entry: ModelEntry) -> tuple[Path | None, Path | None]:
        folder = self.models_root / entry.id
        weights = next((item for item in entry.files if item.role == "weights"), None)
        projector = next((item for item in entry.files if item.role == "mmproj"), None)
        weights_path = folder / weights.name if weights is not None else None
        mmproj_path = folder / projector.name if projector is not None else None
        if weights_path is not None and not weights_path.is_file():
            weights_path = None
        if mmproj_path is not None and not mmproj_path.is_file():
            mmproj_path = None
        return weights_path, mmproj_path

    # -- starting ---------------------------------------------------------------------------

    def start(self, entry: ModelEntry, context: int, backend: str) -> RuntimeStatus:
        """Start one server for ``entry``; polls until ready, retrying at most once."""
        with self._lock:
            if (
                self._process is not None
                and self._process.poll() is None
                and self._status.state == STATE_READY
                and self._status.model_id == entry.id
            ):
                return self._status
            self._api_key = None
            self._status = RuntimeStatus(
                state=STATE_STARTING,
                backend=backend,
                model_id=entry.id,
                context=context,
            )

        executable = runtime.installed_executable(self.runtime_root, backend)
        if executable is None:
            return self._update(
                state=STATE_RUNTIME_MISSING,
                reason=f"the local AI engine ({backend}) is not installed",
                guidance="Download the local AI engine in AI setup.",
            )
        weights, mmproj = self._model_paths(entry)
        if weights is None or mmproj is None:
            return self._update(
                state=STATE_NOT_INSTALLED,
                reason=f"the model files for {entry.id} are not downloaded",
                guidance=_DOWNLOAD_GUIDANCE,
            )

        last: _AttemptResult | None = None
        for attempt in range(2):
            key = self._key_factory()
            port = self._port_allocator()
            argv = build_command(
                executable=executable,
                entry=entry,
                weights=weights,
                mmproj=mmproj,
                context=context,
                port=port,
                api_key=key,
                backend=backend,
            )
            with self._lock:
                self._api_key = key
                self._status = replace(
                    self._status, state=STATE_STARTING, port=port, reason=None, guidance=None
                )
            self.logs_dir.mkdir(parents=True, exist_ok=True)
            result = self._run_attempt(argv, port, key, attempt=attempt)
            if result.ready:
                return self._update(
                    state=STATE_READY,
                    port=port,
                    reason=None,
                    guidance=None,
                    download_entry=None,
                    bytes_received=0,
                    total_bytes=0,
                )
            last = result
            if result.oom or not result.retry:
                break
        assert last is not None
        return self._update(
            state=STATE_FAILED,
            port=None,
            reason=last.reason,
            guidance=last.guidance,
        )

    def _run_attempt(self, argv: list[str], port: int, key: str, *, attempt: int) -> _AttemptResult:
        base_url = f"http://{LOOPBACK_HOST}:{port}"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        mode = "ab" if attempt > 0 else "wb"
        process: Any | None = None
        try:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
            with open(self._log_path, mode) as log_handle:
                process = self._popen(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=log_handle,
                    creationflags=creationflags,
                )
        except OSError as error:
            return _AttemptResult(
                ready=False,
                oom=False,
                reason=f"could not start the local AI engine: {error}",
                guidance=_START_FAILURE_GUIDANCE,
            )
        with self._lock:
            self._process = process
            if sys.platform == "win32":  # pragma: no cover - Windows-only branch
                job = _win_job_create()
                if job is not None:
                    _win_job_assign(job, process)
                self._job = job

        deadline = time.monotonic() + self.startup_timeout
        while True:
            if process.poll() is not None:
                break
            if self._health_check(base_url, key):
                return _AttemptResult(ready=True, oom=False, reason="", guidance="")
            if time.monotonic() >= deadline:
                self._terminate_process(process)
                tail = _read_tail(self._log_path)
                if any(marker in tail.lower() for marker in _OOM_MARKERS):
                    reason, guidance = classify_failure(tail, None)
                    return _AttemptResult(False, True, reason, guidance)
                return _AttemptResult(
                    ready=False,
                    oom=False,
                    reason="the local AI server did not become ready in time",
                    guidance=_START_FAILURE_GUIDANCE,
                    retry=False,
                )
            self._sleep(self.poll_interval)

        exit_code = process.poll()
        self._terminate_process(process)
        reason, guidance = classify_failure(_read_tail(self._log_path), exit_code)
        oom = "did not fit" in reason
        return _AttemptResult(ready=False, oom=oom, reason=reason, guidance=guidance, retry=not oom)

    def _terminate_process(self, process: Any) -> None:  # noqa: ANN401 - Popen/fake
        job = self._job
        self._job = None
        if job is not None:
            _win_job_close(job)
        with self._lock:
            if self._process is process:
                self._process = None
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=self.stop_grace)
                except subprocess.TimeoutExpired:
                    process.kill()
                    with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                        process.wait(timeout=self.stop_grace)
            else:
                with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                    process.wait(timeout=0.1)
        except OSError:
            pass

    def stop(self) -> RuntimeStatus:
        """Terminate the child (and job), release its port and report ``stopped``."""
        with self._lock:
            process = self._process
            self._process = None
            job = self._job
            self._job = None
        if process is not None:
            self._terminate_process(process)
        if job is not None:
            _win_job_close(job)
        with self._lock:
            self._api_key = None
            self._status = RuntimeStatus(
                state=STATE_STOPPED,
                backend=self._status.backend,
                reason=None,
                guidance=None,
            )
            return self._status

    def close(self) -> None:
        """Shutdown hook: stop any child process."""
        self.stop()


@dataclass
class _Registry:
    supervisor: LocalSupervisor | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


_ACTIVE = _Registry()


def set_active_supervisor(supervisor: LocalSupervisor | None) -> None:
    with _ACTIVE.lock:
        _ACTIVE.supervisor = supervisor


def active_supervisor() -> LocalSupervisor | None:
    with _ACTIVE.lock:
        return _ACTIVE.supervisor


def local_base_url(environ: Mapping[str, str] | None = None) -> str:
    """Resolver for the ``local`` backend row: the active supervisor's loopback address."""
    _ = environ
    supervisor = active_supervisor()
    if supervisor is None:
        return ""
    return supervisor.base_url or ""


def local_headers(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    _ = environ
    supervisor = active_supervisor()
    return supervisor.headers if supervisor is not None else {}


_LOCAL_OFF_GUIDANCE: Final[str] = (
    "Open AI setup in Settings and start the managed local model, or choose Cloud AI or Skip. "
    "The workspace stays available without a model."
)


def local_preflight(
    base_url: str | None = None,
    *,
    transport: Transport | None = None,
    timeout: float = 60.0,
    environ: Mapping[str, str] | None = None,
) -> Preflight:
    """Probe the managed local server with its per-launch key, reusing the generic probe."""
    _ = environ
    supervisor = active_supervisor()
    root = (base_url or "").strip().rstrip("/")
    if not root and supervisor is not None:
        root = supervisor.base_url or ""
    if not root:
        return Preflight(
            available=False,
            base_url="",
            models=(),
            reason="the managed local AI server is not running",
            guidance=_LOCAL_OFF_GUIDANCE,
        )
    headers: dict[str, str] = {}
    if (
        supervisor is not None
        and supervisor.api_key
        and (not base_url or root == (supervisor.base_url or ""))
    ):
        headers = supervisor.headers
    channel = transport if transport is not None else HttpTransport(headers=headers)
    from genealogy_pro.ai import openai_compatible  # noqa: PLC0415 - shared generic probe

    report = openai_compatible.preflight(root, transport=channel, timeout=timeout)
    if not report.available:
        return replace(report, guidance=_LOCAL_OFF_GUIDANCE)
    return report

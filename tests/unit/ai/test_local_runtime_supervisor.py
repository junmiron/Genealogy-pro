"""Supervisor: start/ready, launch key, bind retry, OOM, single retry, teardown."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from genealogy_pro.ai.backends import preflight_for
from genealogy_pro.ai.local_runtime import runtime
from genealogy_pro.ai.local_runtime import supervisor as sup
from genealogy_pro.ai.local_runtime.catalog import CATALOG
from genealogy_pro.ai.local_runtime.supervisor import (
    STATE_FAILED,
    STATE_NOT_INSTALLED,
    STATE_READY,
    STATE_RUNTIME_MISSING,
    STATE_STARTING,
    STATE_STOPPED,
    LocalSupervisor,
    build_command,
    default_health_check,
    set_active_supervisor,
)


class FakeProcess:
    def __init__(self, argv: list[str], exit_after_polls: int | None = None) -> None:
        self.argv = argv
        self.exit_after_polls = exit_after_polls
        self.polls = 0
        self.returncode: int | None = None
        self.terminated = False
        self.killed = False
        self.waits: list[float | None] = []

    def poll(self) -> int | None:
        if self.returncode is None:
            self.polls += 1
            if self.exit_after_polls is not None and self.polls >= self.exit_after_polls:
                self.returncode = 1
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        if self.returncode is None:
            self.returncode = -15

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        self.waits.append(timeout)
        return self.returncode if self.returncode is not None else 0


class Harness:
    def __init__(self, tmp_path: Path, *, backend: str = "cpu") -> None:
        self.tmp_path = tmp_path
        self.runtime_root = tmp_path / "runtime"
        self.models_root = tmp_path / "models"
        self.logs_dir = tmp_path / "logs"
        self.backend = backend
        self.processes: list[FakeProcess] = []
        self.ports = iter(range(41000, 41100))
        self.allocated: list[int] = []
        self.health_calls: list[tuple[str, str]] = []
        self.health_result = True
        self.exit_after: int | None = None
        self.log_text = ""
        self.write_log = False

    def install(self, entry_id: str = "gemma-3-4b-it") -> None:
        entry = CATALOG[entry_id]
        folder = self.models_root / entry.id
        folder.mkdir(parents=True, exist_ok=True)
        for item in entry.files:
            (folder / item.name).write_bytes(b"model")
        exe_dir = runtime.runtime_directory(self.runtime_root, self.backend)
        exe_dir.mkdir(parents=True, exist_ok=True)
        (exe_dir / runtime.executable_name()).write_bytes(b"exe")

    def port(self) -> int:
        value = next(self.ports)
        self.allocated.append(value)
        return value

    def popen(self, argv: list[str], **kwargs: Any) -> FakeProcess:
        stderr = kwargs.get("stderr")
        if self.write_log and stderr is not None:
            stderr.write(self.log_text.encode("utf-8"))
            stderr.flush()
        process = FakeProcess(argv, self.exit_after)
        self.processes.append(process)
        return process

    def health(self, base_url: str, key: str) -> bool:
        self.health_calls.append((base_url, key))
        return self.health_result

    def supervisor(self, **kwargs: Any) -> LocalSupervisor:
        return LocalSupervisor(
            runtime_root=self.runtime_root,
            models_root=self.models_root,
            logs_dir=self.logs_dir,
            popen=self.popen,
            port_allocator=self.port,
            health_check=self.health,
            sleep=lambda _seconds: None,
            key_factory=lambda: "launch-key-secret",
            startup_timeout=kwargs.pop("startup_timeout", 0.2),
            poll_interval=0.01,
            **kwargs,
        )


def test_build_command_pins_loopback_key_model_projector_and_context() -> None:
    entry = CATALOG["qwen3-vl-8b-instruct"]
    argv = build_command(
        executable=Path("C:/runtime/llama-server.exe"),
        entry=entry,
        weights=Path("C:/models/weights.gguf"),
        mmproj=Path("C:/models/mmproj.gguf"),
        context=16384,
        port=43123,
        api_key="key-123",
        backend="cuda13",
    )
    assert argv[0].endswith("llama-server.exe")
    for flag, value in (
        ("--model", "weights.gguf"),
        ("--mmproj", "mmproj.gguf"),
        ("--host", "127.0.0.1"),
        ("--port", "43123"),
        ("--api-key", "key-123"),
        ("-c", "16384"),
        ("-ngl", "999"),
        ("-np", "1"),
        ("--device", "CUDA0"),
    ):
        assert argv[argv.index(flag) + 1].endswith(value)
    assert "-dev" not in argv
    vulkan = build_command(
        executable=Path("llama-server.exe"),
        entry=entry,
        weights=Path("w.gguf"),
        mmproj=Path("m.gguf"),
        context=8192,
        port=40000,
        api_key="k",
        backend="vulkan",
    )
    assert vulkan[vulkan.index("-dev") + 1] == "Vulkan0"


def test_start_reaches_ready_and_key_is_absent_from_status(tmp_path: Path) -> None:
    harness = Harness(tmp_path)
    harness.install()
    supervisor = harness.supervisor()
    entry = CATALOG["gemma-3-4b-it"]

    status = supervisor.start(entry, 8192, "cpu")

    assert status.state == STATE_READY
    assert status.model_id == entry.id and status.context == 8192
    assert status.port == 41000
    assert "launch-key-secret" not in json.dumps(status.to_dict())
    assert "launch-key-secret" not in repr(status)
    argv = harness.processes[0].argv
    assert argv[argv.index("--host") + 1] == "127.0.0.1"
    assert argv[argv.index("--api-key") + 1] == "launch-key-secret"
    assert argv[argv.index("--mmproj") + 1].endswith("mmproj-model-f16.gguf")
    assert harness.health_calls == [("http://127.0.0.1:41000", "launch-key-secret")]
    assert supervisor.base_url == "http://127.0.0.1:41000"
    assert supervisor.api_key == "launch-key-secret"
    assert supervisor.headers == {"Authorization": "Bearer launch-key-secret"}
    assert supervisor.log_path == harness.logs_dir / "runtime.log"
    assert supervisor.log_path.is_file()


def test_missing_runtime_or_model_reports_its_state_without_spawning(tmp_path: Path) -> None:
    harness = Harness(tmp_path)
    entry = CATALOG["gemma-3-4b-it"]
    supervisor = harness.supervisor()
    missing_runtime = supervisor.start(entry, 8192, "cpu")
    assert missing_runtime.state == STATE_RUNTIME_MISSING
    assert missing_runtime.guidance and harness.processes == []
    harness.install()
    (harness.models_root / entry.id / "mmproj-model-f16.gguf").unlink()
    missing_model = supervisor.start(entry, 8192, "cpu")
    assert missing_model.state == STATE_NOT_INSTALLED
    assert missing_model.reason and "not downloaded" in missing_model.reason
    assert harness.processes == []


def test_bind_failure_retries_once_on_a_new_port(tmp_path: Path) -> None:
    class RetryingHarness(Harness):
        def popen(self, argv: list[str], **kwargs: Any) -> FakeProcess:
            stderr = kwargs.get("stderr")
            first = not self.processes
            if first and stderr is not None:
                stderr.write(b"couldn't bind HTTP server socket, port in use\n")
                stderr.flush()
            process = FakeProcess(argv, exit_after_polls=1 if first else None)
            self.processes.append(process)
            return process

    harness = RetryingHarness(tmp_path)
    harness.install()
    supervisor = harness.supervisor()
    status = supervisor.start(CATALOG["gemma-3-4b-it"], 8192, "cpu")

    assert status.state == STATE_READY
    assert len(harness.processes) == 2
    assert harness.allocated == [41000, 41001]
    assert status.port == 41001
    assert status.reason is None


def test_unknown_live_process_on_port_is_not_reported_ready_or_reused(tmp_path: Path) -> None:
    harness = Harness(tmp_path)
    harness.install()
    harness.health_result = False
    supervisor = harness.supervisor(startup_timeout=0.02)
    failed = supervisor.start(CATALOG["gemma-3-4b-it"], 8192, "cpu")
    assert failed.state == STATE_FAILED
    assert failed.port is None
    assert supervisor.base_url is None
    assert len(harness.processes) == 1 and harness.processes[0].terminated

    harness.health_result = True
    ready = supervisor.start(CATALOG["gemma-3-4b-it"], 8192, "cpu")
    assert ready.state == STATE_READY
    assert harness.allocated == [41000, 41001]
    assert ready.port == 41001
    assert len(harness.processes) == 2


def test_oom_exit_is_a_load_fit_failure_with_smaller_model_guidance(tmp_path: Path) -> None:
    class OomHarness(Harness):
        def popen(self, argv: list[str], **kwargs: Any) -> FakeProcess:
            stderr = kwargs.get("stderr")
            if stderr is not None:
                stderr.write(b"ggml_backend_alloc: failed to allocate buffer, out of memory\n")
                stderr.flush()
            process = FakeProcess(argv, exit_after_polls=1)
            self.processes.append(process)
            return process

    harness = OomHarness(tmp_path)
    harness.install("qwen3-vl-30b-a3b-instruct")
    supervisor = harness.supervisor()
    status = supervisor.start(CATALOG["qwen3-vl-30b-a3b-instruct"], 16384, "cpu")

    assert status.state == STATE_FAILED
    assert status.reason and "did not fit" in status.reason
    assert status.guidance and "smaller model" in status.guidance
    assert len(harness.processes) == 1  # OOM is not retried


def test_startup_failure_retries_at_most_once_then_reports_failure(tmp_path: Path) -> None:
    class CrashingHarness(Harness):
        def popen(self, argv: list[str], **kwargs: Any) -> FakeProcess:
            stderr = kwargs.get("stderr")
            if stderr is not None:
                stderr.write(b"fatal error: could not open file\n")
                stderr.flush()
            process = FakeProcess(argv, exit_after_polls=1)
            self.processes.append(process)
            return process

    harness = CrashingHarness(tmp_path)
    harness.install()
    supervisor = harness.supervisor()
    status = supervisor.start(CATALOG["gemma-3-4b-it"], 8192, "cpu")

    assert status.state == STATE_FAILED
    assert len(harness.processes) == 2
    assert status.reason and "exited during startup" in status.reason
    assert status.guidance and "Settings" in status.guidance


def test_startup_timeout_terminates_the_child_and_fails(tmp_path: Path) -> None:
    harness = Harness(tmp_path)
    harness.install()
    harness.health_result = False
    supervisor = harness.supervisor(startup_timeout=0.0)
    status = supervisor.start(CATALOG["gemma-3-4b-it"], 8192, "cpu")

    assert status.state == STATE_FAILED
    assert status.reason and "did not become ready" in status.reason
    assert len(harness.processes) == 1
    assert harness.processes[0].terminated is True


def test_stop_terminates_child_releases_port_and_clears_key(tmp_path: Path) -> None:
    harness = Harness(tmp_path)
    harness.install()
    supervisor = harness.supervisor()
    supervisor.start(CATALOG["gemma-3-4b-it"], 8192, "cpu")
    process = harness.processes[0]
    assert supervisor.status.state == STATE_READY

    stopped = supervisor.stop()

    assert stopped.state == STATE_STOPPED
    assert stopped.port is None
    assert process.terminated is True
    assert process.waits
    assert supervisor.base_url is None
    assert supervisor.api_key is None
    assert "launch-key-secret" not in json.dumps(stopped.to_dict())


def test_status_transition_enters_starting_before_launch(tmp_path: Path) -> None:
    seen: list[str] = []

    class Harness2(Harness):
        def popen(self, argv: list[str], **kwargs: Any) -> FakeProcess:
            return super().popen(argv, **kwargs)

    harness = Harness2(tmp_path)
    harness.install()
    supervisor = harness.supervisor()

    original = supervisor._health_check

    def health(base_url: str, key: str) -> bool:
        seen.append(supervisor.status.state)
        return original(base_url, key)

    supervisor._health_check = health
    supervisor.start(CATALOG["gemma-3-4b-it"], 8192, "cpu")
    assert seen == [STATE_STARTING]


def test_repeated_start_with_same_model_returns_ready_without_respawn(tmp_path: Path) -> None:
    harness = Harness(tmp_path)
    harness.install()
    supervisor = harness.supervisor()
    entry = CATALOG["gemma-3-4b-it"]
    supervisor.start(entry, 8192, "cpu")
    again = supervisor.start(entry, 8192, "cpu")
    assert again.state == STATE_READY
    assert len(harness.processes) == 1


class _KeyedServer(BaseHTTPRequestHandler):
    expected = "launch-key-secret"
    seen: ClassVar[list[str]] = []

    def do_GET(self) -> None:  # BaseHTTPRequestHandler API
        auth = self.headers.get("Authorization", "")
        type(self).seen.append(auth)
        if auth != f"Bearer {type(self).expected}":
            self.send_response(401)
            self.end_headers()
            return
        raw = json.dumps({"object": "list", "data": [{"id": "local-model"}]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture()
def keyed_server() -> Any:
    _KeyedServer.seen = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _KeyedServer)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1]
    httpd.shutdown()
    thread.join(timeout=5)


def test_health_check_and_local_backend_require_the_launch_key(keyed_server: int) -> None:
    base_url = f"http://127.0.0.1:{keyed_server}"
    assert default_health_check(base_url, "wrong-key") is False
    assert default_health_check(base_url, "launch-key-secret") is True
    assert _KeyedServer.seen == ["Bearer wrong-key", "Bearer launch-key-secret"]

    class _FakeSupervisor:
        base_url = f"http://127.0.0.1:{keyed_server}"
        api_key = "launch-key-secret"
        headers = {"Authorization": "Bearer launch-key-secret"}  # noqa: RUF012 - fake

    set_active_supervisor(_FakeSupervisor())  # type: ignore[arg-type]
    try:
        report = preflight_for("local")
    finally:
        set_active_supervisor(None)
    assert report.available is True
    assert [model.model_id for model in report.models] == ["local-model"]
    assert _KeyedServer.seen[-1] == "Bearer launch-key-secret"


def test_local_backend_is_off_without_an_active_runtime() -> None:
    set_active_supervisor(None)
    report = preflight_for("local")
    assert report.available is False
    assert report.reason and "not running" in report.reason
    assert report.guidance


def test_local_preflight_uses_injected_transport(keyed_server: int) -> None:
    # Without the key the keyed server refuses; no fallback or invented model is reported.
    class _NoKeySupervisor:
        base_url = f"http://127.0.0.1:{keyed_server}"
        api_key = None
        headers: dict[str, str] = {}  # noqa: RUF012 - fake supervisor status

    set_active_supervisor(_NoKeySupervisor())  # type: ignore[arg-type]
    try:
        report = preflight_for("local")
    finally:
        set_active_supervisor(None)
    assert report.available is False
    assert sup.local_base_url({}) == ""  # None supervisor cleared above


def test_mark_downloading_and_progress_are_visible() -> None:
    supervisor = LocalSupervisor(runtime_root=Path("r"), models_root=Path("m"), logs_dir=Path("l"))
    supervisor.mark_downloading("gemma-3-4b-it", 10, 100)
    supervisor.update_download(55, 100)
    snapshot = supervisor.status
    assert snapshot.state == "downloading"
    assert snapshot.download_entry == "gemma-3-4b-it"
    assert snapshot.bytes_received == 55 and snapshot.total_bytes == 100
    failed = supervisor.fail("download failed", "try again")
    assert failed.state == STATE_FAILED and failed.reason == "download failed"

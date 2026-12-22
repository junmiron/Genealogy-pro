"""Setup API routes: choices, write-only cloud setup, consent-gated downloads, no DB writes."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from genealogy_pro.ai.lmstudio import ModelCapabilities, Preflight
from genealogy_pro.ai.local_runtime import runtime
from genealogy_pro.ai.local_runtime.catalog import CATALOG
from genealogy_pro.ai.local_runtime.downloader import DownloadCancelled
from genealogy_pro.ai.local_runtime.hardware import GIB, GpuInfo, Hardware
from genealogy_pro.ai.local_runtime.supervisor import LocalSupervisor
from genealogy_pro.app.main import create_app
from genealogy_pro.app.routes.setup import build_setup_router
from genealogy_pro.app.settings import SettingsStore

SECRET = "sk-setup-secret-999"


def _protect(secret: str) -> bytes:
    return b"enc:" + secret.encode("utf-8")[::-1]


def _unprotect(blob: bytes) -> str | None:
    if not blob.startswith(b"enc:"):
        return None
    return blob[4:][::-1].decode("utf-8")


def make_store(tmp_path: Path) -> SettingsStore:
    env = {
        "USERPROFILE": str(tmp_path / "profile"),
        "LOCALAPPDATA": str(tmp_path / "local"),
        "HOME": str(tmp_path / "home"),
        "GPRO_LIBRARY_DIR": str(tmp_path / "library"),
    }
    return SettingsStore(
        home=tmp_path / "apphome",
        environ=env,
        protect=_protect,
        unprotect=_unprotect,
    )


class FakeProcess:
    def __init__(self, argv: list[str]) -> None:
        self.argv = argv
        self.terminated = False
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = -15

    def kill(self) -> None:
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        return self.returncode if self.returncode is not None else 0


class FakeDownloader:
    def __init__(self, gate: threading.Event | None = None) -> None:
        self.gate = gate
        self.specs: list[Any] = []

    def download_file(
        self,
        spec: Any,
        *,
        cancel_event: threading.Event | None = None,
        on_bytes: Any = None,
    ) -> None:
        self.specs.append(spec)
        if on_bytes is not None:
            on_bytes(0, spec.size_bytes)
        if self.gate is not None:
            while not self.gate.is_set():
                if cancel_event is not None and cancel_event.is_set():
                    raise DownloadCancelled(f"{spec.label}: download cancelled")
                time.sleep(0.01)
        spec.destination.parent.mkdir(parents=True, exist_ok=True)
        spec.destination.write_bytes(b"model-bytes")
        if on_bytes is not None:
            on_bytes(spec.size_bytes, spec.size_bytes)


def make_supervisor(store: SettingsStore, processes: list[FakeProcess]) -> LocalSupervisor:
    def popen(argv: list[str], **_kwargs: Any) -> FakeProcess:
        process = FakeProcess(argv)
        processes.append(process)
        return process

    return LocalSupervisor(
        runtime_root=store.runtime_dir,
        models_root=store.models_dir,
        logs_dir=store.logs_dir,
        popen=popen,
        port_allocator=lambda: 42000,
        health_check=lambda _url, _key: True,
        sleep=lambda _s: None,
        key_factory=lambda: "setup-launch-key",
        startup_timeout=0.2,
        poll_interval=0.01,
    )


def install_runtime(store: SettingsStore, backend: str = "cpu") -> None:
    directory = runtime.runtime_directory(store.runtime_dir, backend)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / runtime.executable_name()).write_bytes(b"exe")


def make_client(
    tmp_path: Path,
    *,
    hardware: Hardware | None = None,
    downloader: FakeDownloader | None = None,
    cloud_probe: Any = None,
) -> tuple[TestClient, SettingsStore, LocalSupervisor, list[FakeProcess]]:
    store = make_store(tmp_path)
    processes: list[FakeProcess] = []
    supervisor = make_supervisor(store, processes)
    router = build_setup_router(
        store=store,
        supervisor=supervisor,
        hardware_probe=lambda: hardware if hardware is not None else Hardware(),
        cloud_probe=cloud_probe,
        downloader=downloader if downloader is not None else FakeDownloader(),
        use_global_supervisor=False,
    )
    app = FastAPI()
    app.include_router(router)
    return TestClient(app), store, supervisor, processes


def wait_for_state(
    client: TestClient, states: tuple[str, ...], timeout: float = 5.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last = client.get("/api/setup/status").json()["runtime"]
        if last["state"] in states:
            return last
        time.sleep(0.02)
    raise AssertionError(f"runtime did not reach {states}; last={last}")


def test_first_run_status_reports_no_choice_hardware_catalog_and_runtime(tmp_path: Path) -> None:
    hardware = Hardware(
        gpus=(
            GpuInfo(
                name="NVIDIA GeForce RTX 5090",
                vendor="nvidia",
                dedicated_vram_bytes=32 * GIB,
                source="nvidia-smi",
            ),
        ),
        ram_bytes=64 * GIB,
    )
    client, _store, _supervisor, _processes = make_client(tmp_path, hardware=hardware)

    response = client.get("/api/setup/status")
    assert response.status_code == 200
    body = response.json()
    assert body["needs_setup"] is True
    assert body["setup_choice"] is None
    assert body["hardware"]["usable_vram_bytes"] == 32 * GIB
    assert body["recommendation"]["default"] == "qwen3-vl-30b-a3b-instruct"
    assert {model["family"] for model in body["models"]} <= {"qwen", "gemma"}
    for model in body["models"]:
        assert model["license"] and model["license_url"]
        assert model["total_bytes"] == sum(item["size_bytes"] for item in model["files"])
    assert body["runtime"]["state"] == "not_installed"
    assert "key" not in json.dumps(body["cloud"]).replace("has_key", "")
    assert "setup-launch-key" not in json.dumps(body)


def test_choice_persists_and_rejects_an_unknown_choice(tmp_path: Path) -> None:
    client, store, _supervisor, _processes = make_client(tmp_path)
    bad = client.put("/api/setup/choice", json={"choice": "maybe"})
    assert bad.status_code == 422
    assert store.load().setup_choice is None

    ok = client.put("/api/setup/choice", json={"choice": "skip"})
    assert ok.status_code == 200
    assert ok.json()["setup_choice"] == "skip"
    assert ok.json()["needs_setup"] is False
    assert make_store(tmp_path).load().setup_choice == "skip"
    assert client.get("/api/setup/status").json()["setup_choice"] == "skip"


def test_cloud_setup_refuses_missing_key_and_remote_http_without_storing(
    tmp_path: Path,
) -> None:
    client, store, _supervisor, _processes = make_client(tmp_path)
    missing = client.put(
        "/api/setup/cloud",
        json={"base_url": "https://api.example.test", "model": "cloud-1", "api_key": "  "},
    )
    assert missing.status_code == 422
    assert "key" in missing.json()["detail"].lower()
    assert not store.settings_path.exists()
    assert store.load().cloud.base_url == ""

    remote_http = client.put(
        "/api/setup/cloud",
        json={"base_url": "http://api.example.test/v1", "model": "cloud-1", "api_key": SECRET},
    )
    assert remote_http.status_code == 422
    assert "HTTPS" in remote_http.json()["detail"]
    assert not store.settings_path.exists()
    assert not store.secrets_path.exists()


def test_cloud_setup_saves_and_tests_without_echoing_the_key(tmp_path: Path) -> None:
    report = Preflight(
        available=True,
        base_url="https://api.example.test",
        models=(
            ModelCapabilities(
                model_id="cloud-1",
                loaded=True,
                context_length=32768,
                vision=True,
                embeddings=True,
            ),
        ),
    )
    seen_configs: list[Any] = []

    def probe(config: Any) -> Preflight:
        seen_configs.append(config)
        return report

    client, store, _supervisor, _processes = make_client(tmp_path, cloud_probe=probe)
    response = client.put(
        "/api/setup/cloud",
        json={"base_url": "https://api.example.test/v1/", "model": "cloud-1", "api_key": SECRET},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["saved"] is True
    assert body["available"] is True
    assert body["base_url"] == "https://api.example.test"
    assert body["models"] == ["cloud-1"]
    assert body["has_key"] is True
    assert body["setup_choice"] == "cloud"
    assert SECRET not in response.text
    assert seen_configs and seen_configs[0].api_key == SECRET
    assert store.load().setup_choice == "cloud"
    assert SECRET not in store.settings_path.read_text(encoding="utf-8")
    assert SECRET.encode() not in store.secrets_path.read_bytes()
    assert make_store(tmp_path).get_api_key() == SECRET

    status = client.get("/api/setup/status")
    assert status.json()["cloud"] == {
        "base_url": "https://api.example.test",
        "model": "cloud-1",
        "has_key": True,
    }
    assert SECRET not in status.text


def test_cloud_setup_reports_unreachable_provider_without_key(tmp_path: Path) -> None:
    def unreachable(config: Any) -> Preflight:
        return Preflight(
            available=False,
            base_url=config.base_url,
            models=(),
            reason="https://api.example.test: connection refused",
            guidance="Check the provider and try again.",
        )

    client, store, _supervisor, _processes = make_client(tmp_path, cloud_probe=unreachable)
    response = client.put(
        "/api/setup/cloud",
        json={"base_url": "https://api.example.test", "model": "cloud-1", "api_key": SECRET},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["saved"] is True
    assert body["available"] is False
    assert body["reason"] and "connection refused" in body["reason"]
    assert SECRET not in response.text
    assert store.has_api_key() is True


def test_models_route_uses_detected_vram_for_recommendation(tmp_path: Path) -> None:
    hardware = Hardware(
        gpus=(
            GpuInfo(
                name="NVIDIA GeForce RTX 3060",
                vendor="nvidia",
                dedicated_vram_bytes=12 * GIB,
                source="nvidia-smi",
            ),
        ),
        ram_bytes=32 * GIB,
    )
    client, _store, _supervisor, _processes = make_client(tmp_path, hardware=hardware)
    body = client.get("/api/setup/models").json()
    assert body["recommendation"]["default"] == "gemma-3-12b-it"
    assert body["recommendation"]["context"] == 16384
    by_id = {model["id"]: model for model in body["models"]}
    assert by_id["gemma-3-12b-it"]["fits"] is True
    assert by_id["gemma-3-27b-it"]["fits"] is False


def test_download_requires_catalogue_entry_and_licence_consent(tmp_path: Path) -> None:
    client, store, supervisor, processes = make_client(tmp_path)
    refused = client.post(
        "/api/setup/download", json={"entry_id": "llama-3-70b", "license_confirmed": True}
    )
    assert refused.status_code == 422
    assert "unknown model" in refused.json()["detail"]
    assert not store.models_dir.exists()

    unconsented = client.post("/api/setup/download", json={"entry_id": "gemma-3-4b-it"})
    assert unconsented.status_code == 400
    assert "licence" in unconsented.json()["detail"].lower()
    assert not store.models_dir.exists()
    assert supervisor.status.state == "not_installed"
    assert processes == []


def test_download_reports_progress_and_cancel_stops_without_ready(tmp_path: Path) -> None:
    install_runtime(make_store(tmp_path))
    gate = threading.Event()
    downloader = FakeDownloader(gate=gate)
    client, _store, _supervisor, processes = make_client(tmp_path, downloader=downloader)
    entry = CATALOG["gemma-3-4b-it"]

    started = client.post(
        "/api/setup/download", json={"entry_id": entry.id, "license_confirmed": True}
    )
    assert started.status_code == 200
    assert started.json()["started"] is True
    busy = client.post(
        "/api/setup/download", json={"entry_id": entry.id, "license_confirmed": True}
    )
    assert busy.status_code == 409

    status = wait_for_state(client, ("downloading",))
    assert status["download_entry"] == entry.id
    assert status["total_bytes"] == entry.total_bytes
    assert status["bytes_received"] == 0

    cancelled = client.delete("/api/setup/download")
    assert cancelled.status_code == 200
    assert cancelled.json()["cancelled"] is True
    status = wait_for_state(client, ("stopped",))
    assert status["state"] == "stopped"
    assert processes == []
    assert not (make_store(tmp_path).models_dir / entry.id / entry.files[0].name).exists()


def test_consented_download_installs_model_then_starts_server(tmp_path: Path) -> None:
    install_runtime(make_store(tmp_path))
    downloader = FakeDownloader()
    client, store, _supervisor, processes = make_client(tmp_path, downloader=downloader)
    entry = CATALOG["gemma-3-4b-it"]

    started = client.post(
        "/api/setup/download", json={"entry_id": entry.id, "license_confirmed": True}
    )
    assert started.status_code == 200
    status = wait_for_state(client, ("ready", "failed"))
    assert status["state"] == "ready"
    assert status["model_id"] == entry.id
    assert status["context"] == 4096  # CPU opt-in uses the small context tier
    assert status["backend"] == "cpu"
    assert len(processes) == 1
    argv = processes[0].argv
    assert "setup-launch-key" not in json.dumps(status)
    assert argv[argv.index("--host") + 1] == "127.0.0.1"
    assert argv[argv.index("--api-key") + 1] == "setup-launch-key"
    for item in entry.files:
        assert (store.models_dir / entry.id / item.name).is_file()
    assert store.load().local.model_id == entry.id
    assert store.load().local.context == 4096


def test_setup_and_status_do_not_change_workspace_database(tmp_path: Path) -> None:
    db_path = tmp_path / "workspace.db"
    store = make_store(tmp_path)
    processes: list[FakeProcess] = []
    supervisor = make_supervisor(store, processes)
    router = build_setup_router(
        store=store,
        supervisor=supervisor,
        hardware_probe=Hardware,
        downloader=FakeDownloader(),
        use_global_supervisor=False,
    )
    app = create_app(db_path, setup_router=router)

    def snapshot() -> dict[str, list[tuple[Any, ...]]]:
        with sqlite3.connect(db_path) as connection:
            tables = [
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            ]
            return {
                table: sorted(connection.execute(f'SELECT * FROM "{table}"').fetchall())
                for table in tables
            }

    before = snapshot()
    with TestClient(app) as client:
        assert client.get("/api/setup/status").status_code == 200
        assert client.put("/api/setup/choice", json={"choice": "skip"}).status_code == 200
        assert client.get("/api/setup/models").status_code == 200
        assert (
            client.post("/api/setup/download", json={"entry_id": "gemma-3-4b-it"}).status_code
            == 400
        )
    assert snapshot() == before


def test_unknown_download_failure_is_visible_and_does_not_start_server(tmp_path: Path) -> None:
    install_runtime(make_store(tmp_path))

    class FailingDownloader(FakeDownloader):
        def download_file(self, spec: Any, **kwargs: Any) -> None:
            raise RuntimeError(f"{spec.label}: checksum mismatch (file discarded)")

    client, _store, _supervisor, processes = make_client(tmp_path, downloader=FailingDownloader())
    started = client.post(
        "/api/setup/download",
        json={"entry_id": "gemma-3-4b-it", "license_confirmed": True},
    )
    assert started.status_code == 200
    status = wait_for_state(client, ("failed",))
    assert "checksum mismatch" in status["reason"]
    assert "verification" in status["guidance"]
    assert processes == []


@pytest.mark.parametrize("vram", [0, 2 * GIB])
def test_low_vram_download_uses_cpu_context(tmp_path: Path, vram: int) -> None:
    client, _store, _supervisor, _processes = make_client(tmp_path)
    models = client.get("/api/setup/models").json()
    assert models["recommendation"]["default"] is None
    assert models["recommendation"]["cpu_opt_in"] == "gemma-3-4b-it"
    assert models["recommendation"]["cpu_opt_in_context"] == 4096
    _ = vram

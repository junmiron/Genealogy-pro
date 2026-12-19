"""Setup API routes for the desktop wizard and the Settings AI section (D9).

These routes only coordinate per-user settings, hardware/catalog answers and the managed local
runtime. They never touch the workspace database and never return the cloud API key or the
runtime launch key. A download starts only after the request confirms the entry's licence.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Final

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from genealogy_pro.ai import cloud
from genealogy_pro.ai.cloud import CloudConfig
from genealogy_pro.ai.lmstudio import Preflight
from genealogy_pro.ai.local_runtime import catalog, runtime
from genealogy_pro.ai.local_runtime.downloader import (
    DownloadCancelled,
    Downloader,
    DownloadSpec,
)
from genealogy_pro.ai.local_runtime.hardware import GIB, Hardware, detect_hardware
from genealogy_pro.ai.local_runtime.supervisor import (
    LocalSupervisor,
    set_active_supervisor,
)
from genealogy_pro.app.settings import SettingsStore

SETUP_CHOICES: Final[tuple[str, ...]] = ("local", "cloud", "skip")
SMALLEST_GPU_TIER_BYTES: Final[int] = 6 * GIB


class ChoiceRequest(BaseModel):
    choice: str = Field(description="local, cloud or skip")


class CloudSetupRequest(BaseModel):
    base_url: str = Field(min_length=1)
    model: str = Field(min_length=1)
    api_key: str = Field(
        default="",
        description="Write-only provider API key; never returned by any endpoint",
    )


class DownloadRequest(BaseModel):
    entry_id: str = Field(min_length=1)
    license_confirmed: bool = False


class _DownloadJob:
    """One background model (and prerequisite runtime) download plus supervisor start."""

    def __init__(
        self,
        store: SettingsStore,
        supervisor: LocalSupervisor,
        downloader: Downloader,
    ) -> None:
        self.store = store
        self.supervisor = supervisor
        self.downloader = downloader
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()

    def active(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        entry: catalog.ModelEntry,
        context: int,
        backend: str,
    ) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            runtime_needed = runtime.installed_executable(self.store.runtime_dir, backend) is None
            runtime_total = (
                sum(item.size_bytes for item in runtime.build_for(backend).files)
                if runtime_needed
                else 0
            )
            total = runtime_total + entry.total_bytes
            self._cancel = threading.Event()
            thread = threading.Thread(
                target=self._run,
                args=(entry, context, backend, runtime_needed, runtime_total, total),
                name="gpro-setup-download",
                daemon=True,
            )
            self._thread = thread
            self.supervisor.mark_downloading(entry.id, 0, total)
            thread.start()
            return True

    def cancel(self) -> bool:
        with self._lock:
            thread = self._thread
            if thread is None or not thread.is_alive():
                return False
            self._cancel.set()
            return True

    def join(self, timeout: float | None = None) -> None:
        with self._lock:
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=timeout)

    def _run(  # noqa: PLR0913, PLR0917 - one job carries its pinned parameters
        self,
        entry: catalog.ModelEntry,
        context: int,
        backend: str,
        runtime_needed: bool,
        runtime_total: int,
        total: int,
    ) -> None:
        cancel = self._cancel
        try:
            if runtime_needed:

                def runtime_progress(received: int, _total: int) -> None:
                    self.supervisor.update_download(received, total)

                runtime.install_runtime(
                    backend,
                    self.store.runtime_dir,
                    self.store.cache_dir,
                    self.downloader,
                    cancel_event=cancel,
                    on_bytes=runtime_progress,
                )
            folder = self.store.models_dir / entry.id
            base = runtime_total
            for item in entry.files:
                offset = base
                spec = DownloadSpec(
                    url=entry.download_url(item),
                    destination=folder / item.name,
                    size_bytes=item.size_bytes,
                    sha256=item.sha256,
                    label=item.name,
                )

                def advance(received: int, _t: int, offset: int = offset) -> None:
                    self.supervisor.update_download(offset + received, total)

                self.downloader.download_file(spec, cancel_event=cancel, on_bytes=advance)
                base += item.size_bytes
            if cancel.is_set():
                raise DownloadCancelled(  # noqa: TRY301 - caught below
                    f"{entry.id}: download cancelled"
                )
            self.store.set_local(entry.id, context)
            self.supervisor.update_download(total, total)
            self.supervisor.start(entry, context, backend)
        except DownloadCancelled:
            self.supervisor.mark_stopped()
        except Exception as error:
            self.supervisor.fail(
                str(error) or error.__class__.__name__,
                _guidance_for(error),
            )
        finally:
            with self._lock:
                self._thread = None


def _guidance_for(error: Exception) -> str:
    message = str(error).lower()
    if "free disk space" in message:
        return "Free some disk space and retry the download in AI setup."
    if "checksum" in message:
        return "The download failed verification and was discarded; retry it in AI setup."
    if "https" in message:
        return "Downloads must use an HTTPS source; retry from AI setup."
    return "Retry the download in AI setup. The workspace stays available without a model."


def _model_payload(entry: catalog.ModelEntry, hardware: Hardware) -> dict[str, object]:
    payload = entry.to_dict()
    payload["rank"] = entry.rank
    payload["cpu_opt_in"] = entry.cpu_opt_in
    payload["required_vram_bytes"] = entry.required_vram_bytes(entry.context)
    payload["fits"] = catalog.fits(entry, hardware.usable_vram_bytes)
    return payload


def build_setup_router(  # noqa: PLR0913, PLR0915 - one closure builds the router
    *,
    store: SettingsStore | None = None,
    supervisor: LocalSupervisor | None = None,
    hardware_probe: Callable[[], Hardware] = detect_hardware,
    cloud_probe: Callable[[CloudConfig], Preflight] | None = None,
    downloader: Downloader | None = None,
    use_global_supervisor: bool = True,
) -> APIRouter:
    settings_store = store if store is not None else SettingsStore()
    local = (
        supervisor
        if supervisor is not None
        else LocalSupervisor(
            runtime_root=settings_store.runtime_dir,
            models_root=settings_store.models_dir,
            logs_dir=settings_store.logs_dir,
        )
    )
    if use_global_supervisor:
        set_active_supervisor(local)
    downloader_instance = downloader if downloader is not None else Downloader()
    job = _DownloadJob(settings_store, local, downloader_instance)
    probe: Callable[[CloudConfig], Preflight] = (
        cloud_probe
        if cloud_probe is not None
        else (lambda config: cloud.preflight(config=config, timeout=15.0))
    )
    hardware_lock = threading.Lock()
    hardware_cache: dict[str, Hardware] = {}

    def current_hardware(*, refresh: bool = False) -> Hardware:
        with hardware_lock:
            if refresh or "value" not in hardware_cache:
                try:
                    hardware_cache["value"] = hardware_probe()
                except Exception:
                    hardware_cache["value"] = Hardware()
            return hardware_cache["value"]

    def models_payload(hardware: Hardware) -> dict[str, object]:
        recommendation = catalog.recommend(hardware.usable_vram_bytes)
        return {
            "hardware": hardware.to_dict(),
            "models": [_model_payload(entry, hardware) for entry in catalog.CATALOG.values()],
            "recommendation": recommendation.to_dict(),
        }

    def status_payload(*, refresh_hardware: bool = False) -> dict[str, object]:
        current = settings_store.load()
        hardware = current_hardware(refresh=refresh_hardware)
        payload = models_payload(hardware)
        view = settings_store.public_view(current)
        payload.update(
            {
                "setup_choice": current.setup_choice,
                "needs_setup": current.setup_choice is None,
                "library_dir": str(settings_store.library_dir(current)),
                "settings": view,
                "cloud": view["cloud"],
                "local": view["local"],
                "runtime": local.status.to_dict(),
            }
        )
        return payload

    router = APIRouter(prefix="/api/setup", tags=["setup"])

    @router.get("/status", summary="Setup choice, hardware, catalog and runtime state")
    def setup_status(refresh: bool = False) -> dict[str, object]:
        return status_payload(refresh_hardware=refresh)

    @router.put("/choice", summary="Persist the chosen setup mode")
    def set_choice(request: ChoiceRequest) -> dict[str, object]:
        choice = request.choice.strip().lower()
        if choice not in SETUP_CHOICES:
            allowed = ", ".join(SETUP_CHOICES)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"unknown setup choice {request.choice!r}; choose one of: {allowed}",
            )
        settings_store.set_setup_choice(choice)
        return status_payload()

    @router.put("/cloud", summary="Save and test a cloud provider (key write-only)")
    def set_cloud(request: CloudSetupRequest) -> dict[str, object]:
        key = request.api_key.strip()
        if not key:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="an API key is required for cloud AI; nothing was saved",
            )
        normalized = cloud.normalize_root(request.base_url)
        model = request.model.strip()
        if not model:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="a model id is required for cloud AI; nothing was saved",
            )
        config = CloudConfig(base_url=normalized, model=model, api_key=key)
        refusal = cloud.validate_config(config)
        if refusal is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{refusal}; nothing was saved",
            )
        report = probe(config)
        settings_store.set_cloud(normalized, model, api_key=key)
        settings_store.set_setup_choice("cloud")
        return {
            "saved": True,
            "setup_choice": "cloud",
            "base_url": normalized,
            "model": model,
            "has_key": settings_store.has_api_key(),
            "available": report.available,
            "reason": report.reason,
            "guidance": report.guidance,
            "models": [entry.model_id for entry in report.selected_models()],
        }

    @router.get("/models", summary="Detected hardware, catalog entries and recommendation")
    def get_models(refresh: bool = False) -> dict[str, object]:
        return models_payload(current_hardware(refresh=refresh))

    @router.post("/download", summary="Download a consented catalog model and start it")
    def start_download(request: DownloadRequest) -> dict[str, object]:
        try:
            entry = catalog.get_entry(request.entry_id)
        except catalog.CatalogError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
            ) from error
        if not request.license_confirmed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"licence acknowledgement for {entry.id} ({entry.license_name}) is required "
                    "before downloading"
                ),
            )
        if job.active():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="another download is already running",
            )
        hardware = current_hardware()
        backend = runtime.select_backend(hardware)
        recommendation = catalog.recommend(hardware.usable_vram_bytes)
        context = (
            recommendation.cpu_opt_in_context
            if hardware.usable_vram_bytes < SMALLEST_GPU_TIER_BYTES
            else entry.context
        )
        started = job.start(entry, context, backend)
        if not started:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="another download is already running",
            )
        # Choosing the model is the local setup choice; the model itself is saved once verified.
        settings_store.set_setup_choice("local")
        return {"started": True, "runtime": local.status.to_dict()}

    @router.delete("/download", summary="Cancel the active download")
    def cancel_download() -> dict[str, object]:
        cancelled = job.cancel()
        if cancelled:
            job.join(timeout=5.0)
        return {"cancelled": cancelled, "runtime": local.status.to_dict()}

    # Exposed for route tests and the desktop app without adding more HTTP surface.
    router.job = job  # type: ignore[attr-defined]
    return router

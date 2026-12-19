"""Pinned llama.cpp runtime manifest, backend selection and safe archive extraction.

Only one backend build is downloaded per machine: CUDA for a supported NVIDIA GPU + driver,
Vulkan for other discrete GPUs, CPU when no usable GPU is present. Every archive is pinned by
its release URL and SHA-256; only the server, CLI and DLL files are extracted into the runtime
folder.
"""

from __future__ import annotations

import shutil
import threading
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from genealogy_pro.ai.local_runtime.downloader import Downloader, DownloadSpec
from genealogy_pro.ai.local_runtime.hardware import Hardware

RUNTIME_BUILD: Final[str] = "b13465"
_RELEASE = f"https://github.com/ggml-org/llama.cpp/releases/download/{RUNTIME_BUILD}"
_MIN_CUDA_MAJOR: Final[int] = 13
_KEEP_EXECUTABLES: Final[frozenset[str]] = frozenset({"llama-server.exe", "llama-cli.exe"})


@dataclass(frozen=True, slots=True)
class RuntimeFile:
    name: str
    url: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class RuntimeBuild:
    backend: str
    directory_name: str
    files: tuple[RuntimeFile, ...]


def _file(name: str, sha256: str, size_bytes: int) -> RuntimeFile:
    return RuntimeFile(
        name=name,
        url=f"{_RELEASE}/{name}",
        sha256=sha256,
        size_bytes=size_bytes,
    )


RUNTIME_BUILDS: Final[dict[str, RuntimeBuild]] = {
    "cuda13": RuntimeBuild(
        backend="cuda13",
        directory_name=f"llama-{RUNTIME_BUILD}-cuda13",
        files=(
            _file(
                f"llama-{RUNTIME_BUILD}-bin-win-cuda-13.5-x64.zip",
                "af606b137d93c491b9c9cc3620d70ca9a7fb5e81736a6c503b55c88a98aac041",
                233089908,
            ),
            _file(
                "cudart-llama-bin-win-cuda-13.5-x64.zip",
                "c2bf4cc202bfbaaa7a0b75f5082457c3811326947bb216059b72839d844e9cba",
                426314199,
            ),
        ),
    ),
    "vulkan": RuntimeBuild(
        backend="vulkan",
        directory_name=f"llama-{RUNTIME_BUILD}-vulkan",
        files=(
            _file(
                f"llama-{RUNTIME_BUILD}-bin-win-vulkan-x64.zip",
                "1cdabd064494ce60e818d11f43eef7898f0ac84f5bbfb867a8ef41d34624acd1",
                31011026,
            ),
        ),
    ),
    "cpu": RuntimeBuild(
        backend="cpu",
        directory_name=f"llama-{RUNTIME_BUILD}-cpu",
        files=(
            _file(
                f"llama-{RUNTIME_BUILD}-bin-win-cpu-x64.zip",
                "0561a1aa8ec8f4ae3417f272be7ff2b9071460ba9e2baefce8b48203cdd33be5",
                27690439,
            ),
        ),
    ),
}


def select_backend(hardware: Hardware) -> str:
    """Choose the one runtime build this machine should download."""
    gpu = hardware.usable_gpu
    if gpu is None or gpu.dedicated_vram_bytes <= 0:
        return "cpu"
    if gpu.vendor == "nvidia":
        if gpu.cuda_major is not None and gpu.cuda_major >= _MIN_CUDA_MAJOR:
            return "cuda13"
        # An NVIDIA card with an older or unknown driver falls back to Vulkan rather than
        # failing the CUDA runtime load.
        return "vulkan"
    return "vulkan"


def build_for(backend: str) -> RuntimeBuild:
    build = RUNTIME_BUILDS.get(backend)
    if build is None:
        raise ValueError(f"unknown runtime backend {backend!r}")
    return build


def runtime_directory(runtime_root: Path, backend: str) -> Path:
    return runtime_root / build_for(backend).directory_name


def installed_executable(
    runtime_root: Path, backend: str, name: str = "llama-server.exe"
) -> Path | None:
    candidate = runtime_directory(runtime_root, backend) / name
    return candidate if candidate.is_file() else None


def installed_vulkan_executable(runtime_root: Path | None = None) -> Path | None:
    """Locate the installed Vulkan engine executable for the hardware probe, if any."""
    if runtime_root is None:
        from genealogy_pro.ai.local_runtime import supervisor  # noqa: PLC0415 - probe cycle

        active = supervisor.active_supervisor()
        if active is None:
            return None
        runtime_root = active.runtime_root
    return installed_executable(runtime_root, "vulkan", "llama-server.exe")


def cache_directory(cache_root: Path, backend: str) -> Path:
    return cache_root / "runtime" / RUNTIME_BUILD / backend


def download_specs(cache_root: Path, backend: str) -> tuple[DownloadSpec, ...]:
    """The pinned archive download specs for one backend."""
    build = build_for(backend)
    directory = cache_directory(cache_root, backend)
    return tuple(
        DownloadSpec(
            url=item.url,
            destination=directory / item.name,
            size_bytes=item.size_bytes,
            sha256=item.sha256,
            label=item.name,
        )
        for item in build.files
    )


def extract_runtime_archives(archives: Sequence[Path], destination: Path) -> Path:
    """Extract only the server, CLI and DLL files into a fresh runtime folder."""
    staging = destination.with_name(destination.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        for archive in archives:
            with zipfile.ZipFile(archive) as bundle:
                for info in bundle.infolist():
                    if info.is_dir():
                        continue
                    base = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
                    if not (base.lower() in _KEEP_EXECUTABLES or base.lower().endswith(".dll")):
                        continue
                    if ".." in info.filename.replace("\\", "/").split("/"):
                        raise ValueError(  # noqa: TRY301 - staging is cleaned below
                            f"unsafe archive member {info.filename!r}"
                        )
                    with bundle.open(info) as source, open(staging / base, "wb") as out:
                        shutil.copyfileobj(source, out)
        if not (staging / "llama-server.exe").is_file():
            raise ValueError(  # noqa: TRY301 - staging is cleaned below
                "runtime archive did not contain llama-server.exe"
            )
        if destination.exists():
            shutil.rmtree(destination)
        staging.replace(destination)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise
    return destination


def install_runtime(  # noqa: PLR0913 - explicit download targets and progress hook
    backend: str,
    runtime_root: Path,
    cache_root: Path,
    downloader: Downloader,
    *,
    cancel_event: threading.Event | None = None,
    on_bytes: Callable[[int, int], None] | None = None,
) -> Path:
    """Download, verify and extract one backend's pinned archives.

    A failed download or extraction leaves any previously installed runtime for this backend
    untouched, so a bad update never makes the app lose its working engine.
    """
    specs = download_specs(cache_root, backend)
    total = sum(spec.size_bytes for spec in specs)
    completed = 0
    for spec in specs:
        base = completed

        def advance(received: int, _total: int, base: int = base) -> None:
            if on_bytes is not None:
                on_bytes(base + received, total)

        if cancel_event is None and on_bytes is None:
            downloader.download_file(spec)
        else:
            downloader.download_file(
                spec,
                cancel_event=cancel_event,
                on_bytes=advance,
            )
        completed += spec.size_bytes
    archives = tuple(spec.destination for spec in specs)
    destination = runtime_directory(runtime_root, backend)
    return extract_runtime_archives(archives, destination)

"""Pinned llama.cpp runtime manifest, backend selection and safe archive extraction.

Only one backend build is downloaded per machine: CUDA for a supported NVIDIA GPU + driver,
Vulkan for other discrete GPUs, CPU when no usable GPU is present. Every archive is pinned by
its release URL and SHA-256 for its platform: Windows uses ``bin-win-*`` zip archives with
``.exe``/``.dll`` files, Linux uses ``bin-ubuntu-*`` tar.gz archives with ``llama-server``,
``llama-cli`` and shared libraries. Only the server, CLI and library files are extracted into
the runtime folder.
"""

from __future__ import annotations

import shutil
import sys
import tarfile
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
_KEEP_EXECUTABLES: Final[frozenset[str]] = frozenset(
    {"llama-server.exe", "llama-cli.exe", "llama-server", "llama-cli"}
)
_POSIX_EXECUTABLES: Final[tuple[str, ...]] = ("llama-server", "llama-cli")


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

#: Linux builds of the same pinned release; every archive is verified by SHA-256 before use.
RUNTIME_BUILDS_LINUX: Final[dict[str, RuntimeBuild]] = {
    "cuda13": RuntimeBuild(
        backend="cuda13",
        directory_name=f"llama-{RUNTIME_BUILD}-cuda13",
        files=(
            _file(
                f"llama-{RUNTIME_BUILD}-bin-ubuntu-cuda-13.5-x64.tar.gz",
                "e4078b7a78aea389ffdfd27a30b77c3ddbb43fa0aa923db1253c01a49a559294",
                230952691,
            ),
            _file(
                f"cudart-llama-{RUNTIME_BUILD}-bin-ubuntu-cuda-13.5-x64.tar.gz",
                "f0cba6478bff51ac9cf5893e66d179ffbcbd3ffa8ac2334e7eeef8bb529bd49c",
                444080033,
            ),
        ),
    ),
    "vulkan": RuntimeBuild(
        backend="vulkan",
        directory_name=f"llama-{RUNTIME_BUILD}-vulkan",
        files=(
            _file(
                f"llama-{RUNTIME_BUILD}-bin-ubuntu-vulkan-x64.tar.gz",
                "c47129c62dbf55a860acd0e4bb0414fbe557d4998f0a0b74b1f5ba70fd71bb53",
                29342044,
            ),
        ),
    ),
    "cpu": RuntimeBuild(
        backend="cpu",
        directory_name=f"llama-{RUNTIME_BUILD}-cpu",
        files=(
            _file(
                f"llama-{RUNTIME_BUILD}-bin-ubuntu-x64.tar.gz",
                "9e3aa2bfe94f6c991dda3ad4b1f5b4b73cec563123eb9b0a67d2bd0e5012d096",
                24774780,
            ),
        ),
    ),
}


def executable_name(platform_name: str | None = None) -> str:
    """The managed server executable name on a platform."""
    platform = platform_name if platform_name is not None else sys.platform
    return "llama-server.exe" if platform == "win32" else "llama-server"


def _manifest(platform_name: str | None = None) -> dict[str, RuntimeBuild]:
    platform = platform_name if platform_name is not None else sys.platform
    if platform.startswith("linux"):
        return RUNTIME_BUILDS_LINUX
    return RUNTIME_BUILDS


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


def build_for(backend: str, platform_name: str | None = None) -> RuntimeBuild:
    build = _manifest(platform_name).get(backend)
    if build is None:
        raise ValueError(f"unknown runtime backend {backend!r}")
    return build


def runtime_directory(runtime_root: Path, backend: str, platform_name: str | None = None) -> Path:
    return runtime_root / build_for(backend, platform_name).directory_name


def installed_executable(
    runtime_root: Path,
    backend: str,
    name: str | None = None,
    *,
    platform_name: str | None = None,
) -> Path | None:
    platform = platform_name if platform_name is not None else sys.platform
    effective_name = name if name is not None else executable_name(platform)
    candidate = runtime_directory(runtime_root, backend, platform) / effective_name
    return candidate if candidate.is_file() else None


def installed_vulkan_executable(runtime_root: Path | None = None) -> Path | None:
    """Locate the installed Vulkan engine executable for the hardware probe, if any."""
    if runtime_root is None:
        from genealogy_pro.ai.local_runtime import supervisor  # noqa: PLC0415 - probe cycle

        active = supervisor.active_supervisor()
        if active is None:
            return None
        runtime_root = active.runtime_root
    return installed_executable(runtime_root, "vulkan")


def cache_directory(cache_root: Path, backend: str) -> Path:
    return cache_root / "runtime" / RUNTIME_BUILD / backend


def download_specs(
    cache_root: Path, backend: str, platform_name: str | None = None
) -> tuple[DownloadSpec, ...]:
    """The pinned archive download specs for one backend."""
    build = build_for(backend, platform_name)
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


def _safe_member_base(name: str) -> str:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or ".." in normalized.split("/"):
        raise ValueError(f"unsafe archive member {name!r}")
    return normalized.rsplit("/", 1)[-1]


def _is_runtime_file(base: str) -> bool:
    lowered = base.lower()
    if lowered in _KEEP_EXECUTABLES or lowered.endswith(".dll"):
        return True
    return lowered.startswith("lib") and ".so" in lowered


def _extract_zip(archive: Path, staging: Path) -> None:
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            if info.is_dir():
                continue
            base = _safe_member_base(info.filename)
            if not _is_runtime_file(base):
                continue
            with bundle.open(info) as source, open(staging / base, "wb") as out:
                shutil.copyfileobj(source, out)


def _extract_tar(archive: Path, staging: Path) -> None:
    with tarfile.open(archive, "r:*") as bundle:
        for info in bundle.getmembers():
            if not info.isfile():
                continue
            base = _safe_member_base(info.name)
            if not _is_runtime_file(base):
                continue
            source = bundle.extractfile(info)
            if source is None:
                continue
            with source, open(staging / base, "wb") as out:
                shutil.copyfileobj(source, out)


def extract_runtime_archives(archives: Sequence[Path], destination: Path) -> Path:
    """Extract only the server, CLI and library files into a fresh runtime folder."""
    staging = destination.with_name(destination.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        for archive in archives:
            if archive.name.lower().endswith(".zip"):
                _extract_zip(archive, staging)
            else:
                _extract_tar(archive, staging)
        for name in _POSIX_EXECUTABLES:
            candidate = staging / name
            if candidate.is_file():
                candidate.chmod(0o755)
        if not ((staging / "llama-server.exe").is_file() or (staging / "llama-server").is_file()):
            raise ValueError(  # noqa: TRY301 - staging is cleaned below
                "runtime archive did not contain llama-server"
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
    platform_name: str | None = None,
) -> Path:
    """Download, verify and extract one backend's pinned archives.

    A failed download or extraction leaves any previously installed runtime for this backend
    untouched, so a bad update never makes the app lose its working engine.
    """
    specs = download_specs(cache_root, backend, platform_name)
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
    destination = runtime_directory(runtime_root, backend, platform_name)
    return extract_runtime_archives(archives, destination)

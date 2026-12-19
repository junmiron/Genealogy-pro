"""Runtime manifest, backend selection and archive extraction."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest

from genealogy_pro.ai.local_runtime import runtime
from genealogy_pro.ai.local_runtime.downloader import DownloadError, DownloadSpec
from genealogy_pro.ai.local_runtime.hardware import GpuInfo, Hardware


def _gpu(vendor: str, cuda_major: int | None = None) -> Hardware:
    return Hardware(
        gpus=(
            GpuInfo(
                name=f"{vendor} card",
                vendor=vendor,
                dedicated_vram_bytes=16 * 1024**3,
                cuda_major=cuda_major,
                source="test",
            ),
        ),
        ram_bytes=64 * 1024**3,
    )


def _archive(path: Path, names: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as bundle:
        for name in names:
            bundle.writestr(name, b"binary")
    return path


def test_manifest_pins_every_archive_by_sha256_and_release_url() -> None:
    assert set(runtime.RUNTIME_BUILDS) == {"cuda13", "vulkan", "cpu"}
    for backend, build in runtime.RUNTIME_BUILDS.items():
        assert build.backend == backend
        assert build.files
        for item in build.files:
            assert re.fullmatch(r"[0-9a-f]{64}", item.sha256)
            assert item.size_bytes > 0
            assert item.url.startswith(
                "https://github.com/ggml-org/llama.cpp/releases/download/b13465/"
            )
    specs = runtime.download_specs(Path("cache"), "vulkan")
    assert len(specs) == 1
    assert specs[0].destination == Path("cache") / "runtime" / "b13465" / "vulkan" / (
        "llama-b13465-bin-win-vulkan-x64.zip"
    )


def test_backend_selection_by_hardware_and_driver() -> None:
    assert runtime.select_backend(_gpu("nvidia", cuda_major=13)) == "cuda13"
    assert runtime.select_backend(_gpu("nvidia", cuda_major=12)) == "vulkan"
    assert runtime.select_backend(_gpu("nvidia", cuda_major=None)) == "vulkan"
    assert runtime.select_backend(_gpu("amd")) == "vulkan"
    assert runtime.select_backend(Hardware()) == "cpu"


def test_archive_extraction_keeps_only_server_cli_and_dlls(tmp_path: Path) -> None:
    archive = _archive(
        tmp_path / "runtime.zip",
        ["llama-server.exe", "llama-cli.exe", "ggml-cuda.dll", "README.txt", "bin/other.exe"],
    )
    destination = tmp_path / "runtime" / "llama-test-vulkan"
    result = runtime.extract_runtime_archives([archive], destination)
    assert result == destination
    assert sorted(path.name for path in destination.iterdir()) == [
        "ggml-cuda.dll",
        "llama-cli.exe",
        "llama-server.exe",
    ]
    assert not destination.with_name(destination.name + ".staging").exists()


def test_archive_without_server_is_rejected_and_staging_cleaned(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "runtime.zip", ["ggml-cpu.dll", "README.txt"])
    destination = tmp_path / "runtime" / "llama-test-cpu"
    with pytest.raises(ValueError, match="llama-server"):
        runtime.extract_runtime_archives([archive], destination)
    assert not destination.exists()
    assert not destination.with_name(destination.name + ".staging").exists()


def test_failed_download_leaves_no_runtime_installed(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "cpu.zip", ["llama-server.exe", "ggml-cpu.dll"])
    existing = runtime.runtime_directory(tmp_path / "runtime", "cpu")
    existing.mkdir(parents=True)
    (existing / "llama-server.exe").write_bytes(b"old")

    class _FailingDownloader:
        def download_file(self, spec: DownloadSpec, **_kwargs: object) -> None:
            raise DownloadError(f"{spec.label}: checksum mismatch (file discarded)")

    with pytest.raises(DownloadError):
        runtime.install_runtime(
            "cpu",
            tmp_path / "runtime",
            tmp_path / "cache",
            _FailingDownloader(),  # type: ignore[arg-type]
        )
    assert (existing / "llama-server.exe").read_bytes() == b"old"
    assert (
        runtime.installed_executable(tmp_path / "runtime", "cpu") == existing / "llama-server.exe"
    )
    _ = archive


def test_install_runtime_extracts_downloaded_archive(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "cpu.zip", ["llama-server.exe", "ggml-cpu.dll"])

    class _FakeDownloader:
        def download_file(self, spec: DownloadSpec, **_kwargs: object) -> None:
            spec.destination.parent.mkdir(parents=True, exist_ok=True)
            spec.destination.write_bytes(archive.read_bytes())

    result = runtime.install_runtime(
        "cpu",
        tmp_path / "runtime",
        tmp_path / "cache",
        _FakeDownloader(),  # type: ignore[arg-type]
    )
    assert (result / "llama-server.exe").is_file()
    assert runtime.installed_executable(tmp_path / "runtime", "cpu") == result / "llama-server.exe"
    assert runtime.installed_executable(tmp_path / "runtime", "vulkan") is None

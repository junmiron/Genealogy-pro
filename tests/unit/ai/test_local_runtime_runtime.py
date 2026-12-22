"""Runtime manifest, backend selection and archive extraction."""

from __future__ import annotations

import io
import re
import stat
import sys
import tarfile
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


def _tar_archive(path: Path, names: list[str]) -> Path:
    with tarfile.open(path, "w:gz") as bundle:
        for name in names:
            payload = b"binary"
            info = tarfile.TarInfo(name=name)
            info.size = len(payload)
            bundle.addfile(info, io.BytesIO(payload))
    return path


def test_manifest_pins_every_archive_by_sha256_and_release_url() -> None:
    for table in (runtime.RUNTIME_BUILDS, runtime.RUNTIME_BUILDS_LINUX):
        assert set(table) == {"cuda13", "vulkan", "cpu"}
        for backend, build in table.items():
            assert build.backend == backend
            assert build.files
            for item in build.files:
                assert re.fullmatch(r"[0-9a-f]{64}", item.sha256)
                assert item.size_bytes > 0
                assert item.url.startswith(
                    "https://github.com/ggml-org/llama.cpp/releases/download/b13465/"
                )
    specs = runtime.download_specs(Path("cache"), "vulkan", "win32")
    assert len(specs) == 1
    assert specs[0].destination == Path("cache") / "runtime" / "b13465" / "vulkan" / (
        "llama-b13465-bin-win-vulkan-x64.zip"
    )
    linux_specs = runtime.download_specs(Path("cache"), "cuda13", "linux")
    assert [spec.destination.name for spec in linux_specs] == [
        "llama-b13465-bin-ubuntu-cuda-13.5-x64.tar.gz",
        "cudart-llama-b13465-bin-ubuntu-cuda-13.5-x64.tar.gz",
    ]
    assert runtime.executable_name("win32") == "llama-server.exe"
    assert runtime.executable_name("linux") == "llama-server"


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
    existing = runtime.runtime_directory(tmp_path / "runtime", "cpu", "win32")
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
            platform_name="win32",
        )
    assert (existing / "llama-server.exe").read_bytes() == b"old"
    assert (
        runtime.installed_executable(
            tmp_path / "runtime", "cpu", name="llama-server.exe", platform_name="win32"
        )
        == existing / "llama-server.exe"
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
        platform_name="win32",
    )
    assert (result / "llama-server.exe").is_file()
    assert (
        runtime.installed_executable(tmp_path / "runtime", "cpu", platform_name="win32")
        == result / "llama-server.exe"
    )
    assert (
        runtime.installed_executable(tmp_path / "runtime", "vulkan", platform_name="win32") is None
    )


def test_linux_tar_archive_extracts_server_cli_and_shared_libraries(tmp_path: Path) -> None:
    archive = _tar_archive(
        tmp_path / "llama-b13465-bin-ubuntu-x64.tar.gz",
        [
            "llama-b13465/llama-server",
            "llama-b13465/llama-cli",
            "llama-b13465/libggml.so",
            "llama-b13465/libllama.so.1",
            "llama-b13465/README.md",
            "llama-b13465/other-tool",
        ],
    )
    destination = runtime.runtime_directory(tmp_path / "runtime", "cpu", "linux")
    result = runtime.extract_runtime_archives([archive], destination)
    assert result == destination
    assert sorted(path.name for path in destination.iterdir()) == [
        "libggml.so",
        "libllama.so.1",
        "llama-cli",
        "llama-server",
    ]
    if sys.platform != "win32":
        assert stat.S_IMODE((destination / "llama-server").stat().st_mode) & stat.S_IXUSR
    assert (
        runtime.installed_executable(tmp_path / "runtime", "cpu", platform_name="linux")
        == destination / "llama-server"
    )


def test_tar_archive_rejects_traversal_and_missing_server(tmp_path: Path) -> None:
    evil = _tar_archive(tmp_path / "evil.tar.gz", ["llama-b13465/../evil.so"])
    destination = tmp_path / "runtime" / "llama-test-evil"
    with pytest.raises(ValueError, match="unsafe archive member"):
        runtime.extract_runtime_archives([evil], destination)
    assert not destination.exists()

    empty = _tar_archive(tmp_path / "empty.tar.gz", ["llama-b13465/libggml.so"])
    with pytest.raises(ValueError, match="llama-server"):
        runtime.extract_runtime_archives([empty], tmp_path / "runtime" / "llama-test-empty")
    assert not (tmp_path / "runtime" / "llama-test-empty").exists()

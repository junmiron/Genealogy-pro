"""Resumable verified downloads: Range resume, checksum failure, cancel, prior model kept."""

from __future__ import annotations

import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from genealogy_pro.ai.local_runtime.downloader import (
    DownloadCancelled,
    Downloader,
    DownloadError,
    DownloadManager,
    DownloadSpec,
)

CONTENT = bytes(range(256)) * 40  # 10 KiB


class _FileHandler(BaseHTTPRequestHandler):
    content: ClassVar[bytes] = CONTENT
    honor_range: ClassVar[bool] = True
    ranges: ClassVar[list[str]] = []

    def do_GET(self) -> None:  # BaseHTTPRequestHandler API
        range_header = self.headers.get("Range")
        if range_header:
            type(self).ranges.append(range_header)
        start = 0
        if range_header and type(self).honor_range:
            start = int(range_header.removeprefix("bytes=").split("-")[0])
            self.send_response(206)
            self.send_header(
                "Content-Range", f"bytes {start}-{len(self.content) - 1}/{len(self.content)}"
            )
        else:
            self.send_response(200)
        body = self.content[start:]
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture()
def file_server() -> Any:
    _FileHandler.content = CONTENT
    _FileHandler.honor_range = True
    _FileHandler.ranges = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FileHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/model.gguf"
    httpd.shutdown()
    thread.join(timeout=5)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _spec(url: str, destination: Path, data: bytes = CONTENT) -> DownloadSpec:
    return DownloadSpec(
        url=url,
        destination=destination,
        size_bytes=len(data),
        sha256=_sha(data),
        label="model.gguf",
    )


def test_successful_download_writes_atomically_and_reports_progress(
    file_server: str, tmp_path: Path
) -> None:
    spec = _spec(file_server, tmp_path / "model.gguf")
    progress: list[int] = []
    downloader = Downloader(chunk_size=1024, free_disk=lambda _path: 10**12)
    downloader.download_file(spec, on_bytes=lambda received, _total: progress.append(received))

    destination = tmp_path / "model.gguf"
    assert destination.read_bytes() == CONTENT
    assert not (tmp_path / "model.gguf.part").exists()
    assert progress[-1] == len(CONTENT)


def test_interrupted_download_resumes_with_range(file_server: str, tmp_path: Path) -> None:
    destination = tmp_path / "model.gguf"
    part = tmp_path / "model.gguf.part"
    part.write_bytes(CONTENT[:3000])
    downloader = Downloader(free_disk=lambda _path: 10**12)
    progress: list[int] = []
    downloader.download_file(
        _spec(file_server, destination), on_bytes=lambda r, _t: progress.append(r)
    )

    assert destination.read_bytes() == CONTENT
    assert _FileHandler.ranges == ["bytes=3000-"]
    assert progress[0] == 3000
    assert progress[-1] == len(CONTENT)
    assert not part.exists()


def test_server_that_ignores_range_restarts_cleanly(file_server: str, tmp_path: Path) -> None:
    _FileHandler.honor_range = False
    destination = tmp_path / "model.gguf"
    (tmp_path / "model.gguf.part").write_bytes(CONTENT[:1000])
    Downloader(free_disk=lambda _path: 10**12).download_file(_spec(file_server, destination))
    assert destination.read_bytes() == CONTENT


def test_checksum_mismatch_discards_staged_file_and_names_it(
    file_server: str, tmp_path: Path
) -> None:
    destination = tmp_path / "model.gguf"
    spec = DownloadSpec(
        url=file_server,
        destination=destination,
        size_bytes=len(CONTENT),
        sha256="0" * 64,
        label="gemma-bad.gguf",
    )
    with pytest.raises(DownloadError) as error:
        Downloader(free_disk=lambda _path: 10**12).download_file(spec)
    message = str(error.value)
    assert "gemma-bad.gguf" in message and "checksum mismatch" in message
    assert not destination.exists()
    assert not (tmp_path / "model.gguf.part").exists()


def test_failed_update_keeps_the_previously_verified_model(
    file_server: str, tmp_path: Path
) -> None:
    destination = tmp_path / "model.gguf"
    destination.write_bytes(b"previous verified model")
    spec = DownloadSpec(
        url=file_server,
        destination=destination,
        size_bytes=len(CONTENT),
        sha256="f" * 64,
        label="model.gguf",
    )
    with pytest.raises(DownloadError):
        Downloader(free_disk=lambda _path: 10**12).download_file(spec)
    assert destination.read_bytes() == b"previous verified model"


def test_cancel_stops_promptly_and_leaves_destination_absent(
    file_server: str, tmp_path: Path
) -> None:
    destination = tmp_path / "model.gguf"
    cancel = threading.Event()

    def on_bytes(received: int, _total: int) -> None:
        if received >= 1024:
            cancel.set()

    with pytest.raises(DownloadCancelled):
        Downloader(chunk_size=1024, free_disk=lambda _path: 10**12).download_file(
            _spec(file_server, destination), cancel_event=cancel, on_bytes=on_bytes
        )
    assert not destination.exists()


def test_free_space_and_https_are_checked_before_transfer(file_server: str, tmp_path: Path) -> None:
    destination = tmp_path / "model.gguf"
    with pytest.raises(DownloadError) as error:
        Downloader(free_disk=lambda _path: 10).download_file(_spec(file_server, destination))
    assert "free disk space" in str(error.value)
    remote = DownloadSpec(
        url="http://example.com/model.gguf",
        destination=destination,
        size_bytes=1,
        sha256="0" * 64,
    )
    with pytest.raises(DownloadError) as error:
        Downloader(free_disk=lambda _path: 10**12).download_file(remote)
    assert "HTTPS" in str(error.value)


def test_manager_runs_one_download_at_a_time_and_reports_done(tmp_path: Path) -> None:
    gate = threading.Event()
    started = threading.Event()

    class _FakeDownloader:
        def download_file(self, spec: DownloadSpec, **_kwargs: Any) -> None:
            started.set()
            gate.wait(timeout=5)
            spec.destination.write_bytes(b"ok")

    manager = DownloadManager(downloader=_FakeDownloader())  # type: ignore[arg-type]
    spec = DownloadSpec(
        url="https://example.test/x.gguf",
        destination=tmp_path / "x.gguf",
        size_bytes=2,
        sha256=_sha(b"ok"),
        label="x.gguf",
    )
    done: list[bool] = []
    assert manager.start("x", [spec], on_done=lambda: done.append(True)) is True
    assert started.wait(timeout=5)
    assert manager.start("y", [spec]) is False
    snapshot = manager.snapshot()
    assert snapshot is not None and snapshot.state == "downloading"
    assert snapshot.total_bytes == 2
    gate.set()
    manager.join(timeout=5)
    final = manager.snapshot()
    assert final is not None and final.state == "done"
    assert final.bytes_received == 2
    assert done == [True]

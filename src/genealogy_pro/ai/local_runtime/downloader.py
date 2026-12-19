"""Verified, resumable downloads into per-user storage.

Files go to a ``.part`` staging file, resume with HTTP Range when interrupted, are streamed
through SHA-256, and only replace their destination with an atomic rename after the checksum
matches. A checksum mismatch discards the staged file; an existing verified destination is never
removed when a later download fails.
"""

from __future__ import annotations

import hashlib
import shutil
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

CHUNK_SIZE = 64 * 1024
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class DownloadError(RuntimeError):
    """A download was refused, interrupted or failed verification."""


class DownloadCancelled(DownloadError):
    """The user cancelled the active transfer."""


@dataclass(frozen=True, slots=True)
class DownloadSpec:
    """One file to fetch with its pinned size and SHA-256."""

    url: str
    destination: Path
    size_bytes: int
    sha256: str
    label: str = ""

    @property
    def display_name(self) -> str:
        return self.label or self.destination.name


def _source_allowed(url: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme == "https":
        return True
    return parts.scheme == "http" and (parts.hostname or "").lower() in _LOOPBACK_HOSTS


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


class Downloader:
    """Synchronous single-file downloader with verification and cancellation."""

    def __init__(
        self,
        *,
        urlopen: Callable[..., Any] = urllib.request.urlopen,
        free_disk: Callable[[Path], int] | None = None,
        chunk_size: int = CHUNK_SIZE,
    ) -> None:
        self._urlopen = urlopen
        self._free_disk = free_disk
        self.chunk_size = chunk_size

    def _free_bytes(self, path: Path) -> int:
        if self._free_disk is not None:
            return int(self._free_disk(path))
        return int(shutil.disk_usage(path).free)

    def download_file(  # noqa: PLR0912, PLR0915 - one linear transfer protocol
        self,
        spec: DownloadSpec,
        *,
        cancel_event: threading.Event | None = None,
        on_bytes: Callable[[int, int], None] | None = None,
    ) -> None:
        name = spec.display_name
        if not _source_allowed(spec.url):
            raise DownloadError(f"{name}: download source must use HTTPS")
        destination = spec.destination
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_file():
            try:
                if (
                    destination.stat().st_size == spec.size_bytes
                    and _sha256_of(destination) == spec.sha256.lower()
                ):
                    if on_bytes is not None:
                        on_bytes(spec.size_bytes, spec.size_bytes)
                    return
            except OSError:
                pass
        part = destination.with_name(destination.name + ".part")

        def check_cancel() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled(f"{name}: download cancelled")

        check_cancel()
        existing = part.stat().st_size if part.is_file() else 0
        if existing > spec.size_bytes:
            part.unlink(missing_ok=True)
            existing = 0
        needed = max(0, spec.size_bytes - existing)
        if needed > self._free_bytes(destination.parent):
            raise DownloadError(f"{name}: not enough free disk space ({needed} bytes needed)")
        total = spec.size_bytes
        received = existing
        if on_bytes is not None:
            on_bytes(received, total)

        if existing < spec.size_bytes:
            headers = {"Accept-Encoding": "identity"}
            if existing > 0:
                headers["Range"] = f"bytes={existing}-"
            request = urllib.request.Request(spec.url, headers=headers)
            try:
                response = self._urlopen(request, timeout=30)
            except urllib.error.HTTPError as error:
                raise DownloadError(f"{name}: HTTP {error.code}") from error
            except (OSError, ValueError) as error:
                raise DownloadError(f"{name}: {error}") from error
            try:
                status = int(getattr(response, "status", 200) or 200)
                mode = "ab" if existing > 0 and status == 206 else "wb"
                if mode == "wb" and existing > 0:
                    received = 0
                    if on_bytes is not None:
                        on_bytes(0, total)
                with open(part, mode) as handle:
                    while True:
                        check_cancel()
                        chunk = response.read(self.chunk_size)
                        if not chunk:
                            break
                        handle.write(chunk)
                        received += len(chunk)
                        if on_bytes is not None:
                            on_bytes(received, total)
                        check_cancel()
            except DownloadError:
                raise
            except OSError as error:
                raise DownloadError(f"{name}: {error}") from error
            finally:
                close = getattr(response, "close", None)
                if callable(close):
                    close()

        check_cancel()
        final_size = part.stat().st_size if part.is_file() else 0
        if final_size > spec.size_bytes:
            part.unlink(missing_ok=True)
            raise DownloadError(f"{name}: server sent more bytes than expected")
        if final_size != spec.size_bytes:
            raise DownloadError(
                f"{name}: incomplete download ({final_size} of {spec.size_bytes} bytes)"
            )
        actual = _sha256_of(part)
        if actual.lower() != spec.sha256.lower():
            part.unlink(missing_ok=True)
            raise DownloadError(f"{name}: checksum mismatch (file discarded)")
        part.replace(destination)


@dataclass(slots=True)
class DownloadProgress:
    """The observable state of the active or most recent download."""

    label: str
    file_name: str
    bytes_received: int
    total_bytes: int
    state: str  # downloading | verifying | done | failed | cancelled
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "label": self.label,
            "file_name": self.file_name,
            "bytes_received": self.bytes_received,
            "total_bytes": self.total_bytes,
            "state": self.state,
            "error": self.error,
        }


class DownloadManager:
    """Runs at most one background download and publishes its progress."""

    def __init__(self, downloader: Downloader | None = None) -> None:
        self.downloader = downloader if downloader is not None else Downloader()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._progress: DownloadProgress | None = None

    @property
    def active(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def snapshot(self) -> DownloadProgress | None:
        with self._lock:
            if self._progress is None:
                return None
            return DownloadProgress(
                label=self._progress.label,
                file_name=self._progress.file_name,
                bytes_received=self._progress.bytes_received,
                total_bytes=self._progress.total_bytes,
                state=self._progress.state,
                error=self._progress.error,
            )

    def start(
        self,
        label: str,
        specs: Sequence[DownloadSpec],
        *,
        on_done: Callable[[], None] | None = None,
        on_failed: Callable[[Exception], None] | None = None,
    ) -> bool:
        """Start a download; returns False when another one is already running."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            if not specs:
                return False
            self._cancel = threading.Event()
            total = sum(spec.size_bytes for spec in specs)
            self._progress = DownloadProgress(
                label=label,
                file_name=specs[0].display_name,
                bytes_received=0,
                total_bytes=total,
                state="downloading",
            )
            thread = threading.Thread(
                target=self._run,
                args=(tuple(specs), on_done, on_failed),
                name="gpro-download",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return True

    def _run(
        self,
        specs: tuple[DownloadSpec, ...],
        on_done: Callable[[], None] | None,
        on_failed: Callable[[Exception], None] | None,
    ) -> None:
        completed = 0
        total = sum(spec.size_bytes for spec in specs)
        try:
            for spec in specs:
                base = completed
                with self._lock:
                    if self._progress is not None:
                        self._progress.file_name = spec.display_name
                        self._progress.bytes_received = base
                        self._progress.state = "downloading"

                def advance(
                    received: int,
                    _total: int,
                    spec: DownloadSpec = spec,
                    base: int = base,
                ) -> None:
                    with self._lock:
                        if self._progress is not None:
                            self._progress.file_name = spec.display_name
                            self._progress.bytes_received = base + received

                self.downloader.download_file(spec, cancel_event=self._cancel, on_bytes=advance)
                completed += spec.size_bytes
                with self._lock:
                    if self._progress is not None:
                        self._progress.bytes_received = completed
            with self._lock:
                if self._progress is not None:
                    self._progress.state = "done"
                    self._progress.bytes_received = total
                    self._progress.file_name = specs[-1].display_name
            if on_done is not None:
                on_done()
        except DownloadCancelled as error:
            with self._lock:
                if self._progress is not None:
                    self._progress.state = "cancelled"
                    self._progress.error = str(error)
        except Exception as error:
            with self._lock:
                if self._progress is not None:
                    self._progress.state = "failed"
                    self._progress.error = str(error)
            if on_failed is not None:
                on_failed(error)

    def cancel(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._cancel.set()

    def join(self, timeout: float | None = None) -> None:
        with self._lock:
            thread = self._thread
            label = self._progress.label if self._progress is not None else None
        if thread is not None:
            thread.join(timeout=timeout)
        _ = label

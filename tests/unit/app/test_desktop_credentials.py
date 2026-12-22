"""Per-user credential storage: DPAPI on Windows, user-only file elsewhere, or on corruption."""

from __future__ import annotations

import stat
import sys
from pathlib import Path

import pytest

from genealogy_pro.app import credentials


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
def test_dpapi_round_trip_and_no_plaintext_on_disk(tmp_path: Path) -> None:
    path = tmp_path / "secrets.bin"
    credentials.save_secret(path, "sk-test-12345")
    assert b"sk-test-12345" not in path.read_bytes()
    assert credentials.load_secret(path) == "sk-test-12345"
    assert credentials.has_secret(path)
    credentials.clear_secret(path)
    assert credentials.load_secret(path) is None


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX user-only file behaviour")
def test_posix_round_trip_writes_user_only_file(tmp_path: Path) -> None:
    path = tmp_path / "secrets.bin"
    credentials.save_secret(path, "sk-test-12345")
    assert credentials.load_secret(path) == "sk-test-12345"
    assert credentials.has_secret(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    credentials.clear_secret(path)
    assert credentials.load_secret(path) is None


def test_corrupt_or_missing_blob_is_reported_missing(tmp_path: Path) -> None:
    assert credentials.load_secret(tmp_path / "missing.bin") is None
    path = tmp_path / "secrets.bin"
    path.write_bytes(b"not a protected blob")
    assert credentials.unprotect_secret(b"not a protected blob") is None
    assert credentials.load_secret(path) is None

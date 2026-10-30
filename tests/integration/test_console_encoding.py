"""End-to-end encoding: a real subprocess printing a real name on a cp1252 console (Task 1.7).

The unit wiring (`tests/unit/test_stdio_encoding.py`) proves `ensure_stream_utf8` reconfigures
a stream; this proves the shipped command actually survives Windows' cp1252 default console.
The name deliberately contains characters cp1252 cannot encode (Ń, ł, Ł): without the
reconfiguration the child dies with UnicodeEncodeError, and the researcher loses the last
line of output exactly when the write already succeeded.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"

HARD_NAME = "Muñoz Wójcik Lefèvre"


def run_gpro(args: list[str], encoding: str) -> subprocess.CompletedProcess[bytes]:
    env = {**os.environ, "PYTHONPATH": str(SRC_DIR), "PYTHONIOENCODING": encoding}
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import sys;from genealogy_pro.app.cli import main;sys.exit(main(sys.argv[1:]))",
            *args,
        ],
        capture_output=True,
        env=env,
        cwd=REPO_ROOT,
        timeout=60,
        check=False,  # the exit code is the assertion under test
    )


def test_a_real_console_printing_the_hard_name_survives_cp1252(tmp_path: Path) -> None:
    scan = tmp_path / f"{HARD_NAME}.jpg"
    scan.write_bytes(b"\xff\xd8\xff\xe0 fake jpeg bytes")
    db_path = tmp_path / "genealogy.db"

    init = run_gpro(["db", "init", "--db", str(db_path)], "cp1252")
    assert init.returncode == 0, init.stderr.decode("utf-8", "replace")

    captured = run_gpro(
        [
            "capture",
            "media",
            str(scan),
            "--db",
            str(db_path),
            "--library",
            str(tmp_path / "media"),
        ],
        "cp1252",
    )

    stdout = captured.stdout.decode("utf-8", "replace")
    stderr = captured.stderr.decode("utf-8", "replace")
    assert captured.returncode == 0, stderr
    assert HARD_NAME in stdout, (stdout, stderr)
    assert "UnicodeEncodeError" not in stderr


@pytest.mark.parametrize("encoding", ["utf-8", "cp1252"])
def test_the_hard_name_survives_under_both_console_encodings(tmp_path: Path, encoding: str) -> None:
    """Same promise on a UTF-8 console (Windows Terminal default) and the legacy one."""
    db_path = tmp_path / "genealogy.db"
    assert run_gpro(["db", "init", "--db", str(db_path)], encoding).returncode == 0

    person_sql = (
        "INSERT INTO person (id, normalized_name, created_at) VALUES "
        "('PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7', "
        f"'{HARD_NAME}', '2026-10-30T09:00:00+00:00')"
    )
    conn = sqlite3.connect(db_path)
    conn.execute(person_sql)
    conn.commit()
    conn.close()

    scan = tmp_path / "scan.jpg"
    scan.write_bytes(b"\xff\xd8\xff\xe0 fake jpeg bytes")
    captured = run_gpro(
        [
            "capture",
            "media",
            str(scan),
            "--db",
            str(db_path),
            "--library",
            str(tmp_path / "media"),
            "--person",
            "PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
        ],
        encoding,
    )
    assert captured.returncode == 0, captured.stderr.decode("utf-8", "replace")
    assert "PER-018f3e2a" in captured.stdout.decode("utf-8", "replace")

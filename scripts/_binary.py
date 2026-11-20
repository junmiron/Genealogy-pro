"""Resolve the ``gpro`` executable for the acceptance scripts (SPEC 14).

The acceptance scripts drive the real binary rather than library functions, so they need a
path to it. A hardcoded Windows path (``.venv/Scripts/gpro.exe``) made them unrunnable on
Linux CI and silently unusable on a stale virtualenv. Resolution order:

1. ``GPRO_BIN`` environment variable (explicit override, absolute or relative path).
2. The platform's virtualenv location (``.venv/Scripts/gpro.exe`` on Windows,
   ``.venv/bin/gpro`` on POSIX) -- the path ``uv sync`` creates.
3. ``shutil.which("gpro")`` -- a binary on ``PATH`` (e.g. an installed wheel).

Returning ``None`` (rather than a path that does not exist) lets the caller print the loud
exit-2 message the SPEC requires, instead of a confusing ``FileNotFoundError`` later.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def resolve_gpro() -> Path | None:
    """Return the path to a runnable ``gpro`` binary, or ``None`` if none is found."""
    override = os.environ.get("GPRO_BIN")
    if override:
        candidate = Path(override)
        if not candidate.is_absolute():
            candidate = ROOT / candidate
        if candidate.is_file():
            return candidate

    if sys.platform == "win32":
        venv_candidate = ROOT / ".venv" / "Scripts" / "gpro.exe"
    else:
        venv_candidate = ROOT / ".venv" / "bin" / "gpro"
    if venv_candidate.is_file():
        return venv_candidate

    on_path = shutil.which("gpro")
    if on_path is not None:
        return Path(on_path)

    return None

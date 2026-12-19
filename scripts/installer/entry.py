"""Frozen entry point for both desktop executables.

`gpro.exe` is the console CLI; `GenealogyPro.exe` opens the desktop window directly.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _ensure_streams() -> None:
    """A windowed PyInstaller process starts with no stdout/stderr; logging needs real streams."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 - process stream
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 - process stream


def main() -> int:
    _ensure_streams()
    if Path(sys.executable).stem.lower() == "genealogypro":
        from genealogy_pro.app.desktop import run_desktop  # noqa: PLC0415 - windowed exe only

        return run_desktop()
    from genealogy_pro.app.cli import main as cli_main  # noqa: PLC0415 - console exe only

    return cli_main()


if __name__ == "__main__":
    sys.exit(main())

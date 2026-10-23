"""Process exit codes for `gpro`, in one place so handlers and tests agree on what failed.

Kept separate from `cli.py` because command handlers live in their own modules and must return the
same codes without importing the parser back (which would close an import cycle).
"""

from __future__ import annotations

from typing import Final

EXIT_OK: Final[int] = 0
#: Unknown command or malformed arguments — argparse's own convention.
EXIT_USAGE_ERROR: Final[int] = 2
#: Command exists in the plan but has no implementation yet, with the task that will build it.
EXIT_NOT_IMPLEMENTED: Final[int] = 3
#: The command ran and failed for a real reason (bad data, refused migration, unreadable file).
EXIT_FAILURE: Final[int] = 4

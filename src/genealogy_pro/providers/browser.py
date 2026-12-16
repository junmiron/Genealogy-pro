"""The optional browser component, detected rather than assumed.

Assisted search is the only feature that needs Playwright. When the `assisted` extra is not
installed the app still imports and serves: every source stays manual, with the paste box and the
link it already offers. Nothing here imports Playwright at module import time.
"""

from __future__ import annotations

import importlib.util

#: The access method a source must derive for a search in the app to be offered at all.
ASSISTED_METHOD = "assisted"


def browser_available() -> bool:
    """Whether the `assisted` extra's Playwright is importable in this environment."""
    return importlib.util.find_spec("playwright") is not None


def assisted_permitted(method: str) -> bool:
    """One search in the app needs both the source's method and the browser component.

    A manual source keeps the link and the paste box; an assisted source without the extra
    behaves the same way, because a button that cannot open a browser is worse than no button.
    """
    return method == ASSISTED_METHOD and browser_available()

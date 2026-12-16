"""What a source recipe is: where to go, how to fill, how to read, and what the page was.

A recipe is data plus a few pure page operations. It never decides whether a search is allowed
(the access profile does) and it never writes to the tree (the intake corridor does).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

#: What a loaded page turned out to be. `unrecognized` is a failure, never "nothing found".
PageKind = Literal["results", "no_results", "challenge", "blocked", "unrecognized"]

#: A Playwright page. Loosely typed on purpose: Playwright is an optional extra, so importing
#: its types here would stop this module (and the app) from loading when the extra is absent.
Page = Any

#: A challenge the relay can show as an image with a text answer, or one it cannot.
ChallengeKind = Literal["image", "widget", "unknown"]


@dataclass(frozen=True, slots=True)
class SearchQuery:
    """The fields a source's form is filled with. Empty means the page's own default."""

    surname: str
    given_name: str = ""
    date_from: str = ""
    date_to: str = ""


@dataclass(frozen=True, slots=True)
class Challenge:
    """The captcha as the page shows it.

    `image_selector` is the element relayed as a picture; `input_selector` is where the user's
    answer is typed; `submit_selector` sends it. A `widget` challenge has no image to relay and
    needs the visible window instead.
    """

    kind: ChallengeKind
    image_selector: str | None = None
    input_selector: str | None = None
    submit_selector: str | None = None
    note: str = ""


class Recipe(Protocol):
    """One source's page, described once."""

    source_id: str
    allowed_hosts: tuple[str, ...]

    def search_url(self, query: SearchQuery) -> str: ...

    def fill(self, page: Page, query: SearchQuery) -> None: ...

    def classify(self, page: Page) -> PageKind: ...

    def challenge(self, page: Page) -> Challenge | None: ...

    def submit(self, page: Page) -> None: ...

    def rows(self, page: Page) -> str: ...

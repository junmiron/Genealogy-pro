"""CEMLA's search page: open, fill, relay the captcha, read the table.

The selectors describe the page the audit saw on 2026-12-14 (a POST form with Lastname, Name,
DateFrom and DateTo behind a BotDetect image captcha). A layout that no longer matches any of them
classifies as ``unrecognized``: a failure, never "nothing found". Every row is emitted as a
tab-separated header plus passenger lines, the shape ``review.arrivals.parse_arrivals`` reads.
"""

from __future__ import annotations

from typing import Final
from urllib.parse import urlencode

from genealogy_pro.providers.recipes.base import (
    Challenge,
    Page,
    PageKind,
    Recipe,
    SearchQuery,
)

SOURCE_ID: Final[str] = "cemla"
ALLOWED_HOSTS: Final[tuple[str, ...]] = ("search.cemla.com", "cemla.com", "www.cemla.com")
BASE_URL: Final[str] = "https://search.cemla.com/"

_CAPTCHA_IMAGE: Final[str] = "img.bd-captcha, img.captcha, #captcha-image, img[alt*='aptcha']"
_CAPTCHA_INPUT: Final[str] = "input[name*='Captcha'], #captcha-input, input.captcha"
_SUBMIT: Final[str] = "button[type='submit'], input[type='submit']"
_RESULTS_TABLE: Final[str] = "table.results, table:has(th:has-text('Apellido'))"
_NO_RESULTS: Final[str] = "text=/no se (encontraron|han encontrado) resultados/i"
_BLOCKED: Final[str] = "text=/access denied|403 forbidden|request blocked|acceso denegado/i"


def _seen(page: Page, selector: str) -> bool:
    return bool(page.locator(selector).count())


def search_url(query: SearchQuery) -> str:
    params: dict[str, str] = {}
    if query.surname:
        params["Lastname"] = query.surname
    if query.given_name:
        params["Name"] = query.given_name
    if query.date_from:
        params["DateFrom"] = query.date_from
    if query.date_to:
        params["DateTo"] = query.date_to
    return f"{BASE_URL}?{urlencode(params)}" if params else BASE_URL


def fill(page: Page, query: SearchQuery) -> None:
    for field, value in (
        ("Lastname", query.surname),
        ("Name", query.given_name),
        ("DateFrom", query.date_from),
        ("DateTo", query.date_to),
    ):
        locator = page.locator(f"input[name='{field}']")
        if value and locator.count() > 0:
            locator.first.fill(value)


def challenge(page: Page) -> Challenge | None:
    if _seen(page, _CAPTCHA_IMAGE):
        return Challenge(
            kind="image",
            image_selector=_CAPTCHA_IMAGE,
            input_selector=_CAPTCHA_INPUT,
            submit_selector=_SUBMIT,
            note="the image captcha guards the search",
        )
    if _seen(page, "iframe[src*='captcha'], div[id*='captcha']"):
        return Challenge(
            kind="widget",
            note="the challenge is a widget, not a picture with a text answer",
        )
    return None


def classify(page: Page) -> PageKind:
    if _seen(page, _BLOCKED):
        return "blocked"
    if challenge(page) is not None:
        return "challenge"
    if _seen(page, _RESULTS_TABLE):
        return "results"
    if _seen(page, _NO_RESULTS):
        return "no_results"
    return "unrecognized"


def submit(page: Page) -> None:
    locator = page.locator(_SUBMIT)
    if locator.count() > 0:
        locator.first.click()


def rows(page: Page) -> str:
    """The results table as tab-separated header and lines, or "" when there is no table."""
    table = page.locator(_RESULTS_TABLE).first
    if table.count() == 0:
        return ""
    headers = [cell.inner_text().strip() for cell in table.locator("th").all()]
    if not headers:
        first = table.locator("tr").first.locator("td").all()
        headers = [cell.inner_text().strip() for cell in first]
    lines: list[str] = []
    for row in table.locator("tr").all():
        cells = [cell.inner_text().strip().replace("\t", " ") for cell in row.locator("td").all()]
        if len(cells) > 1 and any(cells):
            lines.append("\t".join(cells))
    if not headers or not lines:
        return ""
    return "\n".join(["\t".join(headers), *lines])


class CemlaRecipe:
    """The module's page functions as one `Recipe` object a session can open."""

    source_id = SOURCE_ID
    allowed_hosts = ALLOWED_HOSTS
    search_url = staticmethod(search_url)
    fill = staticmethod(fill)
    classify = staticmethod(classify)
    challenge = staticmethod(challenge)
    submit = staticmethod(submit)
    rows = staticmethod(rows)


RECIPE: Recipe = CemlaRecipe()

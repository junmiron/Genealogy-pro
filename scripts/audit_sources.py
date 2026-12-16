"""Observe a country pack's sources and write down what was seen.

Usage::

    uv run python scripts/audit_sources.py <pack-id>

The script collects facts -- robots.txt, HTTP status, redirects, forms, captcha or login
markers -- and writes them under ``.scratch/reports/source-audit/``. It never edits a pack, never
decides what a site's terms mean, and never sends a name taken from the researcher's database:
the only search terms it uses are the fixed test name below.

A source whose recorded terms forbid automated access is not contacted at all: the report says
so and asks the reader to try the link by hand. Every request is spaced, and the walk stops at
the first captcha, login, 403, 429 or challenge page -- it never tries to get past one and never
disguises the browser.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import yaml

ROOT: Final[Path] = Path(__file__).resolve().parent.parent
DEFAULT_PACKS_DIR: Final[Path] = ROOT / "packs"
DEFAULT_OUT: Final[Path] = ROOT / ".scratch" / "reports" / "source-audit"

#: The only search terms the audit may send. Never a person from the database.
TEST_SURNAME: Final[str] = "Ferreiro"
TEST_GIVEN_NAME: Final[str] = "Manuel"

#: Seconds between two page opens for one pack. A site is a correspondent, not a target.
REQUEST_SPACING: Final[float] = 3.0

#: Statuses that mean "stop": the site has answered with a block, not a page.
STOP_STATUSES: Final[frozenset[int]] = frozenset({401, 403, 429, 503})

#: Words that mark a barrier in the page's title or text, grouped by what they mean.
MARKERS: Final[dict[str, tuple[str, ...]]] = {
    "captcha": ("captcha", "recaptcha", "hcaptcha", "no soy un robot", "not a robot"),
    "login": (
        "iniciar sesion",
        "iniciar sesión",
        "log in",
        "login",
        "sign in",
        "contraseña",
        "password",
    ),
    "blocked": (
        "access denied",
        "forbidden",
        "blocked",
        "just a moment",
        "attention required",
        "cloudflare",
    ),
}


@dataclass(frozen=True, slots=True)
class PageObservation:
    """What one page showed, as data: the agent reads it and judges."""

    url: str
    final_url: str
    status: int | None
    redirects: tuple[str, ...] = ()
    title: str = ""
    forms: tuple[dict[str, Any], ...] = ()
    markers: tuple[str, ...] = ()
    error: str | None = None


@dataclass(frozen=True, slots=True)
class RobotsObservation:
    """robots.txt as fetched: its status, whether a wildcard group disallows everything, text."""

    url: str
    status: int | None
    disallow_all: bool = False
    text: str | None = None
    error: str | None = None


#: What the audit calls to open one page. The Playwright observer is the default; tests pass a
#: local stand-in so no test touches the network.
PageObserver = Callable[[str], PageObservation]
RobotsFetcher = Callable[[str], RobotsObservation]


def _markers(title: str, text: str) -> tuple[str, ...]:
    """The barrier kinds the page's words contain, in a stable order."""
    haystack = f"{title}\n{text}".casefold()
    found = [kind for kind, words in MARKERS.items() if any(word in haystack for word in words)]
    return tuple(found)


def _forms_from_html(html: str) -> tuple[dict[str, Any], ...]:
    """Forms as action, method and input names -- enough to see what a page asks for."""
    forms: list[dict[str, Any]] = []
    for block in re.findall(r"<form\b[^>]*>.*?</form>", html, re.IGNORECASE | re.DOTALL):
        opening = re.match(r"<form\b[^>]*>", block, re.IGNORECASE)
        tag = opening.group(0) if opening else block
        action = re.search(r'action="([^"]*)"', tag, re.IGNORECASE)
        method = re.search(r'method="([^"]*)"', tag, re.IGNORECASE)
        inputs = re.findall(
            r"<(?:input|select|textarea)\b[^>]*\bname=\"([^\"]+)\"", block, re.IGNORECASE
        )
        forms.append(
            {
                "action": action.group(1) if action else "",
                "method": (method.group(1) if method else "get").lower(),
                "inputs": inputs,
            }
        )
    return tuple(forms)


def _title_from_html(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    return " ".join(match.group(1).split()) if match else ""


def observe_html(
    url: str, *, status: int | None, html: str, final_url: str | None = None
) -> PageObservation:
    """The observation of an already-fetched page: shared by the browser and the test stand-in."""
    title = _title_from_html(html)
    text = re.sub(r"<[^>]+>", " ", html)
    forms = _forms_from_html(html)
    #: A login form says so in its action and input names, not only in its visible text.
    form_words = " ".join(f"{form['action']} {' '.join(form['inputs'])}" for form in forms)
    return PageObservation(
        url=url,
        final_url=final_url or url,
        status=status,
        title=title,
        forms=forms,
        markers=_markers(title, f"{text}\n{form_words}"),
    )


def fetch_robots(url: str, *, timeout: float = 10.0) -> RobotsObservation:
    """Read ``/robots.txt`` for a URL's host. Absence is recorded as absent, not as a guess."""
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return RobotsObservation(url=url, status=None, error="not an absolute http(s) address")
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        request = Request(robots_url, headers={"User-Agent": "gpro-source-audit"})
        with urlopen(request, timeout=timeout) as answer:  # http(s) only: checked above
            status = answer.status
            text = answer.read().decode("utf-8", errors="replace")
    except HTTPError as error:
        return RobotsObservation(url=robots_url, status=error.code, error=f"HTTP {error.code}")
    except (URLError, OSError) as error:
        return RobotsObservation(url=robots_url, status=None, error=str(error))
    wildcard = re.search(r"(?ims)^user-agent:\s*\*\s*$(.*?)(?=^user-agent:|\Z)", text)
    disallow_all = bool(wildcard and re.search(r"(?im)^disallow:\s*/\s*$", wildcard.group(1)))
    return RobotsObservation(
        url=robots_url, status=status, disallow_all=disallow_all, text=text[:4000]
    )


def observe_with_playwright(  # pragma: no cover - needs a browser
    url: str, *, timeout_ms: int = 20000
) -> PageObservation:
    """Open one page in Chromium and record what it shows. No user-agent tricks, no clicks."""
    from playwright.sync_api import Error as PlaywrightError  # noqa: PLC0415
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            redirects: list[str] = []
            page.on("response", lambda response: redirects.append(response.url))
            try:
                response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            except PlaywrightError as error:
                return PageObservation(url=url, final_url=url, status=None, error=str(error))
            status = response.status if response is not None else None
            html = page.content()
            observed = observe_html(url, status=status, html=html, final_url=page.url)
            return PageObservation(
                url=observed.url,
                final_url=observed.final_url,
                status=observed.status,
                redirects=tuple(dict.fromkeys(redirects[1:])),
                title=observed.title,
                forms=observed.forms,
                markers=observed.markers,
            )
        finally:
            browser.close()


def _search_url(register: Mapping[str, Any], base: str) -> str:
    template = str(register.get("search_url_template") or base)
    return (
        template.replace("{surname}", TEST_SURNAME)
        .replace("{given_name}", TEST_GIVEN_NAME)
        .replace("{year}", "")
    )


def audit_source(
    register: Mapping[str, Any],
    *,
    observe: PageObserver,
    robots: RobotsFetcher = fetch_robots,
    spacing: float = REQUEST_SPACING,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Observe one source within the audit's limits, or say why it was not contacted."""
    raw_access = register.get("access")
    access: Mapping[str, Any] = raw_access if isinstance(raw_access, dict) else {}
    report: dict[str, Any] = {
        "id": register.get("id"),
        "name": register.get("name"),
        "base_url": register.get("base_url"),
        "search_url_template": register.get("search_url_template"),
        "access": access,
    }
    if access.get("terms") == "forbids":
        report["skipped"] = (
            "the recorded terms forbid automated access; nothing was requested -- "
            "the user tries the link by hand"
        )
        return report

    base = str(register.get("base_url") or "")
    search = _search_url(register, base)
    robots_url = base or search
    robots_observation = robots(robots_url)
    report["robots"] = asdict(robots_observation)

    pages: list[dict[str, Any]] = []
    for index, url in enumerate(dict.fromkeys(u for u in (base, search) if u)):
        if index:
            sleep(spacing)
        observed = observe(url)
        pages.append(asdict(observed))
        if observed.error or observed.status in STOP_STATUSES or observed.markers:
            report["stopped_at"] = (
                f"{url}: {observed.error or observed.markers or observed.status} -- "
                "recorded, not passed"
            )
            break
    report["pages"] = pages
    return report


def audit_pack(  # noqa: PLR0913 - the audit keeps every limit visible in one signature
    pack_id: str,
    *,
    packs_dir: Path = DEFAULT_PACKS_DIR,
    out_dir: Path = DEFAULT_OUT,
    observe: PageObserver = observe_with_playwright,
    robots: RobotsFetcher = fetch_robots,
    spacing: float = REQUEST_SPACING,
    sleep: Callable[[float], None] = time.sleep,
    now: datetime | None = None,
) -> Path:
    """Audit every source of one pack and write the report. Returns the report's path."""
    matches = sorted(packs_dir.glob(f"{pack_id}/pack.yaml"))
    if not matches:
        raise FileNotFoundError(f"no pack at {packs_dir / pack_id / 'pack.yaml'}")
    content = yaml.safe_load(matches[0].read_text(encoding="utf-8"))
    registers = content.get("open_registers") if isinstance(content, dict) else None
    if not isinstance(registers, list):
        registers = []

    sources = [
        audit_source(register, observe=observe, robots=robots, spacing=spacing, sleep=sleep)
        for register in registers
        if isinstance(register, dict)
    ]
    moment = now or datetime.now(UTC)
    report = {
        "pack": pack_id,
        "audited_at": moment.isoformat(),
        "test_name": {"surname": TEST_SURNAME, "given_name": TEST_GIVEN_NAME},
        "note": (
            "Observed facts only. The script does not decide what a site's terms mean and "
            "never edits a pack."
        ),
        "sources": sources,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{pack_id.replace('.', '_')}-{moment.strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Observe a country pack's source links.")
    parser.add_argument("pack_id", help="pack id, for example ar or es")
    parser.add_argument("--packs-dir", type=Path, default=DEFAULT_PACKS_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--spacing", type=float, default=REQUEST_SPACING, help="seconds between page opens"
    )
    args = parser.parse_args(argv)
    try:
        path = audit_pack(
            args.pack_id, packs_dir=args.packs_dir, out_dir=args.out, spacing=args.spacing
        )
    except FileNotFoundError as error:
        print(str(error), file=sys.stderr)
        return 2
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

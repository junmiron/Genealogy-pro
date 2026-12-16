"""What a source's recorded facts permit, derived from its access profile.

The pack holds facts (a link was ok, a captcha appeared, the terms said nothing) and this
module holds the one rule that turns them into a method. First match wins; anything missing,
unknown or unfavourable resolves to ``manual``, because the safe reading of an absent fact is
"nobody has checked".

A content licence (CC BY and the like) covers reuse of what a page shows; it is recorded in
the profile's notes and never counts as permission for automated access here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

ACCESS_METHODS: Final[tuple[str, ...]] = ("api", "http", "browser", "assisted", "manual")

#: A profile older than this is a lead, not a fact: sites change and nobody re-read them.
PROFILE_MAX_AGE_DAYS: Final[int] = 180

#: Barriers that still let a person do the search, with the user solving the puzzle.
CAPTCHA_BARRIERS: Final[frozenset[str]] = frozenset({"image_captcha", "widget_captcha"})

#: Barriers after which even a person's search needs another route.
STOP_BARRIERS: Final[frozenset[str]] = frozenset({"login", "blocked", "unknown"})


@dataclass(frozen=True, slots=True)
class AccessDecision:
    """The derived method, whether it may run with nobody watching, and the reason shown."""

    method: str
    unattended: bool
    reason: str


def _manual(reason: str) -> AccessDecision:
    return AccessDecision(method="manual", unattended=False, reason=reason)


def derive_access(  # noqa: PLR0911, PLR0912 - the ladder is the rule; each early answer is a reason
    profile: Mapping[str, Any] | None, *, today: date
) -> AccessDecision:
    """One method per source, from its profile, with the reason a reader can audit."""
    if not profile:
        return _manual("no access profile: this source has never been audited")

    checked_on = profile.get("checked_on")
    if not isinstance(checked_on, str):
        return _manual("the profile has no check date, so its facts cannot be trusted")
    try:
        checked = date.fromisoformat(checked_on)
    except ValueError:
        return _manual(f"the check date {checked_on!r} is not a date")
    age = (today - checked).days
    if age > PROFILE_MAX_AGE_DAYS:
        return _manual(f"checked {age} days ago ({checked_on}); the source needs a new audit")

    link = str(profile.get("link", "unchecked"))
    if link != "ok":
        return _manual(f"the link is {link}")
    barrier = str(profile.get("barrier", "unknown"))
    if barrier in STOP_BARRIERS:
        return _manual(f"the barrier is {barrier}")
    interface = str(profile.get("interface", "unknown"))
    if interface == "unknown":
        return _manual("the interface is unknown")
    renders = str(profile.get("renders", "unknown"))
    if interface in {"form", "dataset"} and renders == "unknown":
        return _manual(f"a {interface} whose page rendering is unknown")
    terms = str(profile.get("terms", "unread"))
    if terms == "unread":
        return _manual("the terms have not been read")

    permission = bool(profile.get("permission"))
    owner_decision = bool(profile.get("owner_decision"))
    if terms == "forbids" and not permission:
        return _manual("the terms forbid automated access and no written permission is recorded")
    robots = str(profile.get("robots", "unreadable"))
    if robots != "allows" and not permission:
        return _manual(f"robots.txt is {robots} and no written permission is recorded")
    if terms == "silent" and not permission and not owner_decision:
        return _manual(
            "the terms are silent and neither written permission nor an owner decision is recorded"
        )

    if barrier in CAPTCHA_BARRIERS:
        return AccessDecision(
            method="assisted",
            unattended=False,
            reason=f"a captcha ({barrier}) has to be solved by the user",
        )

    if interface == "api":
        method = "api"
    elif interface in {"form", "dataset"} and renders == "server":
        method = "http"
    else:
        method = "browser"

    if terms == "silent" and not permission:
        return AccessDecision(
            method=method,
            unattended=False,
            reason=(
                "the terms are silent; the owner's decision allows one search per explicit "
                "user action, never unattended"
            ),
        )
    return AccessDecision(
        method=method,
        unattended=True,
        reason=(
            f"{interface} interface with {renders} rendering; "
            f"terms {terms}{' with written permission' if permission else ''}"
        ),
    )

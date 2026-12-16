"""The derivation rule: facts in, one method out.

One case per scenario of the `archive-connectors` delta, plus the shapes a pack can actually
hold. `today` is injected so "an old check expires" is a fact of the test, not of the calendar.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from genealogy_pro.providers.access import ACCESS_METHODS, PROFILE_MAX_AGE_DAYS, derive_access

TODAY = date(2026, 12, 14)

BASE = {
    "checked_on": "2026-12-01",
    "link": "ok",
    "barrier": "none",
    "interface": "form",
    "renders": "server",
    "robots": "allows",
    "terms": "allows",
}


def profile(**overrides: object) -> dict[str, object]:
    return {**BASE, **overrides}


def test_the_methods_are_the_declared_vocabulary() -> None:
    assert ACCESS_METHODS == ("api", "http", "browser", "assisted", "manual")


@pytest.mark.parametrize(
    ("facts", "method", "unattended", "reason_has"),
    [
        # A permitted source with an image captcha is assisted.
        (profile(barrier="image_captcha"), "assisted", False, "captcha"),
        # Forbidding terms mean manual even if the page would work in a browser.
        (profile(terms="forbids", interface="api"), "manual", False, "forbid"),
        # A login means manual.
        (profile(barrier="login"), "manual", False, "login"),
        # A user-added source has no profile.
        (None, "manual", False, "never been audited"),
        # Silent terms and no decision.
        (profile(terms="silent"), "manual", False, "silent"),
        # Silent terms with an owner decision: one search per action, never unattended.
        (
            profile(terms="silent", owner_decision={"decided_on": "2026-12-01"}),
            "http",
            False,
            "never unattended",
        ),
        # A decision cannot override a prohibition.
        (
            profile(terms="forbids", owner_decision={"decided_on": "2026-12-01"}),
            "manual",
            False,
            "forbid",
        ),
        # robots disallows without permission.
        (profile(robots="disallows"), "manual", False, "robots"),
        # A written permission clears a robots disallow.
        (
            profile(robots="disallows", permission={"granted_on": "2026-12-01"}),
            "http",
            True,
            "permission",
        ),
        # A documented API is api, and unattended when the terms allow it.
        (profile(interface="api"), "api", True, "api"),
        # A server-rendered form is http.
        (profile(interface="form", renders="server"), "http", True, "form"),
        # A script-rendered form needs a browser.
        (profile(interface="form", renders="script"), "browser", True, "script"),
        # Unread terms are not a permission.
        (profile(terms="unread"), "manual", False, "terms"),
    ],
)
def test_one_case_per_scenario(
    facts: dict[str, object] | None,
    method: str,
    unattended: bool,
    reason_has: str,
) -> None:
    decision = derive_access(facts, today=TODAY)

    assert decision.method == method
    assert decision.unattended is unattended
    assert reason_has in decision.reason


def test_an_old_check_expires() -> None:
    old = date(TODAY.year - 1, TODAY.month, TODAY.day)

    decision = derive_access(profile(checked_on=old.isoformat()), today=TODAY)

    assert decision.method == "manual"
    assert "needs a new audit" in decision.reason
    fresh = derive_access(profile(checked_on=TODAY.isoformat()), today=TODAY)
    assert fresh.method != "manual"


def test_the_expiry_boundary_is_the_declared_number_of_days() -> None:
    edge = TODAY - timedelta(days=PROFILE_MAX_AGE_DAYS)
    assert derive_access(profile(checked_on=edge.isoformat()), today=TODAY).method == "http"
    just_past = TODAY - timedelta(days=PROFILE_MAX_AGE_DAYS + 1)
    assert derive_access(profile(checked_on=just_past.isoformat()), today=TODAY).method == "manual"


def test_a_profile_with_unknown_values_stays_manual() -> None:
    decision = derive_access(
        {
            "checked_on": TODAY.isoformat(),
            "link": "unchecked",
            "barrier": "unknown",
            "interface": "unknown",
            "renders": "unknown",
            "robots": "unreadable",
            "terms": "unread",
        },
        today=TODAY,
    )

    assert decision.method == "manual"

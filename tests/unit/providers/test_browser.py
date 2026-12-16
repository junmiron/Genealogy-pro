"""The browser component is optional: its absence leaves every source manual."""

from __future__ import annotations

from genealogy_pro.providers import browser


def test_the_browser_is_available_when_playwright_resolves(monkeypatch) -> None:
    monkeypatch.setattr(
        browser.importlib.util, "find_spec", lambda name: object() if name == "playwright" else None
    )
    assert browser.browser_available() is True


def test_the_browser_is_absent_without_playwright(monkeypatch) -> None:
    monkeypatch.setattr(browser.importlib.util, "find_spec", lambda _name: None)
    assert browser.browser_available() is False


def test_assisted_search_needs_the_method_and_the_component(monkeypatch) -> None:
    monkeypatch.setattr(browser.importlib.util, "find_spec", lambda _name: object())
    assert browser.assisted_permitted("assisted") is True
    assert browser.assisted_permitted("manual") is False

    monkeypatch.setattr(browser.importlib.util, "find_spec", lambda _name: None)
    assert browser.assisted_permitted("assisted") is False

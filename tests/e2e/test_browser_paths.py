"""The browser path (Task 2.3; SPEC §11 Playwright tier, SPEC §14 acceptance 1).

Capture → review → tree → report, walked in a real Chromium against a real uvicorn over a real
SQLite file. The capture is made through the core rather than the browser on purpose: SPEC §9 says
the UI may mutate only a review decision or a filed disagreement, so a test that typed a fact into a
form would be exercising a door the specification does not allow.

No model runs. The queued suggestion comes from `review.intake` with a canned extraction — the same
corridor a real transcription feeds — so the queue holds a row with a provenance trail instead of a
stub.
"""

from __future__ import annotations

import socket
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI
from playwright.sync_api import Browser, Page, sync_playwright

from genealogy_pro.ai.extraction import ExtractedDate, ExtractedRecord
from genealogy_pro.app.main import create_app
from genealogy_pro.app.routes.setup import build_setup_router
from genealogy_pro.app.settings import SettingsStore
from genealogy_pro.capture.evidence import EvidenceOptions, add_evidence
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ClaimType, SourceTier, TriState
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.review.intake import IntakeContext, proposals_from_extraction
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository, ProposalRepository

ROOT: Path = Path(__file__).resolve().parents[2]
DIST: Path = ROOT / "web" / "dist"
QUOTATION: str = "Aurora, fillo de Jacinto Outeiro, nacida el 3 de enero de 1884"
CITATION: str = "Parish register of Santiago, folio 12, entry 84"
REASON: str = "read the page against the civil index; the register's own date matches"


def _open(page: Page, base: str, route: str) -> None:
    """Open one route. The shell mounts one destination at a time, so every test starts here."""
    page.goto(f"{base}/{route}", wait_until="networkidle")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def dist() -> Path:
    """The built SPA.

    Missing means built here, never skipped: a UI gate that skips the UI proves nothing.
    """
    if not (DIST / "index.html").exists():
        subprocess.run(["npm", "run", "build"], cwd=ROOT / "web", check=True)
    return DIST


@pytest.fixture
def world(tmp_path: Path) -> Iterator[tuple[Path, str, str]]:
    """One person, one captured conclusion, one machine suggestion waiting for a human."""
    db = tmp_path / "browser.db"
    init_database(db)
    conn = connect(db)
    person_id = (
        PersonRepository(conn)
        .create(
            Person(
                id=new_id(IdPrefix.PERSON),
                normalized_name="outeiro, aurora",
                given_name="Aurora",
                surname="Outeiro",
                living=TriState.NO,
                death_year=1940,
            ),
            reason="fixture",
        )
        .entity_id
    )
    captured = add_evidence(
        conn,
        EvidenceOptions(
            person_id=person_id,
            claim_type=ClaimType.BIRTH,
            extracted_text=QUOTATION,
            citation=CITATION,
            title="Parish register of Santiago",
            value="1884-01-03",
            date="1884-01-03",
            tier=SourceTier.PRIMARY,
        ),
    )
    report = proposals_from_extraction(
        ExtractedRecord(
            dates=(ExtractedDate(value="1884-01-03", quote="nacida el 3 de enero de 1884"),),
            persons=(),
            places=(),
            relationships=(),
            witnesses=(),
            occupations=(),
        ),
        IntakeContext(
            source_id=captured.source_id,
            subject_person_id=person_id,
            record_type="parish_baptism",
            model_id="stub-vision-1",
            prompt_hash="0" * 64,
            confidence=88,
        ),
    )
    for proposal in report.proposals:
        ProposalRepository(conn).record(proposal)
    conn.commit()
    conn.close()
    yield db, person_id, captured.claim_id


@pytest.fixture
def browser(world: tuple[Path, str, str]) -> Iterator[tuple[Page, str, str, str]]:
    """A running server, and a page already open on the dashboard."""
    db, person_id, claim_id = world
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    # Isolated per-user settings: the browser path tests exercise the workspace, so the first-run
    # wizard is answered once in a temp home instead of touching the developer's settings.
    store = SettingsStore(home=db.parent / "app-home")
    store.set_setup_choice("skip")
    app: FastAPI = create_app(
        db,
        web_dir=DIST,
        setup_router=build_setup_router(store=store, use_global_supervisor=False),
    )
    runner = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=runner.run, daemon=True)
    thread.start()
    while not runner.started:
        threading.Event().wait(0.05)

    with sync_playwright() as playwright:
        driven: Browser = playwright.chromium.launch()
        page = driven.new_page()
        page.goto(base, wait_until="networkidle")
        try:
            yield page, base, person_id, claim_id
        finally:
            driven.close()
            runner.should_exit = True
            thread.join(timeout=5)


def test_the_dashboard_reports_coverage_in_counts(browser: tuple[Page, str, str, str]) -> None:
    """SPEC §14 acceptance 1a: coverage is a count, never a percentage."""
    page, base, _, _ = browser
    _open(page, base, "#/estado/dashboard")
    coverage = page.get_by_role("region", name="Source coverage")
    coverage.wait_for(timeout=8000)
    text = coverage.inner_text()
    assert "%" not in text
    assert "people" in text.lower()


def test_a_review_decision_in_the_browser_is_the_server_s_decision(
    browser: tuple[Page, str, str, str],
) -> None:
    """The card refuses a reasonless click; the server is what records the choice (SPEC §4)."""
    page, base, person_id, _ = browser
    _open(page, base, "#/decisiones/review")
    accept = page.get_by_role("button", name="Accept as evidence")
    accept.wait_for(timeout=8000)
    assert accept.is_disabled(), "no reason typed, no decision"
    page.get_by_label("Why").fill(REASON)
    accept.click()
    decided = page.locator(".decided")
    decided.wait_for(timeout=8000)
    echo = decided.inner_text()
    assert "accepted" in echo.lower()
    assert REASON in echo

    # A decision is database state, not page state: reading the queue again finds it empty.
    again = page.request.get(f"{base}/api/review/queue?person={person_id}")
    assert again.json() == [], (
        "the accepted proposal left the queue in the database, not just the DOM"
    )


def test_the_research_surface_says_what_it_will_not_answer(
    browser: tuple[Page, str, str, str],
) -> None:
    """ADR-034 acceptance 2, on the surface a researcher actually uses.

    The corpus behind this page holds one source and one extract, which is below the number of
    supporting items this system will answer on. The honest result is a refusal, and the page has
    to say so in words — with the omissions counted beside it — rather than leaving the researcher
    to read an empty screen as "there is nothing about her in the archive".

    The page asks for embeddings, and the engine declines to load the model because the corpus has
    no vectors to compare against: an answer that costs 400 MB of download to say "no" is not an
    honest answer.
    """
    page, base, _, _ = browser
    _open(page, base, "#/investigacion/research")
    page.get_by_role("textbox", name="Question").fill("aurora outeiro baptism")
    page.get_by_role("button", name="Search the archive").click()
    page.locator(".research-refusal").wait_for(timeout=20000)

    answer = page.locator(".research-package").inner_text()
    assert "It will not answer" in answer, (
        "the refusal must read as a refusal, not as an empty list"
    )
    assert "Left out by the budget" in answer, "what was not shown is stated even when it is zero"
    assert "%" not in answer, "the no-percentage rule of SPEC §14 still holds on this surface"

    # The same page turns the question into a plan, and the plan names what it still owes.
    page.get_by_role("button", name="Plan this question").click()
    page.locator(".research-plan").wait_for(timeout=20000)
    plan_text = page.locator(".research-plan").inner_text()
    assert "Retrieve sources" in plan_text, "the rules put the document hunt first"
    assert "Assemble a proof argument" in plan_text, "and the conclusion last"
    assert "Still missing" in plan_text
    assert "proof argument" in plan_text, "a conclusion nobody wrote down is a gap, not a score"


def test_every_multi_button_form_produces_a_different_result_per_button(
    browser: tuple[Page, str, str, str],
) -> None:
    """Phase 3: a button that does nothing is caught in Chromium, not after close.

    Discovers forms with more than one submit button on the research surface and
    clicks each, asserting the rendered result differs per button. A form whose
    buttons all run the first branch (the `new FormData` bug) fails here.
    """
    page, base, _, _ = browser
    _open(page, base, "#/investigacion/research")
    # The research surface is the only view with a multi-button form today; the
    # form is discovered rather than named, so a second multi-button form
    # added later is covered without editing this test.
    surface = page.get_by_role("region", name="Research question")
    forms = surface.locator("form")
    assert forms.count() >= 1, "expected at least one form on the research surface"

    for i in range(forms.count()):
        form = forms.nth(i)
        buttons = form.locator('button[type="submit"]')
        n = buttons.count()
        if n < 2:
            continue
        results: list[str] = []
        for j in range(n):
            # Reset to a known question each iteration.
            page.get_by_role("textbox", name="Question").fill("aurora outeiro baptism")
            btn = buttons.nth(j)
            btn.click()
            # Wait for the surface to settle: each button drives a different outcome.
            if j == 0:
                page.locator(".research-refusal").wait_for(timeout=20000)
                results.append(page.locator(".research-refusal").inner_text())
            else:
                page.locator(".research-plan").wait_for(timeout=20000)
                results.append(page.locator(".research-plan").inner_text())
        # Adjacent clicks must not produce identical output (the "first branch always runs" bug).
        for a in range(len(results)):
            for b in range(a + 1, len(results)):
                assert results[a] != results[b], (
                    f"submit button {a} and {b} produced identical output — "
                    "the pressed button is being ignored"
                )


def test_the_tree_and_the_printed_report_agree(browser: tuple[Page, str, str, str]) -> None:
    """One computation, two renderings: the screen and the printed page say the same thing."""
    page, base, person_id, claim_id = browser
    _open(page, base, f"#/person/{person_id}")
    page.get_by_role("region", name="Person page").wait_for(timeout=8000)
    page.locator(".timeline").wait_for(timeout=8000)
    assert "1884" in page.locator(".timeline").inner_text(), (
        "the captured date is on the chronology"
    )
    assert "%" not in page.get_by_role("region", name="Person page").inner_text()

    # SPEC 4: the screen states the living verdict and who made it, in words, not a boolean.
    verdict = page.inner_text(".living-status")
    assert "Not living" in verdict
    assert "a person decided" in verdict, "the page says who made the call, not just what it says"

    html = page.request.get(f"{base}/api/persons/{person_id}/report").text()
    assert "@media print" in html, "SPEC §14 acceptance 1: the report is printable"
    assert person_id in html
    body = html.split("</style>", 1)[1]
    assert "%" not in body
    assert "never a percentage" in body

    argument_html = page.request.get(f"{base}/api/claims/{claim_id}/argument").text()
    assert "How the score was built" in argument_html
    assert "What is missing" in argument_html, "a gap is named, never scored away"


def test_the_browser_download_is_the_redacted_export(browser: tuple[Page, str, str, str]) -> None:
    """SPEC §14 acceptance 3: the export surface the browser reaches obeys AD-13 as well."""
    page, base, person_id, _ = browser
    download = page.request.get(f"{base}/api/export/gedcom")
    assert "content-disposition" in download.headers
    head = download.text().split("\n", 12)[0:12]
    assert "AD-13" in "\n".join(head), "SPEC 12: the file states the rule applied to it"

    payload = page.request.get(f"{base}/api/persons/{person_id}/dossier?fmt=json").json()
    assert "Art. 15" in payload["request"], "GDPR Art. 15: the answer names the right it serves"
    assert {"person", "claims", "provenance"} <= set(payload["sections"]), (
        "the export names every table holding data about the subject, not just the person row"
    )


def test_every_destination_restores_from_its_deep_link(
    browser: tuple[Page, str, str, str],
) -> None:
    """A reload of any section URL mounts that section, and marks it as the current one."""
    page, base, _, _ = browser
    routes = [
        "#/arbol/tree",
        "#/arbol/timeline",
        "#/arbol/world-map",
        "#/investigacion/deep-research",
        "#/investigacion/research",
        "#/investigacion/sources",
        "#/investigacion/discovery",
        "#/documentos/ingest",
        "#/decisiones/review",
        "#/decisiones/coherence",
        "#/estado/ai-status",
        "#/estado/dashboard",
    ]
    for route in routes:
        _open(page, base, route)
        current = page.locator('.workspace-section-tabs button[aria-current="page"]')
        current.wait_for(timeout=8000)
        assert current.count() == 1, f"{route} must show exactly one active section tab"
        assert page.evaluate("location.hash") == route

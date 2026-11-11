"""The printable report routes (Task 2.2, SPEC §9, SPEC §14 acceptance 1).

Two GET routes that return a page rather than a JSON payload: a browser opening
`/api/persons/<id>/report` gets the same document `gpro report person` writes to disk. One renderer,
two doors — the CLI and the API both call `app.report_view`, so a printed page and a terminal report
cannot disagree about the same person (ADR-019).

The response is HTML on purpose. A report is a document with print CSS; a front end that rebuilt it
from JSON would be a second renderer with its own idea of what "proven" looks like, which is the
second opinion ADR-019 exists to prevent.

Nothing here reads a clock. The living verdict a report prints is the one the database stores; the
year the rule measured against is a query parameter, absent by default, so the same database answers
the same URL with the same bytes forever (SPEC §12).
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse

from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.report_view import build_person_report, build_proof_report

Database = Annotated[sqlite3.Connection, Depends(get_connection)]

#: `year` is a query parameter rather than a default because a report stamped with today's date is
#: not reproducible: SPEC §12's deterministic export and SPEC §14's acceptance run must be able to
#: ask the same question twice and get the same page.
REFERENCE_YEAR_DESCRIPTION: str = (
    "the year the living rule measures against; omit it to report only what the record stores"
)


def build_report_router() -> APIRouter:
    """The read-only report router: a printable page for a person, and one for a conclusion."""
    router = APIRouter(prefix="/api", tags=["reports"])

    @router.get("/persons/{person_id}/report", response_class=HTMLResponse)
    def person_report(
        person_id: str,
        conn: Database,
        year: Annotated[int | None, Query(description=REFERENCE_YEAR_DESCRIPTION)] = None,
    ) -> HTMLResponse:
        """One person's research report: chronology, verdicts, disagreements, next steps."""
        document = build_person_report(conn, person_id, reference_year=year)
        return HTMLResponse(content=document.to_html())

    @router.get("/claims/{claim_id}/argument", response_class=HTMLResponse)
    def proof_argument(claim_id: str, conn: Database) -> HTMLResponse:
        """One conclusion's proof argument: every leg the chain has, and every leg it lacks."""
        document = build_proof_report(conn, claim_id)
        return HTMLResponse(content=document.to_html())

    return router

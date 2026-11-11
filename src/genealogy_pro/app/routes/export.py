"""The export routes (Task 2.1, SPEC §9, AD-13).

Two doors, both read-only in the sense that matters: neither writes a conclusion.

`GET /api/export/gedcom` returns the same bytes `gpro gedcom export` writes, with living people
redacted by default. The browser gets a download because a researcher who has verified a tree in
the app should be able to hand it to another tool without opening a terminal — and the file that
leaves the machine is the file the redaction rules were applied to, not a second rendering with
its own idea of what may be shared (ADR-019: one renderer, one set of rules).

`GET /api/persons/{id}/dossier` is the GDPR data export: every row the database holds about one
person, retired rows included, because Article 15 is about what the controller *holds*, not about
what the research currently believes.

One deliberate difference from the CLI: the browser download does **not** register the `_UID`
identity anchors. Registering them is a write, and SPEC §9 says the browser's only writes are a
review decision or a filed disagreement. A downloaded file can therefore be read by another tool,
but re-importing it into this database would mint new people; `gpro gedcom export` is the door that
guarantees the round trip.
"""

from __future__ import annotations

import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from genealogy_pro.app.data_export import build_dossier, dossier_csv, dossier_json
from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.export_view import build_export
from genealogy_pro.gedcom.serialize.writer import PRODUCER

Database = Annotated[sqlite3.Connection, Depends(get_connection)]

#: The download is named after what it contains, so a saved file is self-describing: a file called
#: `genealogy.ged` does not say whether the living people inside it were stripped.
SAFE_FILENAME: str = "genealogy-redacted.ged"
FULL_FILENAME: str = "genealogy-unredacted.ged"


def build_export_router() -> APIRouter:
    """The read-only export router: a GEDCOM file and one person's dossier."""
    router = APIRouter(prefix="/api", tags=["export"])

    @router.get("/export/gedcom")
    def gedcom(
        conn: Database,
        include_living: Annotated[
            bool,
            Query(description="write living people in full; off by default (AD-13)"),
        ] = False,
    ) -> Response:
        """The tree as GEDCOM, living detail withheld unless the caller asks for it."""
        result = build_export(conn, producer=PRODUCER, redact_living=not include_living)
        return Response(
            content=result.data,
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{FULL_FILENAME if include_living else SAFE_FILENAME}"'
                ),
                "X-Redacted-Persons": str(len(result.redactions)),
            },
        )

    @router.get("/persons/{person_id}/dossier")
    def dossier(
        person_id: str,
        conn: Database,
        fmt: Annotated[
            Literal["json", "csv"],
            Query(
                description="the shape the data subject asked for (GDPR Art. 20: machine-readable)"
            ),
        ] = "json",
    ) -> Response:
        """Every row the database holds about one person, retired rows included (GDPR Art. 15)."""
        document = build_dossier(conn, person_id)
        body = dossier_json(document) if fmt == "json" else dossier_csv(document)
        return Response(
            content=body,
            media_type="application/json" if fmt == "json" else "text/csv",
            headers={"Content-Disposition": f'attachment; filename="{person_id}-dossier.{fmt}"'},
        )

    return router

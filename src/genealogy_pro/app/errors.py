"""One error shape for the whole API (Task 1.12).

The HTTP status carries the category, the body carries the sentence. Every handler here maps an
exception the repositories and the review queue already raise onto a status code — nothing invents a
new failure mode, which is the point: if the API had its own error vocabulary, a decision refused at
the repository layer could arrive at the browser as a different refusal than the CLI reports.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from genealogy_pro.app.assisted import (
    AssistedSearchError,
    SessionNotFound,
    SourceNotPermitted,
)
from genealogy_pro.review.queue import (
    AlreadyDecidedError,
    MissingReasonError,
    NotAcceptableError,
    ProposalNotFoundError,
    ReviewError,
)
from genealogy_pro.storage.engine import EngineError
from genealogy_pro.storage.repositories import RecordNotFoundError, RepositoryError
from genealogy_pro.storage.research_runs import (
    ResearchItemNotFoundError,
    ResearchRunError,
    ResearchRunNotFoundError,
)

#: Exception -> status. The specific review errors precede `ReviewError`, their base: a refusal
#: the queue names precisely deserves its own status, and the base is only the fallback.
STATUS_BY_ERROR: tuple[tuple[type[Exception], int], ...] = (
    (SourceNotPermitted, 403),
    (SessionNotFound, 404),
    (AssistedSearchError, 400),
    (ProposalNotFoundError, 404),
    (AlreadyDecidedError, 409),
    (MissingReasonError, 422),
    (NotAcceptableError, 422),
    (ResearchItemNotFoundError, 404),
    (ResearchRunNotFoundError, 404),
    (ResearchRunError, 400),
    (RecordNotFoundError, 404),
    (RepositoryError, 409),
    (ReviewError, 400),
    (EngineError, 503),
    (sqlite3.Error, 500),
)


def _error_response(exc: Exception, status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": type(exc).__name__, "message": str(exc)},
    )


def register_error_handlers(app: FastAPI) -> None:
    """Attach the mapping above to the app."""

    def handler_for(status: int) -> Callable[..., JSONResponse]:
        def handler(_request: Request, exc: Exception) -> JSONResponse:
            return _error_response(exc, status)

        return handler

    for error, status in STATUS_BY_ERROR:
        app.exception_handler(error)(handler_for(status))

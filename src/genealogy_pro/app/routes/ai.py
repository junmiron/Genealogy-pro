"""The AI status route (Task 1.22; SPEC §6 "surfaced in Settings", §14 acceptance 7).

SPEC §14 acceptance 7 says that when the model server is off, the AI affordances must be
*visibly disabled*, not error. A browser cannot show that from a CLI exit code, so the server
answers the question the screen needs: which backend was asked, what it demonstrated, and what
is therefore off. The route adds no judgement of its own — it returns the same `Preflight` the
CLI prints, in the same words, so a panel and a terminal cannot disagree about whether the model
is there (ADR-019).

It never raises. :func:`genealogy_pro.ai.backends.preflight_for` already turns an unreachable
server into a report with a reason, and a status endpoint that 500s when the model is off would
be the exact failure SPEC §14 is testing for.

SPEC §6 §1 also says the preflight is "cached". Probing a Strata gateway means a round trip to
`/v1/models`, another to `/api/engine` and a vision probe per loaded model — seconds. A dashboard
that re-probed on every paint would make a read-only screen slower than the model it is reporting
on, so one probe is reused, and `?refresh=true` is the escape hatch a researcher can name after
starting the server.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from genealogy_pro.ai.backends import BACKENDS, DEFAULT_BACKEND, preflight_for
from genealogy_pro.ai.lmstudio import ModelCapabilities, Preflight
from genealogy_pro.app.schemas import AiModelModel, AiStatusModel

#: Long enough that a dashboard refresh does not re-probe, short enough that starting the server
#: becomes visible within a minute without asking the endpoint to try again.
DEFAULT_CACHE_SECONDS = 60.0

#: The affordances SPEC §6 lists, in the order a researcher meets them, each paired with the
#: capability the probe has to demonstrate for it to be on.
_AFFORDANCES: tuple[tuple[str, str], ...] = (
    ("page transcription", "vision"),
    ("field extraction", "chat"),
    ("place resolution", "chat"),
    ("proof argument drafting", "chat"),
    ("embedding search", "embeddings"),
)


def _model(model: ModelCapabilities) -> AiModelModel:
    return AiModelModel(
        model_id=model.model_id,
        loaded=model.loaded,
        context_length=model.context_length,
        vision=model.vision,
        embeddings=model.embeddings,
    )


def to_status(backend_name: str, report: Preflight) -> AiStatusModel:
    """The one place a preflight becomes JSON, so the API and the CLI cannot word it apart.

    A capability is on only when the probe demonstrated it. SPEC §6 §1 forbids claiming what the
    server never reported, so nothing here is inferred from a model name or a vendor field.
    """
    demonstrated = {
        "vision": report.vision_model is not None,
        "chat": report.chat_model is not None,
        "embeddings": report.embeddings_model is not None,
    }
    return AiStatusModel(
        backend=backend_name,
        base_url=report.base_url,
        available=report.available,
        reason=report.reason,
        guidance=report.guidance,
        note=report.note,
        models=[_model(model) for model in report.selected_models()],
        off=[label for label, kind in _AFFORDANCES if not demonstrated[kind]],
        cached=False,
    )


def build_ai_router(
    *,
    cache_seconds: float = DEFAULT_CACHE_SECONDS,
    default_backend: str | Callable[[], str] = DEFAULT_BACKEND,
) -> APIRouter:
    """Build the AI status router: one read, no decision, no write.

    The cache lives in the closure, not in a module global, so an app built against a stub server
    in a test cannot hand its probe to an app built against the real one.
    """
    router = APIRouter(prefix="/api", tags=["ai"])
    cache: dict[tuple[str, str | None], tuple[float, AiStatusModel]] = {}

    def _default_name() -> str:
        value = default_backend() if callable(default_backend) else default_backend
        return (value or DEFAULT_BACKEND).strip().lower()

    @router.get("/ai/status", response_model=AiStatusModel)
    def ai_status(
        backend: Annotated[
            str | None, Query(description="lmstudio, strata, cloud or local")
        ] = None,
        base_url: str | None = None,
        refresh: bool = False,
    ) -> AiStatusModel:
        name = (backend if backend is not None else _default_name()).strip().lower()
        if name not in BACKENDS:
            known = ", ".join(sorted(BACKENDS))
            raise HTTPException(
                status_code=422, detail=f"unknown AI backend {backend!r}; choose one of: {known}"
            )
        key = (name, base_url)
        now = time.monotonic()
        hit = cache.get(key)
        if hit is not None and not refresh and now - hit[0] < cache_seconds:
            return hit[1].model_copy(update={"cached": True})
        status = to_status(name, preflight_for(name, base_url))
        cache[key] = (now, status)
        return status

    return router

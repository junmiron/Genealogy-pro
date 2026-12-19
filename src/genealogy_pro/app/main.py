"""`gpro serve`: the FastAPI app shell (Task 1.12; SPEC §9 `app-shell-ui`).

The app is built from a database path rather than a global: a test that wants a throwaway
database calls :func:`create_app` with a tmp path, and nothing here reaches for
`data/genealogy.db` behind the caller's back. Database access lives in `deps`, error shapes in
`errors`, and the decision logic stays in `review.queue` — this module only assembles them.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.staticfiles import StaticFiles

from genealogy_pro import __version__
from genealogy_pro.ai.local_runtime.supervisor import active_supervisor
from genealogy_pro.app.assisted import AssistedSearchManager
from genealogy_pro.app.errors import register_error_handlers
from genealogy_pro.app.routes.ai import build_ai_router
from genealogy_pro.app.routes.chain import build_chain_router
from genealogy_pro.app.routes.conflicts import build_conflict_router
from genealogy_pro.app.routes.coverage import build_coverage_router
from genealogy_pro.app.routes.custom_sources import build_custom_sources_router
from genealogy_pro.app.routes.discovery import build_discovery_router
from genealogy_pro.app.routes.document_intake import build_document_intake_router
from genealogy_pro.app.routes.export import build_export_router
from genealogy_pro.app.routes.gedcom_ops import build_gedcom_ops_router
from genealogy_pro.app.routes.graphrag import build_graphrag_router
from genealogy_pro.app.routes.identity import build_identity_router
from genealogy_pro.app.routes.map_view import build_map_router
from genealogy_pro.app.routes.report import build_report_router
from genealogy_pro.app.routes.research_agent import build_research_agent_router
from genealogy_pro.app.routes.research_plan import build_research_plan_router
from genealogy_pro.app.routes.research_runs import build_research_runs_router
from genealogy_pro.app.routes.review import build_review_router
from genealogy_pro.app.routes.setup import build_setup_router
from genealogy_pro.app.routes.tree import build_tree_router
from genealogy_pro.app.routes.tree_mutations import build_tree_mutations_router
from genealogy_pro.app.routes.workspace import build_workspace_router
from genealogy_pro.storage.migrator import init_database


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Close an open assisted search when the server stops; nothing else outlives the app."""
    yield
    app.state.assisted_sessions.shutdown()
    supervisor = active_supervisor()
    closer = getattr(supervisor, "close", None)
    if callable(closer):
        closer()


def create_app(
    db_path: Path,
    *,
    web_dir: Path | None = None,
    setup_router: APIRouter | None = None,
    default_backend_resolver: Callable[[], str] | None = None,
) -> FastAPI:
    """Build the API over one database file.

    Migrating inside the factory is deliberate: `gpro serve` on a fresh clone must not answer from
    a schema that predates the review queue. It is the same idempotent path `gpro db init` takes.

    `web_dir` mounts the built SPA last, so `/api/...` matches before the catch-all static route.
    When it is absent the API answers alone — SPEC §1 requires the tool to be usable without the
    browser layer, and a researcher with `curl` is not a reason to fail to start.
    """
    path = Path(db_path)
    init_database(path)

    app = FastAPI(
        title="Genealogy Pro",
        version=__version__,
        description="Local-first genealogy research; every conclusion cites its source (SPEC §4).",
        lifespan=_lifespan,
    )
    register_error_handlers(app)
    app.state.db_path = path
    # One manager per app: at most one assisted search is open, and its browser is closed on stop.
    app.state.assisted_sessions = AssistedSearchManager()

    @app.get("/api/health", summary="Is the server up and the database readable?")
    def health() -> dict[str, object]:
        return {"status": "ok", "version": __version__, "database": str(path)}

    app.include_router(build_review_router())
    app.include_router(build_identity_router())
    app.include_router(build_discovery_router())
    if default_backend_resolver is not None:
        app.include_router(build_ai_router(default_backend=default_backend_resolver))
    else:
        app.include_router(build_ai_router())
    app.include_router(setup_router if setup_router is not None else build_setup_router())
    app.include_router(build_chain_router())
    app.include_router(build_tree_router())
    app.include_router(build_conflict_router())
    app.include_router(build_coverage_router())
    app.include_router(build_report_router())
    app.include_router(build_export_router())
    app.include_router(build_gedcom_ops_router())
    app.include_router(build_graphrag_router())
    app.include_router(build_research_plan_router())
    app.include_router(build_workspace_router())
    app.include_router(build_custom_sources_router())
    app.include_router(build_tree_mutations_router())
    app.include_router(build_research_agent_router())
    app.include_router(build_research_runs_router())
    app.include_router(build_document_intake_router())
    app.include_router(build_map_router())

    if web_dir is not None:
        static = Path(web_dir)
        if static.is_dir():
            app.mount("/", StaticFiles(directory=static, html=True), name="workspace")

    return app

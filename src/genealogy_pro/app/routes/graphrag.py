"""The GraphRAG query endpoint (M4; ADR-034).

One line of substance: run the retrieval engine and send its package out. The shape of that
package is owned by :func:`genealogy_pro.app.retrieval_commands.as_document`, shared with `gpro
retrieval query`, so the browser and the command line cannot drift into two different answers for
one question.

The route is synchronous on purpose: the search is a SQLite read, and FastAPI runs sync routes on
its thread pool instead of blocking the event loop with it.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from genealogy_pro.app.retrieval_commands import as_document
from genealogy_pro.app.schemas import GraphragQuery, GraphragQueryResponse
from genealogy_pro.retrieval.engine import hybrid_search


def build_graphrag_router() -> APIRouter:
    """The single retrieval endpoint: ask a question, get the evidence package."""
    router = APIRouter(prefix="/api", tags=["graphrag"])

    @router.post("/graphrag/query", response_model=GraphragQueryResponse)
    def graphrag_query(payload: GraphragQuery, request: Request) -> GraphragQueryResponse:
        result = hybrid_search(
            request.app.state.db_path,
            payload.question,
            max_results=payload.max_results,
            token_budget=payload.token_budget,
            use_embeddings=payload.use_embeddings,
        )
        return GraphragQueryResponse(**as_document(payload.question, result))

    return router

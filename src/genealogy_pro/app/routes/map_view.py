"""FastAPI route for the interactive World Migration Map (Phase 2+)."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from genealogy_pro.app.deps import get_connection
from genealogy_pro.migration.map_service import load_world_map_data


def build_map_router() -> APIRouter:
    router = APIRouter(prefix="/api/map", tags=["world_map"])

    @router.get(
        "/world-data",
        summary="Retrieve geocoded places, lineages, and migration corridors",
    )
    def get_world_map(
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
        person_id: str | None = Query(
            default=None, description="Filter for a specific ancestor's trajectory"
        ),
        min_year: int | None = Query(default=None, description="Earliest year filter"),
        max_year: int | None = Query(default=None, description="Latest year filter"),
    ) -> dict[str, Any]:
        data = load_world_map_data(
            conn,
            person_id=person_id,
            min_year=min_year,
            max_year=max_year,
        )
        return data.to_dict()

    return router

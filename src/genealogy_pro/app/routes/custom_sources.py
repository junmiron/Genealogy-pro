"""API routes for user-defined web research sources."""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from genealogy_pro.app.deps import get_connection
from genealogy_pro.providers.custom import CustomSourceStore, CustomWebSource


class CreateCustomSourceRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    base_url: str = Field(..., min_length=1, max_length=1000)
    search_url_template: str | None = Field(default=None, max_length=1000)
    country: str | None = Field(default=None, max_length=10)
    record_types: list[str] = Field(default_factory=list)
    tier: int = Field(default=1, ge=1, le=4)
    description: str = Field(default="", max_length=1000)
    notes: str = Field(default="", max_length=2000)


class CustomSourceResponse(BaseModel):
    id: str
    name: str
    base_url: str
    search_url_template: str | None
    country: str | None
    record_types: list[str]
    tier: int
    description: str
    notes: str
    created_at: str


class FormatSearchUrlRequest(BaseModel):
    given_name: str = ""
    surname: str = ""
    year: str = ""
    place: str = ""


def _source_response(source: CustomWebSource) -> CustomSourceResponse:
    """Project a stored source into the wire model field by field, so types are checked."""
    return CustomSourceResponse(
        id=source.id,
        name=source.name,
        base_url=source.base_url,
        search_url_template=source.search_url_template,
        country=source.country,
        record_types=list(source.record_types),
        tier=source.tier,
        description=source.description,
        notes=source.notes,
        created_at=source.created_at,
    )


def build_custom_sources_router() -> APIRouter:
    router = APIRouter(prefix="/api/sources/custom", tags=["custom_sources"])

    @router.get(
        "",
        response_model=list[CustomSourceResponse],
        summary="List all user-defined web research sources",
    )
    def list_sources(
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> list[CustomSourceResponse]:
        store = CustomSourceStore(conn)
        return [_source_response(s) for s in store.list_sources()]

    @router.post(
        "",
        response_model=CustomSourceResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Add custom research source",
    )
    def add_source(
        req: CreateCustomSourceRequest,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> CustomSourceResponse:
        store = CustomSourceStore(conn)
        try:
            source = store.add_source(
                name=req.name,
                base_url=req.base_url,
                search_url_template=req.search_url_template,
                country=req.country,
                record_types=tuple(req.record_types),
                tier=req.tier,
                description=req.description,
                notes=req.notes,
            )
            return _source_response(source)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @router.post("/{source_id}/format-url", summary="Format deep search URL for a person")
    def format_search_url(
        source_id: str,
        query: FormatSearchUrlRequest,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> dict[str, str | None]:
        store = CustomSourceStore(conn)
        for s in store.list_sources():
            if s.id == source_id:
                url = s.format_search_url(
                    given_name=query.given_name,
                    surname=query.surname,
                    year=query.year,
                    place=query.place,
                )
                return {"search_url": url}
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Source '{source_id}' not found.",
        )

    @router.delete("/{source_id}", summary="Delete custom research source")
    def delete_source(
        source_id: str,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> dict[str, object]:
        store = CustomSourceStore(conn)
        if not store.delete_source(source_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Source '{source_id}' not found.",
            )
        return {"status": "ok", "deleted_source_id": source_id}

    return router

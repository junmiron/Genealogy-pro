"""API routes for multi-tree workspace management."""

from __future__ import annotations

import re
import unicodedata
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from genealogy_pro.storage.workspace import (
    DEFAULT_WORKSPACE_DIR,
    TreeMetadata,
    WorkspaceCatalog,
    WorkspaceError,
)


def _auto_tree_id(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name).encode("ASCII", "ignore").decode("utf-8")
    clean = re.sub(r"[^a-z0-9]+", "-", normalized.strip().lower()).strip("-")[:32]
    if not clean:
        clean = "tree"
    suffix = uuid.uuid4().hex[:6]
    return f"{clean}-{suffix}"


def get_catalog(request: Request) -> WorkspaceCatalog:
    ws_dir = getattr(request.app.state, "workspace_dir", DEFAULT_WORKSPACE_DIR)
    return WorkspaceCatalog(ws_dir)


class CreateTreeRequest(BaseModel):
    id: str | None = Field(
        default=None,
        max_length=64,
        description="Optional slug for the tree, auto-generated if omitted",
    )
    name: str = Field(..., min_length=1, max_length=255, description="Display name for the tree")
    description: str = Field(default="", max_length=1000)
    active_pack: str | None = Field(default=None, description="Optional region pack ID")


class TreeResponse(BaseModel):
    id: str
    name: str
    description: str
    db_path: str
    media_dir: str
    created_at: str
    updated_at: str
    active_pack: str | None
    person_count: int
    source_count: int
    is_active: bool


def _tree_response(tree: TreeMetadata) -> TreeResponse:
    """Project stored metadata into the wire model field by field, so types are checked."""
    return TreeResponse(
        id=tree.id,
        name=tree.name,
        description=tree.description,
        db_path=tree.db_path,
        media_dir=tree.media_dir,
        created_at=tree.created_at,
        updated_at=tree.updated_at,
        active_pack=tree.active_pack,
        person_count=tree.person_count,
        source_count=tree.source_count,
        is_active=tree.is_active,
    )


def build_workspace_router() -> APIRouter:
    router = APIRouter(prefix="/api/workspace", tags=["workspace"])

    @router.get(
        "/trees",
        response_model=list[TreeResponse],
        summary="List all trees in workspace",
    )
    def list_trees(
        catalog: Annotated[WorkspaceCatalog, Depends(get_catalog)],
    ) -> list[TreeResponse]:
        trees = catalog.list_trees()
        return [_tree_response(t) for t in trees]

    @router.get("/trees/active", response_model=TreeResponse, summary="Get currently active tree")
    def get_active_tree(
        catalog: Annotated[WorkspaceCatalog, Depends(get_catalog)],
    ) -> TreeResponse:
        active = catalog.get_active_tree()
        return _tree_response(active)

    @router.post(
        "/trees",
        response_model=TreeResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Create a new tree",
    )
    def create_tree(
        req: CreateTreeRequest,
        catalog: Annotated[WorkspaceCatalog, Depends(get_catalog)],
    ) -> TreeResponse:
        try:
            tree_id = (
                req.id.strip().lower() if req.id and req.id.strip() else _auto_tree_id(req.name)
            )
            tree = catalog.create_tree(
                tree_id=tree_id,
                name=req.name,
                description=req.description,
                active_pack=req.active_pack,
            )
            return _tree_response(tree)
        except WorkspaceError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @router.post(
        "/trees/{tree_id}/activate",
        response_model=TreeResponse,
        summary="Switch active tree",
    )
    def activate_tree(
        tree_id: str,
        request: Request,
        catalog: Annotated[WorkspaceCatalog, Depends(get_catalog)],
    ) -> TreeResponse:
        try:
            tree = catalog.set_active_tree(tree_id)
            request.app.state.db_path = Path(tree.db_path)
            return _tree_response(tree)
        except WorkspaceError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.delete("/trees/{tree_id}", summary="Delete a tree from workspace")
    def delete_tree(
        tree_id: str,
        request: Request,
        catalog: Annotated[WorkspaceCatalog, Depends(get_catalog)],
    ) -> dict[str, object]:
        try:
            deleted = catalog.delete_tree(tree_id)
            if not deleted:
                msg = f"Tree '{tree_id}' not found."
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
            active = catalog.get_active_tree()
            request.app.state.db_path = Path(active.db_path)
        except WorkspaceError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        else:
            return {"status": "ok", "deleted_tree_id": tree_id, "active_tree_id": active.id}

    return router

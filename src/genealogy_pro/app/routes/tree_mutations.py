"""API routes for direct tree authoring (creating people, parent-child, and spouse links)."""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.tree_authoring import (
    add_person_milestone,
    create_person_canvas,
    delete_person_canvas,
    get_person_relationships,
    link_parent_child,
    link_spouses,
    remove_relationship_canvas,
    update_person_canvas,
)


class CreatePersonRequest(BaseModel):
    given_name: str = Field(default="", max_length=150)
    surname: str = Field(default="", max_length=150)
    sex: str | None = Field(default=None, description="'M' or 'F'")
    birth_year: int | None = Field(default=None, ge=1, le=9999)
    death_year: int | None = Field(default=None, ge=1, le=9999)
    living: str = Field(default="unknown", description="'yes', 'no', or 'unknown'")


class UpdatePersonRequest(BaseModel):
    given_name: str | None = Field(default=None, max_length=150)
    surname: str | None = Field(default=None, max_length=150)
    sex: str | None = Field(default=None, description="'M' or 'F'")
    birth_year: int | None = Field(default=None, ge=1, le=9999)
    death_year: int | None = Field(default=None, ge=1, le=9999)
    living: str | None = Field(default=None, description="'yes', 'no', or 'unknown'")


class PersonMutationResponse(BaseModel):
    id: str
    normalized_name: str
    given_name: str | None
    surname: str | None
    sex: str | None
    birth_year: int | None
    death_year: int | None
    living: str


class PersonRelationshipItem(BaseModel):
    claim_id: str
    claim_type: str
    role: str
    label: str
    person_id: str
    name: str
    sex: str | None = None
    birth_year: int | None = None
    death_year: int | None = None
    lifespan: str | None = None
    event_date: str | None = None


class LinkParentChildRequest(BaseModel):
    child_id: str = Field(..., description="Person ID of child")
    parent_id: str = Field(..., description="Person ID of parent")


class LinkSpouseRequest(BaseModel):
    person_a_id: str = Field(..., description="Person ID of spouse A")
    person_b_id: str = Field(..., description="Person ID of spouse B")
    marriage_year: int | None = Field(default=None, ge=1, le=9999)


class AddMilestoneRequest(BaseModel):
    person_id: str = Field(..., description="Person ID")
    event_type: str = Field(
        ...,
        description="Event type: birth, death, residence, occupation, migration, etc.",
    )
    event_date: str | None = Field(default=None, description="Raw date string as recorded")
    value: str | None = Field(default=None, description="Place or detail of milestone")


class RelationshipResponse(BaseModel):
    claim_id: str
    claim_type: str
    status: str
    subject_person_id: str
    value: str | None


def build_tree_mutations_router() -> APIRouter:
    router = APIRouter(prefix="/api/tree/authoring", tags=["tree_authoring"])

    @router.post(
        "/persons",
        response_model=PersonMutationResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Create a person on the tree canvas",
    )
    def create_person(
        req: CreatePersonRequest,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> PersonMutationResponse:
        if not req.given_name.strip() and not req.surname.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Provide at least a given name or surname.",
            )
        person = create_person_canvas(
            conn,
            given_name=req.given_name,
            surname=req.surname,
            sex=req.sex,
            birth_year=req.birth_year,
            death_year=req.death_year,
            living=req.living,
        )
        return PersonMutationResponse(
            id=person.id,
            normalized_name=person.normalized_name,
            given_name=person.given_name,
            surname=person.surname,
            sex=person.sex,
            birth_year=person.birth_year,
            death_year=person.death_year,
            living=person.living.value,
        )

    @router.post(
        "/parent-child",
        response_model=RelationshipResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Link parent to child",
    )
    def add_parent_child(
        req: LinkParentChildRequest,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> RelationshipResponse:
        try:
            claim = link_parent_child(conn, child_id=req.child_id, parent_id=req.parent_id)
            return RelationshipResponse(
                claim_id=claim.id,
                claim_type=claim.claim_type.value,
                status=claim.status.value,
                subject_person_id=claim.subject_person_id,
                value=claim.value,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.post(
        "/spouses",
        response_model=RelationshipResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Link spouses",
    )
    def add_spouses(
        req: LinkSpouseRequest,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> RelationshipResponse:
        try:
            claim = link_spouses(
                conn,
                person_a_id=req.person_a_id,
                person_b_id=req.person_b_id,
                marriage_year=req.marriage_year,
            )
            return RelationshipResponse(
                claim_id=claim.id,
                claim_type=claim.claim_type.value,
                status=claim.status.value,
                subject_person_id=claim.subject_person_id,
                value=claim.value,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.post(
        "/milestones",
        response_model=RelationshipResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Add a life milestone / vital event for a person",
    )
    def add_milestone(
        req: AddMilestoneRequest,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> RelationshipResponse:
        try:
            claim = add_person_milestone(
                conn,
                person_id=req.person_id,
                event_type=req.event_type,
                event_date=req.event_date,
                value=req.value,
            )
            return RelationshipResponse(
                claim_id=claim.id,
                claim_type=claim.claim_type.value,
                status=claim.status.value,
                subject_person_id=claim.subject_person_id,
                value=claim.value,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.put(
        "/persons/{person_id}",
        response_model=PersonMutationResponse,
        summary="Update person vitals and name on the tree canvas",
    )
    def update_person(
        person_id: str,
        req: UpdatePersonRequest,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> PersonMutationResponse:
        try:
            person = update_person_canvas(
                conn,
                person_id=person_id,
                given_name=req.given_name,
                surname=req.surname,
                sex=req.sex,
                birth_year=req.birth_year,
                death_year=req.death_year,
                living=req.living,
            )
            return PersonMutationResponse(
                id=person.id,
                normalized_name=person.normalized_name,
                given_name=person.given_name,
                surname=person.surname,
                sex=person.sex,
                birth_year=person.birth_year,
                death_year=person.death_year,
                living=person.living.value,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.get(
        "/persons/{person_id}/relationships",
        response_model=list[PersonRelationshipItem],
        summary="List active family relationships for a person",
    )
    def get_relationships(
        person_id: str,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> list[PersonRelationshipItem]:
        items = get_person_relationships(conn, person_id)
        return [PersonRelationshipItem(**item) for item in items]

    @router.delete(
        "/relationships/{claim_id}",
        summary="Remove or unlink a relationship claim",
    )
    def delete_relationship(
        claim_id: str,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
        person_a_id: str | None = None,
        person_b_id: str | None = None,
    ) -> dict[str, object]:
        try:
            remove_relationship_canvas(
                conn,
                claim_id=claim_id,
                person_a_id=person_a_id,
                person_b_id=person_b_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        else:
            return {"status": "ok", "removed_claim_id": claim_id}

    @router.delete(
        "/persons/{person_id}",
        summary="Delete a person from the tree canvas",
    )
    def delete_person(
        person_id: str,
        conn: Annotated[sqlite3.Connection, Depends(get_connection)],
    ) -> dict[str, object]:
        try:
            delete_person_canvas(conn, person_id)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        else:
            return {"status": "ok", "deleted_person_id": person_id}

    return router

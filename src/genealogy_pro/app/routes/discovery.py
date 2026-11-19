"""Free archive discovery API (M3).

The route exposes only providers registered in ``default_registry``. Search/fetch results are
normalized source records; this route does not create claims or identity merges.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from genealogy_pro.app.schemas import (
    ArchiveProviderModel,
    ArchiveSearchHitModel,
    ArchiveSearchRequest,
    ArchiveSearchResultModel,
)
from genealogy_pro.providers.base import (
    ProviderConfigurationError,
    ProviderError,
    RecordReference,
    SearchQuery,
)
from genealogy_pro.providers.registry import default_registry


def build_discovery_router() -> APIRouter:
    """Build the public archive search/fetch API."""
    router = APIRouter(prefix="/api/archive", tags=["archive discovery"])

    @router.get("/providers", response_model=list[ArchiveProviderModel])
    def providers() -> list[ArchiveProviderModel]:
        registry = default_registry()
        result: list[ArchiveProviderModel] = []
        for provider_id in registry.registered():
            capability = registry.provider(provider_id).capabilities()
            result.append(
                ArchiveProviderModel(
                    provider_id=capability.provider_id,
                    display_name=capability.display_name,
                    search_fields=sorted(field.value for field in capability.search_fields),
                    supports_fetch=capability.supports_fetch,
                    requires_credentials=capability.requires_credentials,
                    provider_tier=capability.provider_tier.value,
                    terms_url=capability.terms_of_service.url,
                    terms_checked_on=capability.terms_of_service.checked_on.isoformat(),
                    terms_notes=capability.terms_of_service.notes,
                )
            )
        return result

    @router.post("/{provider_id}/search", response_model=ArchiveSearchResultModel)
    def search(provider_id: str, request: ArchiveSearchRequest) -> ArchiveSearchResultModel:
        registry = default_registry()
        try:
            result = registry.search(
                provider_id,
                SearchQuery(
                    name=request.name,
                    birth_year=request.birth_year,
                    death_year=request.death_year,
                    event_place=request.event_place,
                    birth_place=request.birth_place,
                    country_code=request.country_code,
                    archive_code=request.archive_code,
                    record_type=request.record_type,
                    offset=request.offset,
                    limit=request.limit,
                ),
            )
        except ProviderConfigurationError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return ArchiveSearchResultModel(
            provider_id=provider_id,
            total_found=result.total_found,
            fetched_at=result.fetched_at,
            hits=[
                ArchiveSearchHitModel(
                    provider_id=hit.reference.provider_id,
                    reference=hit.reference.value,
                    person_name=hit.person_name,
                    role=hit.role,
                    event_type=hit.event_type,
                    event_date=hit.event_date,
                    event_place=hit.event_place,
                    source_type=hit.source_type,
                    url=hit.url,
                    archive=hit.provider_archive,
                )
                for hit in result.hits
            ],
        )

    @router.get("/{provider_id}/record")
    def fetch(provider_id: str, reference: str) -> dict[str, object]:
        registry = default_registry()
        try:
            record = registry.fetch(RecordReference(provider_id, reference))
        except ProviderConfigurationError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {
            "provider_id": record.provider_id,
            "reference": record.reference.value,
            "archive": record.archive,
            "title": record.title,
            "citation": record.citation,
            "url": record.url,
            "event_type": record.event_type,
            "event_date": record.event_date,
            "event_place": record.event_place,
            "source_type": record.source_type,
            "source_place": record.source_place,
            "repository_reference": record.repository_reference,
            "persons": [
                {
                    "reference": person.person_ref,
                    "name": person.name,
                    "role": person.role,
                    "age": person.age,
                    "birth_place": person.birth_place,
                }
                for person in record.persons
            ],
            "fetched_at": record.fetched_at.isoformat(),
        }

    return router

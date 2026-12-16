"""API router for Deep Research Agent and Country Packs open registers (Phase 2)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.schemas import (
    DeepResearchDossierModel,
    OpenRegisterSearchRequest,
    OpenRegisterSourceModel,
    ResearchLeadModel,
)
from genealogy_pro.providers.country_packs import CountryPacksCatalog
from genealogy_pro.providers.custom import CustomSourceStore
from genealogy_pro.research.agent import DeepResearchAgent

Database = Annotated[sqlite3.Connection, Depends(get_connection)]


@dataclass(frozen=True, slots=True)
class InvestigateQuery:
    """Optional filters and local-model choices for one investigation."""

    country: str | None = None
    ai_backend: str | None = None
    ai_base_url: str | None = None
    model_id: str | None = None


def _investigate_query(
    country: str | None = Query(default=None),
    ai_backend: str | None = Query(
        default=None,
        description="Backend IA (lmstudio, strata, none)",
    ),
    ai_base_url: str | None = Query(
        default=None,
        description="URL base opcional del servidor IA",
    ),
    model_id: str | None = Query(
        default=None,
        description="ID del modelo específico a utilizar (LM Studio o Strata)",
    ),
) -> InvestigateQuery:
    return InvestigateQuery(country, ai_backend, ai_base_url, model_id)


def build_research_agent_router() -> APIRouter:
    router = APIRouter(prefix="/api/research", tags=["research-agent"])

    @router.get("/packs/sources", response_model=list[OpenRegisterSourceModel])
    def list_open_register_sources(
        conn: Database,
        country: str | None = Query(default=None, description="Filtrar por país (AR, ES, IT, US)"),
        category: str | None = Query(default=None, description="Filtrar por categoría documental"),
    ) -> list[OpenRegisterSourceModel]:
        """List all open registers across country packs and user additions."""
        catalog = CountryPacksCatalog()
        custom_store = CustomSourceStore(conn)
        sources = catalog.get_all_sources(custom_store)

        filtered = [
            s
            for s in sources
            if (not country or s.country == country.upper() or s.country == "GLOBAL")
            and (not category or s.category == category)
        ]

        return [
            OpenRegisterSourceModel(
                id=s.id,
                name=s.name,
                country=s.country,
                category=s.category,
                base_url=s.base_url,
                search_url_template=s.search_url_template,
                description=s.description,
                tier=s.tier,
                record_types=list(s.record_types),
                is_custom=s.is_custom,
                access_method=s.access_method,
                access_reason=s.access_reason,
            )
            for s in filtered
        ]

    @router.post("/search-open-registers", response_model=list[OpenRegisterSourceModel])
    def search_open_registers(
        payload: OpenRegisterSearchRequest, conn: Database
    ) -> list[OpenRegisterSourceModel]:
        """Search multi-country open registers and generate direct search URLs."""
        catalog = CountryPacksCatalog()
        custom_store = CustomSourceStore(conn)
        results = catalog.search_sources(
            surname=payload.surname,
            given_name=payload.given_name,
            country=payload.country,
            category=payload.category,
            year=payload.year,
            custom_store=custom_store,
        )

        return [
            OpenRegisterSourceModel(
                id=r["id"],
                name=r["name"],
                country=r["country"],
                category=r["category"],
                base_url=r["base_url"],
                search_url_template=r["search_url_template"],
                description=r["description"],
                tier=r["tier"],
                record_types=list(r["record_types"]),
                is_custom=r["is_custom"],
                search_url=r.get("search_url"),
                access_method=r["access_method"],
                access_reason=r["access_reason"],
            )
            for r in results
        ]

    @router.post("/investigate/{person_id}", response_model=DeepResearchDossierModel)
    def investigate_person(
        person_id: str,
        conn: Database,
        query: Annotated[InvestigateQuery, Depends(_investigate_query)],
    ) -> DeepResearchDossierModel:
        """Run the Deep Research Agent on an ancestor to formulate an archival plan."""
        catalog = CountryPacksCatalog()
        custom_store = CustomSourceStore(conn)
        agent = DeepResearchAgent(conn, packs_catalog=catalog, custom_store=custom_store)

        dossier = agent.investigate_person(
            person_id,
            focus_country=query.country,
            ai_backend=query.ai_backend,
            ai_base_url=query.ai_base_url,
            model_id=query.model_id,
        )

        return DeepResearchDossierModel(
            person_id=dossier.person_id,
            person_name=dossier.person_name,
            birth_year=dossier.birth_year,
            death_year=dossier.death_year,
            identified_gaps=list(dossier.identified_gaps),
            leads=[
                ResearchLeadModel(
                    source_id=lead.source_id,
                    source_name=lead.source_name,
                    country=lead.country,
                    category=lead.category,
                    lead_description=lead.lead_description,
                    search_url=lead.search_url,
                    tier=lead.tier,
                    priority=lead.priority,
                    access_method=lead.access_method,
                    access_reason=lead.access_reason,
                )
                for lead in dossier.leads
            ],
            local_findings=list(dossier.local_findings),
            recommended_strategy=dossier.recommended_strategy,
            backend_used=dossier.backend_used,
            model_used=dossier.model_used,
        )

    return router

"""Local Deep Research Agent (Phase 2).

Replicates MyHeritage / professional genealogical research assistant.
Analyzes ancestor vitals, identifies research gaps, cross-references open registers
across country packs and custom sources, and produces a structured, actionable research plan.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass
from typing import Any

from genealogy_pro.ai.backends import resolve_backend
from genealogy_pro.ai.lmstudio import (
    AiError,
    ChatClient,
    HttpTransport,
    budget_from_context,
)
from genealogy_pro.providers.country_packs import CountryPacksCatalog
from genealogy_pro.providers.custom import CustomSourceStore
from genealogy_pro.storage.repositories import PersonRepository


@dataclass(frozen=True, slots=True)
class ResearchLead:
    """A prioritized archival lead targeting a specific open register."""

    source_id: str
    source_name: str
    country: str
    category: str
    lead_description: str
    search_url: str
    tier: int
    priority: int  # 1 (Highest) to 5 (Exploratory)
    #: How this source may be searched, derived from its access profile, and why.
    access_method: str = "manual"
    access_reason: str = ""


@dataclass(frozen=True, slots=True)
class DeepResearchDossier:
    """Comprehensive research dossier compiled by the Local Research Agent."""

    person_id: str
    person_name: str
    birth_year: int | None
    death_year: int | None
    identified_gaps: tuple[str, ...]
    leads: tuple[ResearchLead, ...]
    local_findings: tuple[str, ...]
    recommended_strategy: str
    backend_used: str | None = None
    model_used: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ResearchTarget:
    """Target ancestor parameters for research investigation."""

    person_name: str
    byear: int | None
    dyear: int | None
    gaps: tuple[str, ...]
    leads: tuple[ResearchLead, ...]
    ai_backend: str | None = None
    ai_base_url: str | None = None
    model_id: str | None = None


def _generate_llm_strategy(
    target: ResearchTarget,
) -> tuple[str | None, str | None, str | None]:
    """Attempt LLM strategy synthesis via LM Studio or Strata; degrades gracefully."""
    if target.ai_backend == "none":
        return None, None, None
    try:
        resolved = resolve_backend(target.ai_backend)
        target_url = target.ai_base_url or resolved.base_url()
        transport = HttpTransport()
        preflight = resolved.probe(target_url, transport=transport, timeout=3.0)

        target_model = target.model_id or preflight.chat_model
        if not preflight.available or not target_model:
            return None, None, None
        capabilities = next(
            (model for model in preflight.models if model.model_id == target_model), None
        )
        context_length = capabilities.context_length if capabilities is not None else None

        client = ChatClient(transport, base_url=target_url)
        lead_titles = ", ".join(f"{ld.source_name} ({ld.country})" for ld in target.leads[:3])
        gap_text = "; ".join(target.gaps) if target.gaps else "Completitud y expansión colateral"
        prompt = (
            "Actúa como un genealogista profesional de nivel archivo histórico. "
            "Elabora una estrategia de investigación concisa (2 o 3 oraciones en español) "
            f"para el antepasado {target.person_name} (Nac: {target.byear or 'Desconocido'}, "
            f"Def: {target.dyear or 'Desconocido'}). Lagunas documentales: {gap_text}. "
            f"Repositorios abiertos prioritarios: {lead_titles}."
        )
        # A reported zero is the server saying it cannot say; the default context is then the
        # honest budget, not an empty one.
        budget = budget_from_context(context_length or None, response_reserve=350)
        chat_res = client.chat(
            messages=[{"role": "user", "content": prompt}],
            model=target_model,
            budget=budget,
            temperature=0.2,
            timeout=5.0,
        )
        if chat_res.content and chat_res.content.strip():
            return chat_res.content.strip(), resolved.name, target_model
    except (AiError, Exception):
        pass
    return None, None, None


def _assign_lead_priority(
    category: str,
    person_display_name: str,
    source_name: str,
    surname: str,
    byear: int | None,
) -> tuple[int, str]:
    """Assign archival search priority and tailored lead description."""
    if category in ("civil_records", "civil_and_parish") and byear is None:
        return 1, f"Buscar acta de nacimiento/bautismo de {person_display_name} en {source_name}."
    if category == "immigration":
        return 2, f"Rastrear manifiesto de barco o arribo migratorio para el apellido {surname}."
    if category in ("census", "census_and_historical"):
        return 2, "Localizar al grupo familiar en cédulas de empadronamiento y censos históricos."
    if category == "newspapers":
        return 4, (
            "Explorar hemerotecas digitales por avisos necrológicos, "
            "menciones comerciales o judiciales."
        )
    return 3, f"Consultar fondo documental en {source_name}."


class DeepResearchAgent:
    """Agent that orchestrates genealogical research across open registers and local knowledge."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        packs_catalog: CountryPacksCatalog | None = None,
        custom_store: CustomSourceStore | None = None,
    ) -> None:
        self._conn = conn
        self._catalog = packs_catalog or CountryPacksCatalog()
        self._custom_store = custom_store or CustomSourceStore(conn)

    def investigate_person(  # noqa: PLR0913
        self,
        person_id: str,
        *,
        focus_country: str | None = None,
        target_surname: str | None = None,
        target_given_name: str | None = None,
        ai_backend: str | None = None,
        ai_base_url: str | None = None,
        model_id: str | None = None,
    ) -> DeepResearchDossier:
        """Run a full genealogical investigation on an ancestor."""
        person_repo = PersonRepository(self._conn)
        person = person_repo.get(person_id)
        if person is None:
            raise LookupError(f"No se encontró la persona {person_id}")

        given_name = target_given_name or person.given_name or ""
        surname = target_surname or person.surname or ""
        byear = person.birth_year
        dyear = person.death_year

        # 1. Identify research gaps for this person
        gaps: list[str] = []
        if byear is None:
            gaps.append("Sin fecha o partida de nacimiento comprobada")
        if dyear is None and person.living.value != "yes":
            gaps.append("Sin registro o partida de defunción")

        parents_sql = """
            SELECT count(*) as count
              FROM claim c
              JOIN claim_role cr ON cr.claim_id = c.id
             WHERE c.claim_type = 'parent_child'
               AND cr.role = 'child'
               AND cr.person_id = ?
               AND c.tombstoned_at IS NULL
        """
        row = self._conn.execute(parents_sql, (person_id,)).fetchone()
        parent_count = row["count"] if row else 0
        if parent_count < 2:
            gaps.append(f"Línea de progenitores incompleta ({parent_count}/2 registrados)")

        # 2. Gather matching open registers from Country Packs + Custom Sources
        all_sources = self._catalog.get_all_sources(self._custom_store)
        leads: list[ResearchLead] = []

        for src in all_sources:
            if focus_country and src.country != focus_country.upper() and src.country != "GLOBAL":
                continue

            search_url = src.format_search_url(
                surname=surname,
                given_name=given_name,
                year=byear or dyear,
            )
            prio, lead_desc = _assign_lead_priority(
                src.category, person.display_name, src.name, surname, byear
            )
            leads.append(
                ResearchLead(
                    source_id=src.id,
                    source_name=src.name,
                    country=src.country,
                    category=src.category,
                    lead_description=lead_desc,
                    search_url=search_url,
                    tier=src.tier,
                    priority=prio,
                    access_method=src.access_method,
                    access_reason=src.access_reason,
                )
            )

        leads.sort(key=lambda x: (x.priority, x.tier))

        # 3. Query local corpus for relevant findings
        local_findings: list[str] = []
        fts_sql = """
            SELECT title, snippet(source_fts, 1, '<b>', '</b>', '...', 10) as match
              FROM source_fts
             WHERE source_fts MATCH ?
             LIMIT 5
        """
        try:
            query = f'"{surname}"' if surname else "familia"
            for fts_row in self._conn.execute(fts_sql, (query,)):
                local_findings.append(f"{fts_row['title']}: {fts_row['match']}")
        except Exception:
            pass

        # Strategy narrative (deterministic default)
        strategy = (
            f"Estrategia para {person.display_name}: Se recomienda comenzar por "
            f"{leads[0].source_name} para cerrar la laguna prioritaria "
            f"('{gaps[0] if gaps else 'expansión colateral'}'), seguido de la correlación "
            "con registros migratorios y censales."
            if leads
            else "No se encontraron repositorios abiertos disponibles para los filtros actuales."
        )

        # AI synthesis if local server is online
        ai_strat, backend_used, model_used = _generate_llm_strategy(
            ResearchTarget(
                person_name=person.display_name,
                byear=byear,
                dyear=dyear,
                gaps=tuple(gaps),
                leads=tuple(leads),
                ai_backend=ai_backend,
                ai_base_url=ai_base_url,
                model_id=model_id,
            )
        )
        if ai_strat:
            strategy = ai_strat

        return DeepResearchDossier(
            person_id=person_id,
            person_name=person.display_name,
            birth_year=byear,
            death_year=dyear,
            identified_gaps=tuple(gaps),
            leads=tuple(leads),
            local_findings=tuple(local_findings),
            recommended_strategy=strategy,
            backend_used=backend_used,
            model_used=model_used,
        )

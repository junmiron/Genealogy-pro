# research

## Overview
`genealogy_pro.research` provides a local deep-research workflow for one ancestor. It loads a person from the project database, identifies basic documentary gaps, gathers matching open-register leads from country packs and custom sources, queries local FTS source matches, and optionally asks a local LLM backend for a short strategy narrative.

## Interface
- `ResearchLead` (frozen dataclass): one prioritized archival lead (`source_id`, `source_name`, `country`, `category`, `lead_description`, `search_url`, `tier`, `priority`). [`agent.py:ResearchLead`]
- `DeepResearchDossier` (frozen dataclass): investigation result for a person (`person_id`, `person_name`, birth/death years, gaps, leads, local findings, strategy, optional backend/model). [`agent.py:DeepResearchDossier`]
- `DeepResearchDossier.to_dict() -> dict[str, Any]`: serializes the dossier via `dataclasses.asdict`. [`agent.py:DeepResearchDossier.to_dict`]
- `ResearchTarget` (frozen dataclass): target parameters passed to LLM strategy synthesis. [`agent.py:ResearchTarget`]
- `_generate_llm_strategy(target: ResearchTarget) -> tuple[str | None, str | None, str | None]`: resolves/probes an AI backend, picks a chat model, builds a prompt, and returns `(strategy, backend_name, model_id)` or `(None, None, None)`. [`agent.py:_generate_llm_strategy`]
- `_assign_lead_priority(...) -> tuple[int, str]`: assigns lead priority/description by source category and missing birth year. [`agent.py:_assign_lead_priority`]
- `DeepResearchAgent` (class): orchestrates person lookup, gap detection, source lead collection, local FTS lookup, and strategy synthesis. [`agent.py:DeepResearchAgent`]
- `DeepResearchAgent.__init__(conn, packs_catalog=None, custom_store=None)`: stores DB connection and defaults catalog/custom-store dependencies. [`agent.py:DeepResearchAgent.__init__`]
- `DeepResearchAgent.investigate_person(person_id, *, focus_country=None, target_surname=None, target_given_name=None, ai_backend=None, ai_base_url=None, model_id=None) -> DeepResearchDossier`: runs the investigation and returns a dossier. [`agent.py:DeepResearchAgent.investigate_person`]

## Invariants
- Investigation requires an existing person; missing person raises `LookupError`. [`agent.py:DeepResearchAgent.investigate_person`]
- Gaps are derived from missing birth year, missing death year when `person.living` is not `"yes"`, and fewer than 2 parent-child claim roles for the person (non-tombstoned parent claims only). [`agent.py:DeepResearchAgent.investigate_person`]
- Lead collection uses `CountryPacksCatalog.get_all_sources(self._custom_store)` and skips sources whose country does not match `focus_country` unless source country is `GLOBAL`. [`agent.py:DeepResearchAgent.investigate_person`]
- Leads are sorted by `(priority, tier)` before dossier creation. [`agent.py:DeepResearchAgent.investigate_person`]
- LLM strategy is optional: backend `none`, unavailable probe, missing model, AI errors, or empty response leave the deterministic strategy in place. [`agent.py:_generate_llm_strategy`, `agent.py:DeepResearchAgent.investigate_person`]

## Side Effects
- Reads person data through `PersonRepository(self._conn).get(person_id)`. [`agent.py:DeepResearchAgent.investigate_person`]
- Executes SQL reads on `claim`/`claim_role` and FTS query `SELECT ... FROM source_fts WHERE source_fts MATCH ?`. [`agent.py:DeepResearchAgent.investigate_person`]
- May perform local-network AI probe/chat calls through `resolve_backend`, `HttpTransport`, and `ChatClient.chat` when AI synthesis is attempted. [`agent.py:_generate_llm_strategy`]
- No database writes or file writes in this module. [`agent.py:DeepResearchAgent.investigate_person`, `agent.py:_generate_llm_strategy`]

## Verification
- Run: `pytest`

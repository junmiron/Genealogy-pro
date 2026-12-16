# routes

## Overview
`genealogy_pro.app.routes` contains FastAPI route modules mounted by `genealogy_pro.app.main.create_app()`. Each module exposes a focused API surface (tree, review, evidence/chain, conflicts, coverage, GEDCOM, workspace, identity, research, AI, map, export/report, etc.).

## Interface
- Route builders/modules: `ai`, `chain`, `conflicts`, `coverage`, `custom_sources`, `discovery`, `document_intake`, `export`, `gedcom_ops`, `graphrag`, `identity`, `map_view`, `report`, `research_agent`, `research_plan`, `research_runs`, `review`, `tree`, `tree_mutations`, `workspace`. [directory files]
- Each module defines FastAPI `APIRouter` handlers and request/response wiring for its domain slice. [per-file router/handler definitions]

## Invariants
- Routes are thin adapters: validate/parse request input, call domain/storage services, return schemas/errors. [route modules]
- DB access is obtained through app dependencies (`get_connection`/app deps), not ad-hoc global connections. [route modules]

## Side Effects
- HTTP request handling; reads/writes database state via delegated services; some routes trigger file/import/export/AI/provider operations.

## Verification
- Run: `pytest`

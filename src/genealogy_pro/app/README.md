# app

## Overview
`genealogy_pro.app` is the application layer: CLI commands, FastAPI app/routes/schemas/deps, report/tree/chain/conflict/coverage views, document intake, AI/research/retrieval command wiring, and tree authoring/export helpers. It connects domain/storage/evidence/provider services to user-facing interfaces.

## Interface
- CLI entry: `cli.py` (`main`/command handlers) and command modules (`*_commands.py`) for DB, import/export, GEDCOM, tree, review, conflicts, coverage, privacy, report, archive, research, retrieval, AI, capture, merge, pack, serve, transcribe. [`cli.py:*`]
- FastAPI app: `main.py` (`create_app`), `deps.py` (DB/connection dependencies), `schemas.py`, `errors.py`, `exit_codes.py`. [`main.py:*`, `deps.py:*`, `schemas.py:*`]
- API routes (`routes/*`): AI, chain, conflicts, coverage, custom sources, discovery, document intake, export, GEDCOM ops, GraphRAG, identity, map view, report, research agent/plan, review, tree, tree mutations, workspace. [`routes/*.py`]
- Views/services: `tree_view.py`, `chain_view.py`, `coverage_view.py`, `conflict_view.py`, `report_view.py`, `person_page.py`, `export_view.py`, `data_export.py`, `document_intake.py`, `tree_authoring.py`, `draft_package.py`, `erasure.py`, `privacy_view.py`. [`*.py`]

## Invariants
- Routes/commands delegate domain logic to storage/evidence/retrieval/providers modules; this layer handles I/O, validation, and response/CLI formatting. [`cli.py:*`, `main.py:*`, `routes/*`]
- DB connections are provided per request/command context (see deps/engine usage). [`deps.py:*`, `main.py:*`]
- Error/exit-code mapping is centralized (`errors.py`, `exit_codes.py`). [`errors.py:*`, `exit_codes.py:*`]

## Side Effects
- Reads/writes workspace SQLite databases and media/export/report files. [`deps.py:*`, `document_intake.py:*`, `data_export.py:*`]
- Serves HTTP API (FastAPI/uvicorn) and CLI output. [`main.py:*`, `serve_commands.py:*`, `cli.py:*`]
- May invoke local AI backends, provider HTTP calls, and file import/export operations through delegated services. [`ai_commands.py:*`, `document_intake.py:*`, `gedcom_commands.py:*`]

## Verification
- Run: `pytest`

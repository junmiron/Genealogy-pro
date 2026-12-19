# routes

## Overview
`genealogy_pro.app.routes` contains FastAPI route modules mounted by `genealogy_pro.app.main.create_app()`. Each module exposes a focused API surface (tree, review, evidence/chain, conflicts, coverage, GEDCOM, workspace, identity, research, AI, map, export/report, etc.).

## Interface
- Route builders/modules: `ai`, `chain`, `conflicts`, `coverage`, `custom_sources`, `discovery`, `document_intake`, `export`, `gedcom_ops`, `graphrag`, `identity`, `map_view`, `report`, `research_agent`, `research_plan`, `research_runs`, `review`, `setup`, `tree`, `tree_mutations`, `workspace`. [directory files]
- Setup router (`setup.py`): `build_setup_router(store=..., supervisor=..., hardware_probe=..., cloud_probe=..., downloader=...)`; endpoints `GET /api/setup/status`, `PUT /api/setup/choice`, `PUT /api/setup/cloud`, `GET /api/setup/models`, `POST /api/setup/download`, `DELETE /api/setup/download`.
- Each module defines FastAPI `APIRouter` handlers and request/response wiring for its domain slice. [per-file router/handler definitions]

## Invariants
- Routes are thin adapters: validate/parse request input, call domain/storage services, return schemas/errors. [route modules]
- DB access is obtained through app dependencies (`get_connection`/app deps), not ad-hoc global connections. [route modules]

## Side Effects
- HTTP request handling; reads/writes database state via delegated services; some routes trigger file/import/export/AI/provider operations.

## Verification
- Run: `pytest`

## Setup API

`routes/setup.py` backs both the first-run wizard and the Settings AI section:

- `GET /api/setup/status` returns the saved choice, library path, hardware summary, model catalog with recommendation, cloud config summary (`has_key` only) and managed runtime state; `needs_setup` is true when `setup_choice` is unset. It does not touch the workspace database.
- `PUT /api/setup/choice` persists `local`, `cloud` or `skip`; `PUT /api/setup/cloud` accepts `base_url`, `model` and a write-only `api_key`, rejects non-loopback `http://` and missing fields, tests reachability through the cloud preflight and never returns or logs the key.
- `GET /api/setup/models` returns detected hardware, catalog entries and recommendation.
- `POST /api/setup/download` requires `entry_id` plus `license_confirmed: true`, persists the local choice, downloads the pinned runtime and model with progress tracked in the runtime state and starts the supervised server; `DELETE /api/setup/download` cancels the active download.

The desktop shell (`app/desktop.py`) builds the same FastAPI app with this router and a loopback-only server on an OS-assigned port. `gpro serve` remains unchanged on `127.0.0.1:8765`.

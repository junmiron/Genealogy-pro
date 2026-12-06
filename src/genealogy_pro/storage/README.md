# storage

## Overview
`genealogy_pro.storage` implements SQLite persistence for the project: engine/connection setup, migrations, codec helpers, repositories, provenance log, FTS, graph-store adapter, backup/restore, workspace/pack-binding metadata.

## Interface
- Engine/migrations: `engine` connection helpers, `migrator` (`init_database`, migration application), SQL migrations under `migrations/`. [`engine.py:*`, `migrator.py:*`, `migrations/*`]
- Repositories: CRUD/query repositories for domain entities (persons, sources, claims, evidence, media, proposals, etc.). [`repositories.py:*`]
- Provenance: append-only provenance log helpers/verification. [`provenance_log.py:*`]
- Search: FTS schema/query helpers. [`fts.py:*`]
- Graph adapter: `SqliteGraphStore` implementing domain graph reads (`ancestors`, `descendants`, `explain_claim`). [`graph_store_sqlite.py:SqliteGraphStore`]
- Backup/codec/workspace/binding: backup/export-restore helpers, JSON/value codec, workspace DB paths/metadata, pack binding storage. [`backup.py:*`, `codec.py:*`, `workspace.py:*`, `pack_binding.py:*`]

## Invariants
- SQLite is the system of record; migrations define schema evolution (`0001`..`0010`). [`migrator.py:*`, `migrations/*`]
- Provenance/history is append-only and recorded alongside mutations. [`provenance_log.py:*`]
- Repository methods map between SQLite rows and domain entities/IDs. [`repositories.py:*`, `codec.py:*`]
- Graph traversal/explanation is read-only over stored claims/roles/evidence. [`graph_store_sqlite.py:*`]

## Side Effects
- Reads/writes SQLite database files, WAL/side files, and backup artifacts. [`engine.py:*`, `backup.py:*`, `migrator.py:*`]
- FTS/index/embedding columns may be updated by indexing/migration flows. [`fts.py:*`, `migrations/0010_add_embedding_columns.sql`]

## Verification
- Run: `pytest`

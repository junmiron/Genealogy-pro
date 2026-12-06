# migrations

## Overview
`genealogy_pro.storage.migrations` contains ordered SQLite schema migrations for Genealogy Pro. The migrator applies them to create/upgrade the database schema.

## Interface
- SQL migrations: `0001_initial_schema.sql` through `0010_add_embedding_columns.sql` (schema, evidence support, FTS, source record date, contradiction severity, media/name search, media association, proposed evidence, identity merge candidate, embedding columns). [SQL files]
- `__init__.py`: package marker.

## Invariants
- Migrations are ordered by numeric prefix and applied by `storage.migrator`. [`../migrator.py:*`]
- Schema changes are captured as SQL files, not ad-hoc runtime DDL.

## Side Effects
- Applied migrations mutate SQLite schema/data as defined by SQL.

## Verification
- Run: `pytest`

# ADR-036: Multi-Tree Workspace Isolation with Shared Declarative Packs

## Context

Originally, Genealogy Pro assumed a single SQLite database (`data/genealogy.db`). When researching extended family lines (e.g. maternal vs paternal lineages, or distinct client trees), users need the ability to maintain independent family trees without risking database pollution, while retaining access to shared country packs (`ar`, `es`, `it`, `pl`, `us`) and custom web sources.

## Decision

1. **Workspace Tree Metadata Table:**
   - Introduce `workspace_tree` table to store tree identity (`id`, `name`, `description`, `active_pack`, `is_active`, `created_at`, `updated_at`).
2. **Independent Tree Databases:**
   - Trees are created under `data/trees/{tree_id}.db` or as isolated schemas initialized with the full set of system-of-record migrations.
   - Activating a tree switches the runtime connection pool target and notifies the UI.
3. **Shared Declarative Registry:**
   - Regional archive packs and custom sources remain globally accessible across all trees. Each tree simply stores its preferred default pack identifier.

## Consequences

- Researchers can create and switch between trees directly from the top navigation bar.
- Tree switches do not require restarting the application server.
- High-assurance evidence invariants and audit trails remain isolated per tree database.

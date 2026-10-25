# ADR-001 — SQLite/WAL as the system of record; deterministic core with no runtime dependencies

**Status:** Accepted · **Date:** 2026-10-25 (recorded at the M0 checkpoint) · **Tasks:** 0.1, 0.6
**Spec:** §3 AD-1, AD-2 · **Code:** `storage/engine.py`, `storage/migrator.py`, `storage/migrations/`

## Context

The v3 design mandated a seven-container Compose stack (Neo4j 5 + APOC/GDS, Redis, worker fleet).
Docker is not installed on this machine, so that stack could never run as written. Meanwhile the
data is one family's research: 10⁴–10⁵ persons, single writer, no collaboration, and a hard
reproducibility requirement (SPEC §1) — identical inputs must produce identical scores across runs,
machines and model reloads.

## Decision

One SQLite file (`data/genealogy.db`) is the system of record, opened through `storage/engine.py`:

- **WAL** so the UI can read while an import writes (SPEC §13).
- **`synchronous=FULL`**, stricter than WAL's usual `NORMAL`: this file holds irreplaceable research,
  and a power loss must not cost the last committed mutation.
- **`foreign_keys=ON`, verified after connect.** SQLite defaults it *off*, per connection.
- **Explicit transactions** (`isolation_level=None`). Forgetting to begin one must not silently
  autocommit half a mutation; the caller owns `BEGIN`/`COMMIT`.
- **`ON DELETE RESTRICT` on every foreign key**, with a test asserting no cascade exists anywhere.
  Deleting a provider that still has sources is refused, not silently emptied.
- **Migrations are ordered `.sql` files** with checksums taken over line-ending-normalized text.
- **M0 ships zero runtime dependencies.** The deterministic core is stdlib-only so scores are
  byte-reproducible (SPEC §3 AD-5). FastAPI/Pydantic arrive in M1 at the edges, never in scoring.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| Neo4j now, as v3 specified | Personal-tree scale needs no graph database; claims-as-nodes is naturally relational, and recursive CTEs already beat SPEC §13's target by two orders of magnitude. The `GraphStore` port (`domain/graph.py`) keeps a Neo4j adapter possible without forking the domain. |
| PostgreSQL | A server to install, configure and back up, in exchange for concurrency this single-writer app cannot use. |
| Gramps XML / GEDCOM as the store | No joins, no transactional unit, and SPEC §4's provenance chain could not be enforced on write — a file format is not a constraint system. |
| One JSON file per person | Cannot commit a mutation and its audit entry atomically (ADR-003), which is the property this application rests on. |

## Consequences

- WAL cannot be enabled on `:memory:`, so `connect(":memory:")` raises instead of pretending; every
  integration test uses a temporary file. This costs a few seconds per suite and buys realism.
- `PRAGMA foreign_keys` is a **no-op inside a transaction**, so enforcement is set at connect time
  and any code that toggles it (restore, ADR-006) must do so outside one — a detail that would
  otherwise silently disable integrity for the rest of that connection's life.
- Single writer means long transactions are the only contention source; `busy_timeout` plus short
  repository transactions is the whole strategy until M1 needs more.
- Checksums over normalized SQL because this repo checks out CRLF on Windows: hashing raw bytes would
  report an edited migration on a clean clone.
- The escape hatch for scale is an adapter behind an existing port, not a rewrite — but nothing today
  pays for that option except the discipline of keeping traversal behind `domain/graph.py`.

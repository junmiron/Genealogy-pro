"""SQLite storage: engine, migrations, guarded repositories (SPEC §4, §9).

Modules are imported by path — `storage.engine`, `storage.migrator` — so a caller depends on the
piece it needs and the dependency direction stays clear: storage imports `domain-model` only, never
`normalization`, `evidence`, `ai/` or `providers/` (openspec/config.yaml).
"""

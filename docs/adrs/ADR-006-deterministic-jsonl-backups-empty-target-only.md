# ADR-006 — Byte-deterministic JSONL archives; restore into an empty database only

**Status:** Accepted · **Date:** 2026-10-25 (recorded at the M0 checkpoint) · **Task:** 0.9
**Spec:** §9 (`storage/backup.py`), §12 ("back up before every migration") · **Code:**
`storage/backup.py`, `app/db_commands.py`

## Context

The archive has to survive this application's own future bugs: a wrong migration, an import written next
month, a table edited by hand. It also has to be readable when the database it came from is damaged —
which is often the only moment someone reaches for it. SPEC §9 sketches `gpro db backup` as one file;
the task brief asked for "gzipped JSONL with manifest and checksums", one member per table.

## Decision

**One `.tar.gz`: `manifest.json` plus one uncompressed `<table>.jsonl` per record table.** Gzip is applied
once, at the container — compressing members inside a compressed container buys nothing and makes each
member's bytes depend on the compressor's choices. Rows leave in **primary-key order** through the same
canonical encoder the provenance log hashes with; the manifest records columns, row count and sha256 per
member, and the result reports the digest of the whole file.

**Determinism is pinned rather than hoped for.** gzip `mtime=0`, `compresslevel` as a named constant, tar
members built by hand (`mode 0644`, uid/gid 0, empty uname/gname), `GNU_FORMAT` because PAX headers carry
access and creation times that would each need pinning — forgetting one is invisible. Two backups of an
unchanged database are therefore **byte-identical**, verified by test: a checksum answers "did anything
move?" without needing a diff. Wall-clock time appears in the *filename* and nowhere inside.

**`create_backup` deliberately does not verify the hash chain.** A backup is what you reach for when a
database is already suspect; refusing to write one because the audit trail does not link up would destroy
the last copy someone has. Integrity is demanded at restore instead.

**Restore order:** verify the archive end to end (pure read, no database opened) → migrate an empty target
→ refuse if it holds records → **one transaction**: insert with `PRAGMA foreign_keys=OFF`, then
`foreign_key_check()` and `verify_chain()` **before** `COMMIT`, rolling back everything on failure → rebuild
the search index outside the transaction. Derived FTS tables and `schema_migration` are excluded: rows
rebuild the indexes, and replaying migrations credits the target with history it actually ran.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| `sqlite3.backup()` file copy (kept as `engine.snapshot()`) | Opaque, unverifiable short of opening it, and ties every archive to one SQLite version. It stays for pre-migration snapshots — where the goal is "restore this exact file in seconds", not portability. |
| CSV per table | Loses types, NULLs and composite primary keys; `jurisdiction_assertion` (INTEGER pk) and `external_ref` (composite) are exactly where it breaks. |
| JSON dump with a timestamp inside | Destroys the checksum-as-diff property for a stamp the filesystem already keeps. |
| Restore-with-merge into an existing tree | Needs rules about which record wins — policy nobody has asked for, and guessing would silently rewrite research. The refusal names what it found in the way. |

## Consequences

- **Bytes cannot round-trip through JSONL**, so a column declared `BLOB` or `ANY` aborts a backup before
  anything is written. The schema is STRICT with none today; adding one means revisiting this ADR, which
  is why the refusal says so explicitly rather than corrupting quietly.
- Drift is asymmetric: an archive naming **fewer** tables restores them empty (that data did not exist
  yet — the truth), while one naming a table or column this schema lacks is refused, because dropping the
  difference on every restore would empty the research it carries. Row keys must equal the manifest's
  columns exactly; no coercion of missing or extra keys.
- A tampered member carrying *its own* correct digest still passes verification: checksums prove a file is
  intact, never that its content is internally consistent. The checks that decide whether restored rows fit
  together are therefore inside the transaction — after `COMMIT` there is nothing left to undo.
- Default archive names carry a UTC stamp to the second, so two backups taken within one second overwrite
  each other; scripted runs should pass `--out`/`name`. Accepted: silent duplicate files would be worse.
- `tarfile.extractfile()` raises `KeyError` rather than returning `None`, and a stream-mode tar cannot rewind
  once `getmembers()` has read to EOF — so the reader opens by filename in `r:gz`, because the manifest must
  be believed before its members are hashed.

# Proposal: backfill foundation capability specs

## Why

`SPEC.md` is the only place where most of the system's agreed behavior is written
down. OpenSpec holds a single capability (`bulk-document-intake`) while the code
ships twenty modules, so the source-of-truth table in `AGENTS.md` ranks a
monolith above specs that do not exist. Until the behavior lives under
`openspec/specs/`, every future change either edits the monolith or silently
leaves it stale.

This is batch 1 of the backfill: the three foundation capabilities every other
module depends on.

## What Changes

- Add capability spec `domain-model` (entities, ids, dates, places, projection,
  provenance).
- Add capability spec `normalization` (names, dates, places parsing/comparison).
- Add capability spec `storage-sqlite` (SQLite system of record, migrations,
  repositories, provenance log, FTS, backup/restore, graph adapter).
- No production code, schema, migration or behavior changes.

## SPEC.md section disposition (batch 1)

| SPEC section | Disposition |
|---|---|
| §4 Domain model | Requirements, backfilled into `domain-model`, `normalization` and `storage-sqlite` |
| §4 Additions (date type, place authority, projection, privacy fields, provenance log) | Requirements, backfilled into the same three capabilities |
| §3 Architecture decisions | Design context; stays a decision record, not a capability requirement |
| §9 Project structure | Design context; module-to-directory mapping, no behavior |
| §10 Code style | Convention; already enforced by tooling config |
| §11 Testing strategy | Process; stays in `AGENTS.md` and the gate |
| §12 Boundaries | Process and invariants; invariant requirements land in the capability they protect |
| §13 Performance targets | Non-functional requirements; split into the capability whose operation they bound |
| §14 Milestone acceptance criteria | Verification history; content is covered by the capability requirements |
| §15 Open questions | Answered or obsolete; dropped |

## Impact

- Affected specs: `domain-model`, `normalization`, `storage-sqlite` (new).
- Affected code: none.
- Retires nothing yet. `SPEC.md` and `CAPABILITY-MAP.md` stay until every section
  has a capability home (final backfill batch).

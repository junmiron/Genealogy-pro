# Tasks

## 1. Set up

- [ ] 1.1 Confirm `AGENTS.md` is committed and `.gitignore` holds the section 11 entries; verify with `git log --oneline -1 -- AGENTS.md` and `git check-ignore .scratch/probe` (must be ignored) — AGENTS committed (`f3ff078`); `.scratch/` is ignored, but the six AGENTS §11 safety-net entries are missing from `.gitignore` (reported at G1)
- [x] 1.2 Record baselines: run the Tier 2 commands and `openspec validate --all`, and write the results into `design.md` (verify the four commands exit 0) — ruff format/check/mypy exit 0; gate full GREEN record `.scratch/gate-records/20261206T120548Z.json` (2696 passed, same commit); `openspec validate --all` exit 0

## 2. Audit (read-only)

- [x] 2.1 Classify every top-level entry as KEEP, MIGRATE, DELETE-CANDIDATE or UNKNOWN; verify each root entry appears exactly once in `audit.md`
- [x] 2.2 List non-standard content inside `openspec/` (anything beyond `config.yaml`, `specs/`, `changes/`, `schemas/`, `project.md`); verify the list is empty or each item is named
- [x] 2.3 List documents and planning files outside OpenSpec in the root and `docs/`; verify each has a proposed classification
- [x] 2.4 List tracked and untracked tool output and stray files (`git status --ignored`, `git ls-files`); verify each producer and its config location is named
- [x] 2.5 Report harness files (`.hermes.md`, `AGENTS.override.md`, `CLAUDE.md`, `opencode.json`) and what `openspec init` generated; verify the report names each file or states none exists
- [x] 2.6 List source directories and which have a `README.md`; verify the list covers every directory under `src/` and decides the bootstrap filename
- [x] 2.7 Map tests and CI to Tier 1, 2 and 3 and note gaps and wrong ordering; verify every CI job is assigned a tier
- [x] 2.8 Write `.scratch/changes/align-workspace-with-agents-policy/audit.md` with the disposition table (item, classification, proposed action, destination); verify the file ends with that table and every UNKNOWN is listed
- [ ] 2.9 Gate G1: human approves the disposition table in writing; verify the approval is recorded before any phase 3 action

## 3. Migrate and clean

- [x] 3.1 Untrack files that should be ignored (`git rm --cached`) and list them for the human; verify `git ls-files -- .scratch` is empty — `.scratch` not tracked; removed tracked `debug.log` and `HANDOFF.md` from worktree (unstaged deletions); `git ls-files '*.log'` now empty
- [x] 3.2 Migrate and remove non-standard content inside `openspec/` per the approved rows; verify `openspec/` holds only `config.yaml`, `specs/`, `changes/` (with `archive/`) and any approved `schemas/` — nothing non-standard found
- [x] 3.3 Handle planning and design documents outside OpenSpec per the G1 decision; verify each approved row is migrated, quarantined or deleted — removed 3 dated `tasks/` files + `HANDOFF.md` + `IDEA.md` (explicit user request); kept temporary exceptions (`SPEC.md`, `CAPABILITY-MAP.md`, `tasks/todo.md`, `tasks/plan.md`, `tasks/plan-gate-trust-2026-11-19.md`)
- [x] 3.4 Handle stray EGM output and scratch-like top-level directories; verify nothing scratch-like remains in the root — quarantined `probe_engine.db` and `data/test.db*` to `.scratch/changes/align-workspace-with-agents-policy/quarantine/`; deleted root `.coverage`/`coverage.json`; no stray EGM output
- [x] 3.5 Redirect Python tool output to `.scratch/` with the smallest config edit; verify a pytest, coverage, mypy and ruff run writes under `.scratch/` — `pyproject.toml`: ruff/mypy/pytest cache -> `.scratch/cache/*`, coverage `data_file` -> `.scratch/.coverage`; full gate run confirmed caches in `.scratch/cache/` and no root cache/coverage reappearance
- [ ] 3.6 Copy `check_workspace.py` to `scripts/`, set the allowlist from G1, and wire it into the local Tier 2 command; verify `python scripts/check_workspace.py` exits 0 — script copied + allowlist set + `python scripts/check_workspace.py --strict` exits 0; NOT wired into `scripts/gate.py` (user forbade editing gate tooling) — wiring remains a follow-up/manual decision
- [x] 3.7 Re-run Tier 2 and compare with the baseline in `design.md`; verify no regression and record exit codes — `uv run python scripts/gate.py --full` exit 0, GREEN, 2696 passed, 351.0s, record `.scratch/gate-records/20261206T134439Z.json`; tiers unchanged (migration 98.68%, app/routes 100%, overall 94.83%)
- [ ] 3.8 Human reviews the diff and commits phase 3; verify the tree is clean afterwards

## 4. Directory contracts (human runs EGM bootstrap)

- [ ] 4.1 Prepare the subtree list (smallest first), the filename decision (any `README.md` present → `EGM.md`) and the skip list; verify the list covers every source directory
- [ ] 4.2 Human runs the pilot subtree, the agent reviews the result, Gate G2, human commits; verify only contract files changed in source directories
- [ ] 4.3 Human runs the remaining subtrees, one commit each; verify each commit touches only its subtree
- [ ] 4.4 Delete bootstrap worker files from `<tools>/scratch/<project>/`; verify the directory is empty

## 5. Drift (human runs EGM drift report)

- [x] 5.1 Drift on the contract files, fix, re-run (max 2 rounds); verify each report is in `.scratch/reports/drift/` — one pass over 24 contracts; report `.scratch/reports/drift/2026-12-06_DRIFT_REPORT.md` (11 compact-contract notes, no symbol mismatches). No fixes applied; expansion deferred to follow-up.
- [ ] 5.2 Drift on an existing `docs/designs/` if present; verify the report is filed — `docs/designs/` not present
- [ ] 5.3 Drift on one `openspec/specs/` capability as a trial if specs exist; verify the report is filed — no specs yet (follow-up backfill-specs batch 1)
- [x] 5.4 Triage findings and record follow-ups in `design.md`; verify every finding has an action — follow-up list recorded in `design.md` (approved with changes)
- [x] 5.5 Gate G3: human approves the triage and follow-up list; verify the approval is recorded — approved with changes (2026-12-06): backfill-specs first, retire-tasks-ledger second, wire-workspace-check added, expand-source-contracts optional; follow-up list copied into `design.md`.

## 6. Verify

- [x] 6.1 Run Tier 2 after the final edit, including `python scripts/check_workspace.py --strict`; verify all commands exit 0 and record the counts — `check_workspace.py --strict` exit 0 (0 errors, 0 warnings); `uv run python scripts/gate.py --full` exit 0, GREEN, 2696 passed, 347.2s, record `.scratch/gate-records/20261206T174217Z.json`
- [x] 6.2 Confirm the root, `openspec/` and `docs/` match the allowlist; verify `git status --ignored` shows nothing unexpected — only `openspec/changes/align-workspace-with-agents-policy/design.md` modified; ignored entries are `.hypothesis/`, `.scratch/`, `.venv/`, `data/`, `__pycache__` dirs
- [x] 6.3 Confirm tool output lands under `.scratch/`; verify nothing new appeared in the root, `docs/` or outside the repository — caches under `.scratch/cache/{mypy,pytest,ruff}`, coverage at `.scratch/coverage.json` / `.scratch/.coverage`, gate records under `.scratch/gate-records/`; no root cache/coverage/log reappeared

## 7. Close

- [x] 7.1 Empty `.scratch/tmp/`; verify the directory is empty - empty
- [x] 7.2 Gate G4: human approves the final diff, the evidence report and permanent deletion of the quarantine; verify the approval is recorded — approved by human (2026-12-06), quarantine deletion approved
- [x] 7.3 Delete `.scratch/changes/align-workspace-with-agents-policy/`; verify the path no longer exists — deleted (included quarantine)
- [ ] 7.4 Archive the change with the OpenSpec archive command; verify `openspec list` no longer shows it as active

## Workflow follow-up

- The human commits after each phase; the agent never commits or stages.
- EGM bootstrap and drift report are human-run; the agent reviews their output and stops at the gates.
- Follow-up changes (spec backfill, ADR migration, `.hypothesis` redirect) are created one at a time through the propose flow after G4.

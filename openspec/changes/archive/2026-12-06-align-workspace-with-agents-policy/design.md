# Design

## Context

See `proposal.md` for motivation. This change is structural: it moves documents and tool output to the locations `AGENTS.md` names, and adds the hygiene check. No production module changes, so no spec delta is written (`.openspec.yaml` sets `skip_specs: true`).

Constraints that shape the approach:

- The working tree must stay reviewable: nothing is moved or deleted before gate G1 approves the disposition list.
- Tracked files are removed from the working tree (git restores them); untracked and ignored files are quarantined under `.scratch/changes/align-workspace-with-agents-policy/quarantine/` until gate G4.
- The repository is a single Python project (`src/`, `tests/`, `scripts/`) plus a Vite frontend (`web/`) and country packs (`packs/`).

## Goals / Non-Goals

**Goals:**

- One OpenSpec change records the alignment; the audit is reviewable before anything moves.
- Root, `openspec/`, `docs/` and tool output match `AGENTS.md` sections 2, 3 and 5.
- `scripts/check_workspace.py` runs as a Tier 2 guardrail with an allowlist the human approved at G1.

**Non-Goals:**

- No behavior change and no backfilled specs.
- No EGM bootstrap or drift report; the human runs those in phases 4 and 5.
- No new top-level directory is invented to resolve doubt.

## Decisions

- **Change metadata over an invented spec.** The schema allows `skip_specs: true`; this change alters tooling and structure, not system behavior, so the marker is set rather than writing a requirement that does not exist.
- **Audit before action.** Phase 2 is read-only and ends at G1; phase 3 executes only the approved rows of the disposition table. This keeps an irreversible deletion behind a written human decision.
- **Quarantine, not delete, for untracked material.** Anything not tracked by git moves into `.scratch/changes/align-workspace-with-agents-policy/quarantine/` and stays until G4, so a mistaken classification is recoverable.
- **Smallest tool-config edit.** Python tools are pointed at `.scratch/` through their own settings (`pytest` `cache_dir`/`--basetemp`, coverage paths, mypy `cache_dir`, ruff `cache-dir`) instead of a wrapper script.
- **Hygiene script copied, allowlist set at G1.** `check_workspace.py` is copied to `scripts/`; its three constants are edited only after the human approves the allowlist, and it is wired into the local Tier 2 command (CI only with approval).

## Allowed top-level entries (G1 approved)

Final `ALLOWED_TOP_LEVEL_DIRS` in `scripts/check_workspace.py`:

- Policy/harness: `.git`, `.scratch`, `openspec`, `.opencode`, `.hermes`, `.agents`, `.claude`, `.github`, `.vscode`, `.idea`
- Python ecosystem (gitignored): `.venv`, `venv`, `__pycache__`, `.hypothesis`
- Project: `src`, `tests`, `docs`, `scripts`, `packs`, `web`, `data`
- Temporary exception: `tasks` — remove when the follow-up retires the `tasks/` ledger and decides the gate-claim source (do not add new items to `todo.md`).

Tolerated (warning only): `.tox`, `.nox`. Redirected caches (`.pytest_cache`, `.mypy_cache`, `.ruff_cache`) removed from tolerated after config redirect to `.scratch/cache/`.

`ALLOWED_ROOT_MARKDOWN`: default set plus temporary exceptions `spec.md`, `capability-map.md` (remove after spec-backfill change archived). `HANDOFF.md` and `IDEA.md` deleted (G1 / explicit request). `docs/adrs/` stays under `docs/` as the ADR home (explicit human request only).

## Migration map (G1 approved / executed in Phase 3)

| Old location | New location | Decision / status |
|---|---|---|
| `tasks/plan-full-green-2026-11-19.md`, `tasks/retro-2026-11-10.md`, `tasks/retro-2026-11-19.md` | removed from worktree (tracked, unstaged deletion) | DONE (no refs found). |
| `tasks/todo.md`, `tasks/plan.md`, `tasks/plan-gate-trust-2026-11-19.md` | keep in `tasks/` | TEMPORARY EXCEPTION. `plan-gate-trust` kept because `scripts/gate.py` and `scripts/check_gate_claims.py`/docs reference it; no gate tooling/docs refs edited. |
| `SPEC.md` | keep at root | TEMPORARY EXCEPTION until spec-backfill change archived. |
| `CAPABILITY-MAP.md` | keep at root | TEMPORARY EXCEPTION until spec-backfill change archived (not generated/stale). |
| `HANDOFF.md` | removed from worktree (tracked, unstaged deletion) | DONE after confirming gate-citation rule is documented in `CHANGELOG.md` and enforced by `scripts/check_gate_claims.py`/`scripts/gate.py`. |
| `IDEA.md` | removed from worktree (tracked, unstaged deletion) | DONE (user requested deletion; Hermes-only/optional). |
| `debug.log` (tracked) | removed from worktree (unstaged deletion) | DONE; scanned, no secrets. |
| `probe_engine.db` (ignored) | `.scratch/changes/align-workspace-with-agents-policy/quarantine/` | DONE. |
| `data/test.db`, `data/test.db-journal` (ignored) | `.scratch/changes/align-workspace-with-agents-policy/quarantine/` | DONE (user confirmed no process held them). |
| `.coverage`, `coverage.json` (ignored root) | deleted | DONE (regenerated). Coverage data file redirected to `.scratch/.coverage`. |
| `docs/` and `docs/adrs/` | stays | KEEP. `docs/adrs/` is ADR home (explicit human request only). |
| `.agents/`, `.hermes/`, `openspec/` | stays | KEEP (user to commit baseline). |

## Risks / Trade-offs

- [A document classified obsolete is still needed] → it is quarantined, not deleted, until G4; the human can restore it.
- [A tool ignores its configured output directory] → each tool is re-run after the config edit in phase 3 and its actual output path is checked against the baseline.
- [Allowlist too narrow blocks a legitimate folder] → G1 sets it; a missing entry is a one-line change, not a structural move.
- [`.hypothesis` keeps writing to the root] → tolerated as a warning for now, recorded as a follow-up.

## Baselines (Phase 2, 2026-12-06, `a8aa3a1`)

| Command | Exit | Result |
|---|---:|---|
| `uv run ruff format --check src tests scripts` | 0 | 319 files already formatted |
| `uv run ruff check src tests scripts` | 0 | All checks passed |
| `uv run mypy src scripts` | 0 | Success: no issues found in 164 source files |
| `uv run python scripts/gate.py --full` | 0 | GREEN, 2696 passed in 345.52s; record `.scratch/gate-records/20261206T120548Z.json` (same commit, earlier this session; not re-run during audit) |
| `openspec validate --all` | 0 | 1 passed, 0 failed (`align-workspace-with-agents-policy`) |

## Exceptions and removal conditions (G1)

| Exception | Condition to remove |
|---|---|
| `SPEC.md`, `CAPABILITY-MAP.md` in root allowlist/AGENTS | Remove after spec-backfill change is archived; then delete files. |
| `IDEA.md` | Deleted by explicit user request (no proposal follow-up). |
| `tasks/` dir + `tasks/todo.md`, `tasks/plan.md`, `tasks/plan-gate-trust-2026-11-19.md` | Retire via follow-up OpenSpec change that decides whether OpenSpec `tasks.md` replaces `todo.md` as gate-claim source. Until then do not add new items to `todo.md`. |
| `docs/adrs/` | Permanent exception (ADR home, explicit human request only). |

## Follow-ups (full list, approved with changes 2026-12-06)

Authoritative copy (working copy: `.scratch/changes/_pending/follow-ups-plan.md`).

1. **`backfill-specs` (first, required).** Batches of at most 2-3 capabilities, ordered by upcoming work. First batch design.md classifies each `SPEC.md` section as `requirement`/`design`/`drop` with a coverage checklist. Retire `SPEC.md` and `CAPABILITY-MAP.md` only when every section is mapped or dropped. Verify each requirement against code or tests; list untested scenarios in `tasks.md`. After batch 1 is archived, human may authorize an EGM drift trial on that capability. Remove SPEC/CAPABILITY-MAP exceptions from `AGENTS.md` and `scripts/check_workspace.py` in the same change that deletes those root files.
2. **`retire-tasks-ledger` (second, required).** Do not edit ADRs (`docs/adrs/ADR-009`, `ADR-011`, `ADR-012` refs remain). Default design: `CHANGELOG.md` becomes the single claim source; prove checker with old-vs-new verdicts on same state before switching. Known refs to handle: `scripts/check_gate_claims.py`, `scripts/gate.py`, `README.md` (ADRs unchanged). Far-future open items go to issue tracker; only near-term ones become OpenSpec changes. Interim: each follow-up completion gets a `CHANGELOG.md` entry naming the run/artifact. Remove `tasks/` exception from `AGENTS.md` and `scripts/check_workspace.py` only when replacement is in place.
3. **`wire-workspace-check` (small, required).** `scripts/check_workspace.py --strict` is not run by `scripts/gate.py` or `.github/workflows/gates.yml` (confirmed). Propose a small change to wire it into Tier 2 gate/CI without changing gate semantics.
4. **`expand-source-contracts` (optional).** Only for directories in a backfill's scope; no full symbol lists. Source: `.scratch/reports/drift/2026-12-06_DRIFT_REPORT.md` (compact notes: normalization, packs, retrieval, providers, ai, domain, storage, evidence, gedcom, app, app/routes, gedcom/parse, gedcom/serialize).
5. **`debug-log-reappearance` (conditional).** Only if `debug.log` returns to repo root; identify launcher and redirect output/working dir.

**Confirmed (2026-12-06):** `IDEA.md` was deleted by explicit request and has no OpenSpec proposal. `scripts/gate.py` and CI do not run `check_workspace.py --strict`.

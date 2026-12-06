# OpenSpec Workspace Policy

This repository uses OpenSpec as the only planning, specification and design
workflow. Agents MUST follow the standard OpenSpec layout and MUST NOT create
alternative workflow or documentation locations unless explicitly asked.
MUST, MUST NOT and MAY are used as in RFC 2119.

> If this file contains a block managed by OpenSpec (marker comments), do not
> edit inside it. This policy lives outside it.

## 1. OpenSpec structure (unmodified)

```text
openspec/
├── config.yaml                    # schema, context, rules
├── specs/<capability>/spec.md     # current agreed behavior
└── changes/
    ├── <change-name>/             # one folder per active change
    │   ├── .openspec.yaml
    │   ├── proposal.md
    │   ├── design.md              # optional
    │   ├── tasks.md
    │   └── specs/<capability>/spec.md   # delta specs
    └── archive/YYYY-MM-DD-<change-name>/
```

Optional, managed by OpenSpec: `openspec/schemas/`. Legacy
`openspec/project.md`: leave it if present, never create it.

1. Agents MUST NOT add anything under `openspec/` beyond this structure. No
   scratch, memory or artifacts folders there.
2. Everything directly under `openspec/changes/` except `archive/` is an
   active change. Create changes only with the OpenSpec commands or skills of
   the harness (for example `/opsx-propose` in opencode, `/openspec-propose`
   in Hermes), never by hand. Names are kebab-case and verb-led (`add-sso`).
3. MUST NOT edit `openspec/changes/archive/`.
4. MUST NOT edit `openspec/specs/` directly for in-progress work. Write delta
   specs in the change. They merge on archive or sync.
5. Archive only with the OpenSpec archive command, and only after section 8,
   step 6.
6. Work that changes behavior, structure or public interfaces MUST have an
   OpenSpec change. Trivial edits (typos, formatting, comments) need none.
   If unsure, ask.
7. Mark a task in `tasks.md` done only with the evidence of section 8, step 6.

## 2. Where everything goes

| What | Where |
|---|---|
| Required behavior | Delta specs, merged into `openspec/specs/` |
| Why and what of a change | `proposal.md` |
| Design decisions | `design.md` of the change |
| Steps and progress | `tasks.md` |
| Project context and conventions | `context:` in `openspec/config.yaml` |
| Writing rules per artifact | `rules:` in `openspec/config.yaml` |
| Temp, scratch, working drafts, reports, test and tool output | `.scratch/` (section 3) |
| Shared tools for agents | Tools directory (section 4) |
| Code contracts per directory | `EGM.md` or `README.md` there (section 7) |

Anything not listed has no home: ask instead of inventing a location.

## 3. The `.scratch/` folder

`.scratch/` at the repository root is the only place for temporary files,
scratch work, working drafts, generated reports and tool output. It is
gitignored and never authoritative.

```text
.scratch/
├── tmp/                    # throwaway; emptied after every task
├── changes/_pending/       # working files before a change exists
├── changes/<change-name>/  # working files for one change (EGM drafts, reviews)
├── reports/drift/          # EGM drift reports
├── reports/test/           # test, coverage and E2E output
└── cache/                  # project-local tool caches
```

1. Write temp files, experiments, logs, drafts and tool output under
   `.scratch/`, in the fitting subfolder.
2. MUST NOT create any other new top-level directory. Existing project
   directories are unaffected. Ecosystem directories (`node_modules/`,
   `.venv/`, and so on) are allowed in place and MUST be gitignored.
3. MUST NOT write temp or generated files to `/tmp`, the drive root, the user
   profile, `AppData`, `~` or any absolute path outside the repository. The
   exceptions are section 4, rule 8, and harness state (section 6, rule 3).
4. Run commands from the repository root. If another working directory is
   needed, confirm it first so relative paths cannot resolve elsewhere.
5. For tools that need temp space, set `TEMP`, `TMP` and `TMPDIR` to the
   absolute path of `.scratch/tmp` for that command. Point reports and caches
   of test runners, linters, coverage and browser automation at
   `.scratch/reports/` or `.scratch/cache/` (for example pytest `--basetemp`
   and `-o cache_dir=`, Playwright `outputDir`).
6. Use the platform's native means to create folders, not shell-specific
   commands.
7. Use `.scratch/changes/<change-name>/` for the change the task belongs to.
   If it is unclear which change, ask.
8. Before archiving, anything worth keeping MUST already be in the change's
   OpenSpec artifacts. Then delete `.scratch/changes/<change-name>/`.

## 4. Shared tools directory

The tools directory is `D:\Code\Tools` (in WSL: `/mnt/d/Code/Tools`). It is
outside every repository. Repositories live in `D:\Code\<project>`.

1. Install tools the agent needs under `<tools>/<tool-name>/`.
2. Prefer portable or archive installs, or installer options that set the
   install location. If a tool can only install globally or into the user
   profile, ask first.
3. Shared tool caches go in `<tools>/cache/<tool-name>/` via the tool's own
   cache setting.
4. MUST NOT install tools into a repository, the drive root, the user profile
   or `AppData`. Project dependencies in the project's manifests and
   lockfiles are not tools and stay with the project.
5. MUST NOT put project documents in the tools directory or modify any other
   repository under `D:\Code\`.
6. Record every install in `<tools>/MANIFEST.md` (name, version, date, why).
7. If the tools directory does not exist (another machine, CI), ask.
8. Tools that need working files outside the repository (for example
   `egm-bootstrap` workers) use `<tools>/scratch/<project>/<tool>/`. Delete
   the contents when the run ends.

## 5. No parallel documentation

OpenSpec is the only home for plans, requirements, designs, tasks and
decisions. MUST NOT create plans, designs, notes, ADRs, TODO lists, drafts or
reports as files outside the locations in section 2, including the repository
root and `docs/`. Do not create `docs/designs/` or a `SITEMAP.md`.

**Temporary exceptions (each has a removal condition; remove the entry when met):**
- `SPEC.md`, `CAPABILITY-MAP.md` — keep at root until the spec-backfill change is archived; then delete.
- `tasks/todo.md`, `tasks/plan.md`, `tasks/plan-gate-trust-2026-11-19.md` — legacy ledger; do not add new items. Retire via a follow-up OpenSpec change that decides the gate-claim source.
- `docs/adrs/` — home for architecture decision records, created only on explicit human request. Change-level decisions stay in the change `design.md`.

The same exceptions are allowlisted in `scripts/check_workspace.py`; when an exception is removed, remove it in both places together.

On explicit request only: the project's own `README.md`, an already existing
docs folder, and the directory contracts of section 7.

## 6. Harnesses and subagents

This policy applies in opencode and Hermes Agent, and to every subagent.

1. Start the harness from the repository root. Hermes loads one project
   context file from the working directory only.
2. Subagents may not receive this file. When delegating, put the location
   rules of sections 3 and 4 in the task prompt. Subagents return results as
   text unless told to write a file at a given path.
3. Harness state (`~/.hermes/`, `~/.config/opencode/`, their memory and skill
   stores) belongs to the harness. Never store project files there.
4. Keep this file under 17,000 characters. Hermes truncates project context
   above 20,000 and drops the middle.
5. Hermes prefers `.hermes.md` and `AGENTS.override.md` over this file. Do not
   create them.

## 7. EGM and OpenSpec

EGM skills run only with explicit human authorization. The human's message
names the skill and the target (for example "run egm-bootstrap on `src/foo`").
Authorization covers that one run: not other subtrees, and not follow-up
skills the run offers. Agents MUST NOT start EGM skills on their own
initiative, chain or schedule them, or answer the skill's own approval
questions (for example more than 15 directories): pass those to the human.
The harness asks before loading `egm-*` skills (opencode) or uses manual
activation (Hermes `hermes-egm`).

EGM writes to the working directory or "the harness's artifact directory" and
finalizes into `docs/designs/`. This policy is that artifact directory. The
defaults below are those of Google's EGM; `hermes-egm` may differ, and the
required locations apply either way.

| Skill | Writes | Default | Required location |
|---|---|---|---|
| `egm-brainstorm` | `concepts_brief.md` | Root | `.scratch/changes/<change>/` or `_pending/` |
| `egm-draft` | `design_draft.md` | Root | `.scratch/changes/<change>/` |
| `egm-draft` | Final design | `docs/designs/<FEATURE>.md` | `openspec/changes/<change>/design.md` |
| `egm-review`, `egm-resolve` | Review reports | Root | `.scratch/changes/<change>/` |
| `egm-drift-report` | `{YYYY-MM-DD}_DRIFT_REPORT.md` | Root | `.scratch/reports/drift/` |
| `egm-bootstrap` | `EGM.md` or `README.md` | Each source dir | Same |
| `egm-bootstrap` | Worker logs | Outside the repo | `<tools>/scratch/<project>/egm-bootstrap/` |

1. When a skill asks where to save, give the explicit path from the table.
   Give the explicit path of `concepts_brief.md` as context file.
2. MUST NOT use "Publish as RFC" (writes to `docs/designs/` and a sitemap).
   To turn a brief into a proposal, write `proposal.md` through the OpenSpec
   propose flow.
3. After every EGM run, check that nothing landed in the root or `docs/`.
   Move or delete strays.

Workflow:

- Ideate: `explore` and `egm-brainstorm`. The brief stays in `.scratch/`.
- Capture: create the change, then `proposal.md` (short why and what).
- Design: `egm-draft`, finalized as the change's `design.md`. Requirements go
  in delta specs, not in the design.
- Review: `egm-review` and `egm-resolve` on `design.md`. Reports stay in
  `.scratch/`.
- Plan: derive `tasks.md` from the design's "Detailed Implementation". Track
  progress only in `tasks.md`.
- Build and finish: `apply`, then `archive` after section 8, step 6.
- Check: `egm-drift-report` after archive or on demand.
- Map: `egm-bootstrap`.

**Bootstrap** writes contract files (interface, invariants, side effects).
1. Use a named subtree, not the repository root, unless asked.
2. If the subtree has any `README.md`, use `target_filename=EGM.md` so human
   READMEs stay untouched. If the skill has no such option, ask first.
3. Pass the skill's approval questions (for example more than 15
   directories) to the human.
4. Run on a clean working tree. Show the diff. The human commits.
5. Contracts describe code and MUST NOT hold requirements.

**Drift** is read-only and compares documents to code.
1. Targets: one directory at a time under `openspec/specs/`, contract
   directories, and an existing `docs/designs/`. Not active changes: an
   unimplemented design reads as entirely missing.
2. Findings are inputs. Code wrong: fix through a normal change. Spec wrong:
   change it through an OpenSpec change, never by editing `openspec/specs/`.
   Contract or README wrong: edit it directly.

## 8. Testing, CI and verification

Fast feedback while developing, evidence before any claim of success. Use the
project's existing runner, linter and type checker. Ask before adding tools.

**Step 1. Read first.** Inspect the existing code, tests, fixtures and runner
around the target. Decide what proves the change: a test file, a function or
an end-to-end flow. Each `#### Scenario` in a delta spec MUST map to a test,
or `tasks.md` states why not. For bugs, reproduce first with the smallest
command and read the full error before touching code.

**Step 2. Inner loop (seconds).**
1. Make the minimal diff that fixes the root cause or adds the behavior.
2. Run only the targeted tests for the module. No slow full suite per edit.
3. Test public behavior and edge cases, not brittle internals. Do not delete
   working code because it predates its test. Do not break code on purpose.
4. Fix failures at the root. MUST NOT weaken assertions, skip tests, mock
   away the bug or raise timeouts blindly.

**Step 3. Fast static checks (before closing a task).**
1. Run the linter, formatter and type checker.
2. Run the fast guardrails: contract checks, import rules, `openspec validate`
   and the workspace hygiene check (`python scripts/check_workspace.py`).
3. Audit `git status` and `git diff`: no debug logs, temp files or
   unintended edits, and consistent line endings and formatting.

**Step 4. Broader regression (once, at the end).**
1. Run the full offline suite once after all edits, in parallel if supported.
2. Run E2E, browser or integration checks once per fix chain or milestone,
   only when UI or integration paths changed. Use clean isolated state under
   `.scratch/tmp/`. Output goes to `.scratch/reports/test/`.
3. Ask before anything that costs money, uses real credentials or calls live
   external services.

**Step 5. Tiered gates.**

| Tier | When | Checks | Target |
|---|---|---|---|
| 1 | Every edit | Targeted tests, syntax and type check | 1 to 10 s |
| 2 | Before closing a task, every PR push | Lint, types, full offline suite, guardrail scripts, `openspec validate` | 15 s to 2 min |
| 3 | Pre-merge, nightly, milestone | Full E2E, browser flows, live lanes, packaging | Minutes+ |

Run locally what CI runs, non-interactive, with `CI` set the way the shell
expects. MUST NOT use `--no-verify`, disable a failing check or inflate a
timeout without measuring the baseline. Order CI steps from cheapest to
slowest.

**Step 6. Sign-off.** MUST NOT call work fixed, passing or ready from reading
code alone.
1. Re-run the proving commands after the final edit. A later edit voids the
   run.
2. Report per command: the exact command, exit code, and pass and fail counts.
3. State what was verified and what was not run.
4. Before `archive`, Tier 2 MUST have passed after the last edit and the
   report MUST be given to the human. Evidence goes in the reply or PR
   description, not in a new file.

## 9. Cleanup

Before finishing a task, MUST:
1. Empty `.scratch/tmp/` and `<tools>/scratch/<project>/`.
2. Remove abandoned experiments and files no longer needed.
3. Check `git status --ignored`: nothing outside section 2, no EGM output in
   the root.
4. NOT commit `.scratch/` and NOT force-add ignored files.

## 10. Source of truth

| Rank | Source | Answers |
|---|---|---|
| 1 | Production code | What the system does |
| 2 | `openspec/specs/` | What it is agreed to do |
| 3 | Active change artifacts, delta specs | What is proposed, not authoritative until merged |
| 4 | `config.yaml`, contracts, READMEs, other docs | Context only, never behavior |
| 5 | EGM, test and other reports | Findings until resolved through a change |
| 6 | `.scratch/` | Nothing |

On a change, its delta specs override `openspec/specs/` for the capabilities
they touch. If code and specs disagree, do not silently pick one or silently
fix the other: report it and propose a change, or ask.

## 11. Required `.gitignore` entries

```gitignore
.scratch/
/concepts_brief.md
/discussion_summary.md
/design_draft.md
/consolidated_review_report.md
/goldfish_review_report.md
/*_DRIFT_REPORT.md
```

The last six are a safety net for stray EGM output. `egm-bootstrap` skips
ignored paths.

## 12. If unsure

1. Temporary or generated file: `.scratch/`.
2. Tool to install: ask, or use the tools directory.
3. Document: OpenSpec, or ask.
4. Cost, credentials or live services: ask.
5. Never create a new directory to resolve doubt.

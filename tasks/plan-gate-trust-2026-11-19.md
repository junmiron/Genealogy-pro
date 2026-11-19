# Implementation plan: make gate claims checkable (retro findings 1–3)

**Date:** 2026-11-19 · **Status: awaiting owner approval — no code has been written for this plan.**
**Trigger:** `tasks/retro-2026-11-19.md` §4. Replanning was forced by a measurement I got wrong the first time; that correction is Phase 0.

---

## Overview

The retrospective named three "headline findings". Re-deriving each from the artifacts before planning produced a split verdict:

| Finding | Verdict after re-measurement | Evidence |
|---|---|---|
| 1. M3's closing gate is claimed GREEN, no artifact says so | **True** | `grep 464.6s .scratch/` → no hit; `m3_gate_result.txt` (375.4s RED), `gate_output.log` (645.3s RED), `gate_m3_final.log` (505.0s RED) |
| 2. "`m2_acceptance.py` exited 0 while checking nothing" | **False — my error** | Binary hidden: `uv run python scripts/m2_acceptance.py; echo REAL_EXIT=$?` → **REAL_EXIT=2**. And `git log -S 'gpro = "genealogy_pro.app.cli:main"' -- pyproject.toml` → the entry exists in **every** commit since bootstrap `a5dc0ad`; `git show HEAD -- pyproject.toml` shows my commit added only a comment above it plus the `retrieval` extra |
| 3. "Search the archive" never worked (FormData excludes submit buttons) | **True, and already fixed** | `git show HEAD:web/src/views/research.tsx` lines 138–144 use `SubmitEvent.submitter`; `tests/e2e/test_browser_paths.py:192,203` clicks each `button[value=…]` |

The real, still-open defect hiding under the false one: all three acceptance runners hardcode a **Windows-only** path — `scripts/m1_acceptance.py:34`, `m2_acceptance.py:27`, `m4_acceptance.py:33` all read `ROOT / ".venv/Scripts/gpro.exe"`. On Linux (where CI runs) that file can never exist, so the acceptance tier of the gates has never run anywhere except this laptop.

## Architecture decisions

- **A claim about a gate run must point at a file, and that file must name the revision it tested.** The gate writes a machine-readable record; a checker re-reads the ledger against it. Trust moves from prose to artifacts.
- **A runner may not report success it did not earn.** Preconditions are printed before any item is counted, and `0 items verified` can never produce an OK. Loud failure is the requirement; exit codes are already right (2), the reporting is what must become unambiguous.
- **The shipped-binary path must run somewhere nobody forgets.** Acceptance gets a CI job; the heavy embedding model is the only reason it might be slow, and that reason is a decision, not a fact.
- **Interactive behaviour belongs to the browser tier.** A source-scan guard plus one generic Playwright rule ("every multi-button form changes the request per button") is cheaper than per-view e2e forever.

## Explicitly not doing (parked, with the evidence that would close them)

- **No coverage work.** The retro's 86 uncovered branches (retro action 2) stay a separate chain — mixing it here hides whether this plan actually fixed anything.
- **No LM Studio fixture** (retro action 6) — needs the server running on this machine; closes when `tests/fixtures/llm/lmstudio.json` replays.
- **No change to retrieval or planner behaviour**, and no new acceptance items for M4 features — this plan is about whether the gates can be trusted, not about what they check.
- **No history rewrite** unless the owner picks that option at Decision 1.

---

## Phase 0 — Correct the record (docs only)

### Task 0.1: Rewrite the false defect in the CHANGELOG
**Description:** The M4 "**Fixed.**" paragraph claims `pyproject.toml` declared no `[project.scripts]` and that both acceptance gates "exited with 'no gpro binary' instead of checking anything". Both halves are false: the entry has existed since bootstrap, and the runners exit **2**. The true events: this session's venv had no `gpro.exe` (stale environment), the runners failed loudly, and `uv sync --extra retrieval` created it as a side effect; my commit added the `retrieval` extra and a wrong comment.

**Acceptance criteria:**
- [ ] The paragraph names what my commit actually changed to `pyproject.toml` (the `retrieval` extra), with the diff hunk as the source.
- [ ] The false sentence is gone; a sentence states the misdiagnosis and how it happened (a piped exit code read as the verdict).
- [ ] The hardcoded Windows binary path is recorded as the real M4-adjacent fragility.

**Verification:**
- [ ] `grep -c "instead of checking anything" CHANGELOG.md` → 0
- [ ] `git show HEAD -- pyproject.toml | grep -c "^+.*project.scripts"` → 0 (the entry was context, not an addition)

**Dependencies:** none · **Files:** `CHANGELOG.md` · **Scope:** XS

### Task 0.2: Same correction in the M4 ledger block
**Description:** `tasks/todo.md` line ~563 says "Three defects M4 exposed outside M4, all fixed", including the false third. It becomes two defects plus one recorded misdiagnosis.

**Acceptance criteria:**
- [ ] Ledger and CHANGELOG tell the same story; the ledger cites `git log -S` output rather than my recollection.
- [ ] The M3 "Close record corrected" bullet is untouched (finding 1 stands).

**Verification:** `grep -c "no \[project.scripts\]" tasks/todo.md` → 0 · **Files:** `tasks/todo.md` · **Scope:** XS

### Task 0.3: Fix the retrospective's second headline card
**Description:** §4.2 and the "A gate that passes by checking nothing" finding are wrong. Replace with the verified version: a stale venv hid a shipped surface; the runners did fail loudly; my reading of a piped exit code produced the false claim — a first-class example of the retro's own lesson 2.

**Acceptance criteria:**
- [ ] The corrected card cites the two commands above and their output.
- [ ] "Stop" list gains: *reading an exit code through a pipe.*
- [ ] §8 "still unverified" gains: the cause of m1's FAIL line in the M3 logs (its detail was swallowed by a `StarletteDeprecationWarning`) — closed by Phase 1 records, not by guessing.

**Verification:** re-read the doc; every claim in it names a file or a command that still exists · **Files:** `tasks/retro-2026-11-19.md` · **Scope:** S

### Task 0.4: Correct memory and the M4 skill
**Description:** My persistent memory says the acceptance runners "exit 2 while claiming nothing was checked"; the M4 skill carries the same pitfall. Both must state: they exit 2 (loud), the fragility is the platform-hardcoded path.

**Verification:** the memory entry and `skill_view(genealogy-pro-m4-graphrag-retrieval)` both read the corrected sentence · **Files:** memory, skill · **Scope:** XS

**Checkpoint after Phase 0:** the three documents agree with `git show HEAD` and with a re-run measurement; nothing but prose changed.

---

## Phase 1 — Gate claims become checkable (finding 1's mechanism)

### Task 1.1: The gate writes a record naming what it tested
**Description:** `scripts/gate.py` today prints a verdict and leaves only `coverage.json` behind, so "GREEN at 464.6s" cannot be checked a week later. Every run appends a JSON record.

**Acceptance criteria:**
- [ ] `.scratch/gate-records/<utc>.json` holds: `revision` (`git rev-parse HEAD`), `argv`, `verdict`, `wall_seconds`, per-stage `{name, ok, detail_head}`, and the acceptance item counts.
- [ ] The last line of a gate run prints `record: <path>` so the ledger can cite something durable.
- [ ] Records are `.gitignore`d, retained, and never overwritten (one file per run).

**Verification:**
- [ ] `uv run python scripts/gate.py --slice retrieval --skip-static` then `python -c` reads the new JSON and prints `revision` equal to `git rev-parse HEAD`.
- [ ] A full closing run's record parses.

**Files:** `scripts/gate.py` · **Scope:** S

### Task 1.2: A checker that reads the ledger back against the artifacts
**Description:** `scripts/check_gate_claims.py` finds every gate citation in `tasks/todo.md` and `CHANGELOG.md` — a `.scratch/<file>` path, a `Ns — GREEN/RED` phrase, an `N/M items` count — and proves each one: file exists, the verdict string is inside it, the timing matches within 0.1s, and for records from Task 1.1 the cited run's `revision` equals the revision whose docs cite it.

**Acceptance criteria:**
- [ ] Missing artifact, verdict mismatch, timing mismatch, revision mismatch, and clean claim each produce exactly one line of output naming the file and the line number.
- [ ] An explicitly marked `unverified:` citation is reported as a warning, not a failure, so honest uncertainty stays legal.
- [ ] Exit 0 only when every citation checks out.

**Verification:**
- [ ] `uv run python scripts/check_gate_claims.py` on today's corrected docs → exit 0 (post-Phase-0).
- [ ] Re-inserting the old M3 sentence → exit non-zero naming that line.

**Files:** `scripts/check_gate_claims.py` · **Scope:** M · **Deps:** 1.1 for revision matching (the checker must run without records too)

### Task 1.3: Tests for the checker
**Description:** The checker becomes a gate stage, so its own logic needs driving — a parser that misreads a citation is a gate that lies in the other direction.

**Acceptance criteria:**
- [ ] Unit fixtures: a doc with a citation to a nonexistent file; a citation whose verdict disagrees; one with matching verdict but wrong timing; a clean one.
- [ ] One integration test asserting the **real** repo docs pass (this is the regression pin against future fabricated claims).

**Verification:** `uv run pytest tests/unit/scripts/test_gate_claims.py tests/integration/test_ledger_claims.py -q` · **Files:** 2 test files · **Scope:** M · **Deps:** 1.2

### Task 1.4: Make it a closing stage
**Description:** `gate.py --full` runs the checker last, so a milestone cannot be ticked `[x]` on a citation that doesn't exist.

**Acceptance criteria:**
- [ ] `--full` prints `OK claims (ledger + changelog)` or a FAIL naming each bad claim.
- [ ] A deliberately fabricated ledger line reddens `--full` end to end (then is reverted).

**Verification:** one full closing gate run, GREEN; one with a planted fake claim, RED naming it · **Files:** `scripts/gate.py` · **Scope:** XS · **Deps:** 1.1, 1.2, 1.3

**Checkpoint after Phase 1:** the M3-style situation is mechanically impossible to repeat — either a record exists with the tested revision, or the gate is RED and says which sentence is unsupported.

---

## Phase 2 — Preconditions printed before anything is counted (finding 2's real shape)

### Task 2.1: One preflight the runners share
**Description:** Replace three private `GPRO = ROOT / ".venv/Scripts/gpro.exe"` constants with a platform-aware resolver and a printed precondition block.

**Acceptance criteria:**
- [ ] Resolves `.venv/bin/gpro` on POSIX, `.venv/Scripts/gpro.exe` on Windows, honours `GPRO_BIN` for tests, and falls back to `shutil.which("gpro")`.
- [ ] Prints `binary:`, `web/dist:`, `fixture:`, `embedding model:` as present/absent **before** the first item runs.
- [ ] A shared tally where `verified == 0` cannot print an OK line; the word "nothing was checked" appears.

**Verification:** `uv run python scripts/m2_acceptance.py` with `GPRO_BIN` pointing at a nonexistent path → exit ≠ 0 and the phrase appears · **Files:** `scripts/acceptance_common.py` · **Scope:** M

### Task 2.2: Migrate m1, m2, m4 onto it
**Description:** Each runner keeps its items; only the precondition and reporting layers change. Verdicts must not move: m1 = 41, m2 = 22, m4 = 17 items on this machine.

**Acceptance criteria:**
- [ ] Item counts identical to today's run (`.scratch/m4accept.txt`, `g205.txt` as baseline).
- [ ] Per-item `SKIP (reason)` labels, no aggregate sentence like `0 skipped (no embedding model)`.

**Verification:** run all three; compare counts to `g205.txt` · **Files:** 3 · **Scope:** M · **Deps:** 2.1

### Task 2.3: Pin the exit semantics with tests
**Description:** The behaviour that fooled me must be unmissable: exit codes, and the shape of the summary line.

**Acceptance criteria:**
- [ ] Missing binary → non-zero exit, "nothing was checked", zero items counted.
- [ ] Present binary → exit 0 and at-or-above the item floor (41 / 22 / 17).
- [ ] The three runners' summary lines share one format.

**Verification:** `uv run pytest tests/integration/test_acceptance_preconditions.py -q` · **Files:** 1 test · **Scope:** M · **Deps:** 2.1, 2.2

### Task 2.4: Run acceptance in CI
**Description:** `.github/workflows/gates.yml` has `gate.py --full` and the Playwright job, but never the acceptance runners — which are the only checks that drive the installed binary. With the path resolver from 2.1 they can run on Linux.

**Acceptance criteria:**
- [ ] An `acceptance` job: `uv sync`, then the three runners, with the model-dependent items labelled SKIP.
- [ ] The job's name and the SKIP labels appear in the run log, so a green acceptance job can't mean "ran nothing" (Decision 3 sets how much is installed).

**Verification:** push, or `act`-style local run if available; otherwise the job is reviewed by hand and the check is marked as pending first push · **Files:** `.github/workflows/gates.yml` · **Scope:** S · **Deps:** 2.1, 2.2

**Checkpoint after Phase 2:** the acceptance tier runs where the team isn't looking, and a missing precondition says so in words instead of leaving a number that can be misread.

---

### Phase 2 additions — found while closing Phase 1 (owner decision required, like all of Phase 2)

- **2.5 Make the AI corridor independent of whichever model lane happens to be running.** The acceptance runner probes the real host, so `scripts/m1_acceptance.py`'s AI item FAILs — not skips — whenever a server answers `/v1/chat/completions` without vision: `40 of 41 acceptance items verified, 0 skipped (no model server), 0 blocked, 1 failed` (`.scratch/g209.txt`). Hermes' own session runs on that lane, so "stop the server before the gate" is not a fix. *Done when:* the runner's AI corridor points at an in-process stub on a private port (the backend suite's own approach) or the item names the lane it verified against, and the item's status is explainable from the run record alone.
- **2.6 Decide the SPEC §13 traversal budget's measurement basis.** `.scratch/perf_p95_probe.txt`: 6 isolated runs, 5 passed, 1 failed at 406.67 ms against a 400 ms p95 bar; the failing run was the slowest wall-clock run (152.63 s against 50.7–74.9 s). *Done when:* either a warmed probe holds the 400 ms bar over 10 isolated runs with the numbers on disk, or the budget is restated with the machine profile it was measured on. Widening the bar inside a milestone close is off the table.

## Phase 3 — The browser tier owns interactive truth (finding 3's prevention)

### Task 3.1: One Playwright rule for multi-button forms
**Description:** Finding 3 survived 11 unit tests because a form handler only fires in a real browser. Encode the general rule instead of the instance: for every form with more than one submit button, each button must produce a different request.

**Acceptance criteria:**
- [ ] The test discovers the forms (no hand-maintained list), clicks each submit button, and asserts the request the app makes (or the decision class rendered) differs per button.
- [ ] It covers research, archive discovery and identity review — the three views that shipped in M3/M4.

**Verification:** `uv run pytest tests/e2e -q` passes; and reverting the submitter fix in a scratch copy makes it fail (then restored) · **Files:** `tests/e2e/test_browser_paths.py` or a new e2e module · **Scope:** M

### Task 3.2: A source-scan guard in the frontend suite
**Description:** Cheap belt to 3.1's braces: a vitest test that reads `web/src/views/*.tsx` and fails on `new FormData(` used to read an action from a form with multiple submit buttons, pointing at the `submitter` idiom.

**Acceptance criteria:**
- [ ] Fails when the bad idiom is reintroduced; passes on the current tree.
- [ ] Runs inside `npm run test -- --run`, so `gate.py --frontend` covers it with no new wiring.

**Verification:** `cd web && npm run test -- --run` · **Files:** 1 test in `web/src/` · **Scope:** S

**Checkpoint after Phase 3:** a button that does nothing is caught either in Chromium or at lint time — not after a milestone is closed.

---

## Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| The claim checker throws false positives on prose it mis-parses and becomes noise people route around | High — a noisy gate gets disabled | Only the two ledger files are scanned; every failure names the file, line and reason; `unverified:` is legal and grey |
| Phase 1 lands before Phase 0, so the checker reddens the gate on the false sentences still in the docs | Medium — confusing first run | Phase 0 is first, by dependency order |
| Phase 2 changes a runner's item count by accident and silently weakens acceptance | High — the tier we are trusting must not regress | Task 2.2 pins 41 / 22 / 17 against the `g205.txt` baseline; Task 2.3 asserts floors |
| CI gets the heavy embedding model and the job crawls | Medium | Decision 3; the default is SKIP for model items with the count printed |
| The e2e form discovery picks up forms with no handlers and passes vacuously | Medium | 3.1 asserts *differing* requests per button, not the presence of a handler |

## Phase 1 — what shipped, 2026-11-19

Three pieces, each with the deviation from this plan written where the deviation is.

**1.1 — the run record.** `scripts/gate.py` now writes `.scratch/gate-records/<utc>Z.json` on every
run, GREEN or RED: `revision`, `branch`, `dirty`, `argv`, `seconds`, a per-stage verdict list built
inside `report()` (so a stage that never ran cannot appear as passed), and `counts` — the acceptance
tallies read back from each runner's own summary line, the backend test count from the pytest
summary, and the branch/line totals from `coverage.json` **only if that file is newer than this run
started**, because a `--slice` run collects no coverage and must not adopt the tier numbers of some
earlier full run. It prints `record: <path>`.

**1.2 — the checker.** `scripts/check_gate_claims.py`. A verdict word plus a wall time must cite an
artifact that exists and whose own verdict line agrees on both. An acceptance tally must appear in
the cited artifact. A record must name a revision HEAD descends from (`git merge-base
--is-ancestor`), which is what catches the stale-citation shape: a GREEN sentence about a tree this
checkout is not built on. Records are judged too — each is read as its own `565.8s — GREEN` line.

**1.3 — tests.** `tests/unit/test_gate_claim_checker.py`, 20 tests, one of which asserts the real
`tasks/todo.md` and `CHANGELOG.md` pass today, and one that pins the citation grammar itself. That
last one is not decoration: while building this the regex stopped matching `.scratch/g1.txt`, and
every test that should have failed passed silently. A checker whose regex matches nothing is a gate
that checks zero claims — the same failure mode as a `--slice` that names no file.

**1.4 — wired in.** `gate.py` runs the checker as its last stage; `--skip-claims` exists for the one
honest case (a run whose purpose is to be the proof of a doc fix that has not landed yet).
Demonstrated on a planted line — `Closing gate \`.scratch/g205.txt\`: 999.9s — GREEN. 41/41 (m1), 99
of 99 items verified.` — which the checker rejected as two unsupported claims (exit 1) while
accepting the real `41/41` inside the same sentence.

### Where the plan's letter was wrong, and why

- **Numeric detail warns; it does not fail.** The plan implied every figure in the ledger would be
  checked. The pre-record logs never printed `2480 backend tests` or `2542/2542 branches`, so a hard
  rule would have reddened the gate over statements that are true but unconfirmable, and the noise
  would have taught everyone to ignore the stage. Ten such lines are reported as warnings today, and
  the record's `counts` is what clears them for every run from now on.
- **`unverified:` waives a figure, not a line.** The plan treated it as a line-level escape. A
  correction bullet legitimately holds both the false figure (quoted to be retracted) and three true
  ones on a single line; waiving the line would have thrown away the true checks. The marker waives
  the one number it follows, within 80 characters, and the summary counts the waivers.
- **A run cannot cite itself.** As the last stage, the checker reads the ledger before this run's log
  has its verdict line and before its record is written. So the ledger cites the previous completed
  run, and each run validates the citation that preceded it. Write the close line after the run
  finishes, or the gate goes RED on its own in-flight artifact.
- **Why the old logs never had a test count.** `pyproject.toml`'s `addopts` already carries `-q`, and
  every `gate.py` pytest call passed a second one: two `-q` puts pytest at quiet level 2, which
  prints no `N passed` line at all. That is the whole reason the ledger's test counts were prose
  invented from memory rather than numbers copied from a log. `gate.py` no longer adds its own `-q`,
  and the record keys the count by stage — `backend_tests_passed` for the full suite,
  `tests_passed_<slice>` for a slice — so a slice record can never be quoted as the suite's size.

## Decisions taken — owner, 2026-11-19


1. **Commit correction:** follow-up commit naming the correction. `8d76dea` is left as history; its message keeps the false sentence so the error stays visible next to its retraction.
2. **Unverifiable gate citation:** **fails the closing gate.** Task 1.4 is therefore mandatory, not optional, and `unverified:` citations are the only legal escape hatch.
3. **CI acceptance profile:** offline profile, model-dependent items labelled `SKIP`. No 2 GB embedding model install; the CI job must print the verified count, not just a green tick.
4. **Binary resolution:** platform-aware resolver (`.venv/bin/gpro` / `.venv/Scripts/gpro.exe`) with a `GPRO_BIN` override and a `shutil.which("gpro")` fallback.
5. **Approval scope:** **Phase 0 executed now; Phases 1-3 not approved.** Phase 1 begins only on a new instruction.

## Decisions for the owner (each answerable in one word)

1. **The false sentence is inside an already-made commit** (`8d76dea`, local repo, no remote configured). Follow-up commit that names the correction (recommended — history stays auditable and the wrong claim stays visible as a lesson) vs amend that commit's message.
2. **A ledger claim with no artifact: fail or warn?** Fail the closing gate (recommended) vs warn.
3. **CI acceptance profile:** offline profile with model items labelled SKIP (recommended) vs install the CPU embedding model (~2 GB, slower, real vector coverage) vs keep acceptance laptop-only.
4. **How acceptance finds the binary:** platform-aware resolver + `GPRO_BIN` override + `which()` fallback (recommended) vs require `gpro` on `PATH`.
5. **Scope of approval now:** Phase 0 docs only (recommended first step) vs Phases 0+1 vs everything.

## Verification of the plan itself

- [x] Every task has acceptance criteria and a verification command.
- [x] Dependency order: 0 → 1 → 2 → 3, with 1.4 after 1.1–1.3 and 2.4 after 2.1–2.2.
- [x] No task exceeds ~5 files.
- [x] Checkpoints after each phase.
- [x] No pre-existing plan overwritten: `tasks/todo.md` is this project's ledger and gets a dated, additive block; nothing unchecked was removed.
- [ ] Owner has approved — **not yet**.

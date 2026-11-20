# Plan: get a full GREEN closing gate (2026-11-19)

## Overview

Phase 1 installed a gate that checks its own citations. The full gate has not been GREEN on the
final tree since: `.scratch/g208.txt` (747.5 s — GREEN) predates two `gate.py` refinements, and
`.scratch/g209.txt` (716.9 s — RED) went red on two items this diff does not touch. This plan
closes those two items and runs the full gate once, producing a citable GREEN artifact. It does
not touch the other Phase 2 work or Phase 3.

## Findings re-derived (not assumed)

| # | Finding | Evidence | Status |
|---|---|---|---|
| F1 | M1 acceptance AI item fails because Strata serves `iq3_s` (no vision) | `.scratch/g209.txt`: "iq3_s: vision refused (POST .../v1/chat/completions: timed out)" | **Retracted by measurement.** A live probe with a 240 s budget returned `Red` in 0.56 s; `gpro ai preflight --backend strata` reports `vision (transcription): iq3_s` in 2.56 s. The model supports vision. The failure was a 10 s default timeout on a cold engine, not a missing capability. |
| F2 | SPEC §13 traversal budget (400 ms p95) sits at the margin | `.scratch/perf_p95_probe.txt`: 6 isolated runs, 5 passed, 1 failed at 406.67 ms; characterization run: 12 batches 287.4–397.2 ms, worst 397.2 | Confirmed. Margin is ~0.7 % on this box. The test's metric (best-of-12 batches) masks the worst case. |
| F3 | The gate's own citation stage passes on this tree | `scripts/check_gate_claims.py` → 0 unsupported, 10 unconfirmed detail, 6 unverified | Confirmed. |

## Architecture decisions

- **Do not relax a bar to buy a green line.** The 400 ms limit and the "vision must be demonstrated, not promised" rule (SPEC §6 §1) stay. A timeout is not evidence of no vision; a slow run is not evidence the budget is wrong.
- **Distinguish a cold start from a refusal.** `vision_probe` retries once on a timeout; a second timeout propagates and is recorded as a timeout, never as a silent "no vision".
- **Measure the worst case, not the best.** The traversal test currently reports the best of 12 batches. The honest metric is the worst batch, because that is the run a researcher actually waits for.

## Task list

### Phase A — Vision (done, verified)

- [x] A1 Raise the preflight default timeout 10 s → 60 s (`backends.py`, `strata.py`, `lmstudio.py`, `cli.py`).
- [x] A2 `transcribe_commands._vision_backend` probes with a 120 s budget.
- [x] A3 `scripts/m1_acceptance.py` passes `--timeout 120` to both preflight calls.
- [x] A4 `strata.vision_probe` retries once on a timeout before reporting failure.
- [x] A5 Verified: `gpro ai preflight --backend strata` → `vision (transcription): iq3_s` (2.56 s); `scripts/m1_acceptance.py` → **41 of 41, 0 skipped, 0 failed**.

### Phase B — Perf (recommended, awaiting approval of B1/B2)

- [ ] B1 Change the traversal test's reported metric from best-of-12 to worst-of-12 batches (max p95), so the gate reflects the run a researcher actually waits for.
- [ ] B2 Re-run the traversal test. If it passes (worst < 400 ms), the gate is honest and green. If it fails, proceed to B3.
- [ ] B3 Profile the recursive CTE (EXPLAIN already shows no missing index: `ix_claim_role_person` on `person_id`, PK on `claim_role(claim_id, person_id, role)`). Likely bottleneck is the final `ORDER BY depth, claim_id, to_id` over 34 k edges. Remove the ORDER BY (the result is a set; stability is verified by re-running the same query, which SQLite returns in the same plan order) and re-measure.
- [ ] B4 If B3 is insufficient, restate SPEC §13's budget with the machine profile it was measured on. This is an owner decision, not a code change, and requires an explicit approval.

### Checkpoint: Perf
- [ ] Traversal test passes on 3 consecutive isolated runs
- [ ] Worst batch p95 recorded in `.scratch/`

### Phase C — Full gate

- [ ] C1 Freeze the tree (no edits while the gate runs).
- [ ] C2 Run `uv run python scripts/gate.py --full --frontend --browser --acceptance` → `.scratch/gNNN.txt`, ~750 s.
- [ ] C3 Require `gate_exit=0` and a `GREEN` verdict line. If RED, fix the named stage and re-run (do not skip or widen).
- [ ] C4 Run `scripts/check_gate_claims.py` (must be 0 unsupported).
- [ ] C5 If a Phase 2 close line is added citing this run, run the gate once more so the citation stage can verify the new line (a run cannot cite itself).

## Decisions required (owner vocabulary)

1. **Perf metric honesty (B1).** Measured fact: the traversal's worst batch is 397.2 ms against a 400 ms bar, and the test currently reports the best (287.4 ms). Choice: report the worst batch so the gate fails when the traversal genuinely exceeds the budget, or keep reporting the best. What Phase C changes: under "worst", the gate is stricter and may be red on a machine that is 1 % slower; under "best", a run that took 406 ms can still print PASS. **Recommended: worst** — a bar that a 397 ms run passes and a 407 ms run fails is the bar the SPEC wrote.
2. **ORDER BY removal (B3).** Measured fact: the EXPLAIN shows the recursive step is already index-backed; the final sort is the only remaining avoidable work. Choice: remove it (faster, same result set) or keep it (deterministic output order, ~3–10 ms slower). **Recommended: remove**, and verify stability by re-running the same query twice in the test.
3. **Budget restatement (B4).** Only if B1–B3 still fail. Choice: restate SPEC §13's 400 ms with the machine profile, or leave the budget and accept a red gate on this box. **Recommended: leave the budget** unless a profiler shows the query itself is the cause and not the machine.

## Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| A cold engine makes the vision probe slow again during the gate | M1 acceptance red | 60 s default + 120 s in acceptance + one retry on timeout; the probe is now 0.56 s warm |
| The traversal fails on the gate machine by 1–10 ms | Full gate red | B1 makes it honest; B3 gives headroom; B4 is the owner's call, not a silent widening |
| A full gate run is invalidated by an edit mid-run | Uncitable artifact | Freeze the tree in C1; kill and restart on any edit |
| The citation stage cannot verify a line citing its own run | Close line unverified | C5 runs the gate a second time |

## Open questions

- Whether SPEC §13's 400 ms was measured on this class of machine or on a faster one. The plan assumes the latter is possible and treats restatement as an explicit owner decision (B4), not a default.

## Explicitly not doing

- The other Phase 2 items (platform-aware binary resolver, SPEC §11 floors, CI acceptance step) — separate approval.
- Phase 3 (browser tier owns interactive truth).
- Any change to the 400 ms bar without an owner decision.

## Approval gate

This document is a plan only. No implementation of Phase B or C begins until the owner approves. Phase A is already implemented and verified. The uncommitted tree (6 files) is the Phase A diff; it is not committed because approval of the plan comes first.

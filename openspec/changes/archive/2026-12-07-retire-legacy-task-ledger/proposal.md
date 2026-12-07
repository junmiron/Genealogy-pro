# Proposal: retire the legacy task ledger

## Why

`tasks/todo.md`, `tasks/plan.md` and `tasks/plan-gate-trust-2026-11-19.md` were a parallel
planning ledger outside OpenSpec. The gate-claim checker scanned both `tasks/todo.md` and
`CHANGELOG.md`; keeping the ledger meant the exception list in `AGENTS.md` and
`scripts/check_workspace.py` could never be removed.

## What Changes

- Make `CHANGELOG.md` the only default claim source in `scripts/check_gate_claims.py`.
- Update the checker test to the single-source layout.
- Delete `tasks/todo.md`, `tasks/plan.md`, `tasks/plan-gate-trust-2026-11-19.md`.
- Remove the `tasks/` allowlist entry and AGENTS temporary exception.

## Proof (old vs new)

- Before: `uv run python scripts/check_gate_claims.py` -> `0 unsupported claim(s), 0 unconfirmed detail(s) across 943 lines (14 line(s) explicitly unverified)`, exit 0.
- After: `uv run python scripts/check_gate_claims.py` -> `0 unsupported claim(s), 0 unconfirmed detail(s) across 332 lines (6 line(s) explicitly unverified)`, exit 0.
- Fatal verdict unchanged (0 unsupported); only scanned scope changed (ledger removed).

## Impact

- Affected code: `scripts/check_gate_claims.py`, `tests/unit/test_gate_claim_checker.py`, `scripts/gate.py` label.
- Affected policy: `AGENTS.md`, `scripts/check_workspace.py`.
- Deleted: `tasks/` directory (three files).
# Tasks

## 1. Claim source

- [x] 1.1 Capture old checker verdict (todo.md + CHANGELOG.md): 0 unsupported, 0 unconfirmed, 943 lines, 14 unverified, exit 0.
- [x] 1.2 Change `scripts/check_gate_claims.py` default source to `CHANGELOG.md` only.
- [x] 1.3 Update `tests/unit/test_gate_claim_checker.py` for the single-source layout.
- [x] 1.4 Capture new checker verdict (CHANGELOG.md only): 0 unsupported, 0 unconfirmed, 332 lines, 6 unverified, exit 0.

## 2. Retire files and exceptions

- [x] 2.1 Delete `tasks/todo.md`, `tasks/plan.md`, `tasks/plan-gate-trust-2026-11-19.md`.
- [x] 2.2 Remove `tasks/` allowlist entry from `scripts/check_workspace.py`.
- [x] 2.3 Remove the tasks temporary exception from `AGENTS.md`.
- [x] 2.4 Update gate stage label to "changelog gate claims".

## 3. Verification

- [x] 3.1 `uv run pytest tests/unit/test_gate_claim_checker.py -q` passes (19 passed).
- [x] 3.2 `uv run python scripts/check_gate_claims.py` exit 0.
- [x] 3.3 `uv run python scripts/check_workspace.py --strict` exit 0.
- [x] 3.4 `openspec validate --all --strict` passes.
- [x] 3.5 Archive the change.
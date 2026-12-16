# Tasks

## 1. Queue and log

- [x] 1.1 Add migration `0013_research_run.sql` and its repository; verify with migration and round-trip tests, including backup and restore.
- [x] 1.2 Build the queue in `research/runs.py`; verify determinism, de-duplication across two people, and source fit by record type and years.
  - 2026-12-16: year fit is deferred by the resolved design (packs do not declare register coverage yet); fit is by record type, and an item never claims a source covers its years.
- [x] 1.3 Apply the living-status rule; verify living people get no item and unknown ones get `needs_confirmation`.
- [x] 1.4 Record outcomes; verify nothing-found entries block re-queueing and failed ones do not.

## 2. Results

- [x] 2.1 Accept pasted results on an item through the existing intake; verify with a synthetic multi-row arrivals table that only pending proposals are written and every candidate is returned.
- [x] 2.2 Flag a result of 100 rows from CEMLA as possibly cut short; verify with a synthetic fixture.

## 3. API and screen

- [ ] 3.1 Add routes to create a run, list items, confirm, paste and read the log; verify with API tests.
- [ ] 3.2 Show the queue, states and paste box in the deep research panel; verify with vitest tests.

## 4. Verification

- [ ] 4.1 Run `uv run python scripts/gate.py --full`, the web tests and `openspec validate add-research-runs --strict`; report commands, exit codes and counts.

# ADR-025 — The API opens one connection per request, and that connection may cross worker threads

Status: accepted (Task 1.12, SPEC §9, §13).

Code: `src/genealogy_pro/app/deps.py` (`get_connection`),
`src/genealogy_pro/storage/engine.py` (`connect(..., same_thread=...)`),
`tests/integration/test_api_concurrency.py`.

## Context

`gpro serve` answered some dashboard requests with a 500 while `gpro tree` on the same database
worked. The CLI owns one connection for one process; the API does not. FastAPI runs a synchronous
route in a worker thread and resolves its dependency in another, so a connection created with
Python's default `check_same_thread=True` — SQLite's guard against one connection being touched by
two threads — refused to be used by the route body that had just asked for it.

The obvious fixes are the ones people reach for, and each trades away something the project has
already decided.

## Decision

**One connection per request, closed at the end of the request.** `get_connection` yields a fresh
connection from `app.state.db_path` and closes it in a `finally`. Nothing in the app holds a
connection longer than a request.

**That single connection is opened with `same_thread=False`.** The guard is dropped for the one
connection whose ownership is bounded by a request, not for a shared one. WAL, foreign keys and
`synchronous=FULL` are unchanged: SPEC §13 budgets performance, not integrity.

**The CLI path keeps the guard on.** `connect()` defaults to `same_thread=True`, and only the app
shell passes the flag. A connection escaping its owner anywhere else still raises.

## Alternatives considered

- **One connection for the whole app.** Rejected: it is shared across requests, so the thread guard
  is not being relaxed for a bounded owner but removed entirely, and a request that fails midway
  leaves a transaction open on a connection the next request inherits.
- **A connection pool.** Rejected: SQLite in WAL mode handles concurrent connections, and a pool
  buys throughput the local workload does not need while adding lifecycle code that can leak.
- **Async routes with an async SQLite driver.** Rejected: a new dependency (SPEC §12 requires asking)
  and a rewrite of every repository, which is synchronous and shared with the CLI.
- **`run_in_threadpool` around everything.** Rejected: it moves the problem rather than solving it,
  and the dependency would still be created on one thread and used on another.
- **Keep the guard and open the connection inside each route body.** Rejected: twenty routes each
  opening a connection is twenty places to forget the close, and the dependency exists precisely so
  the close is one line.

## Consequences

- Concurrency is tested with the real server, not a mock client:
  `test_api_concurrency.py` drives uvicorn with simultaneous requests and asserts each one answers.
- Cross-request isolation is structural: a write in one request cannot be seen mid-transaction by
  another, because there is no shared connection to see it through.
- SQLite serialises writes as it always has; per-request connections mean more opens, which on a
  local database is measured in the read budget SPEC §13 sets for the person page (p95 38.86 ms on a
  500-node corpus).
- The relaxation is narrow and named. Anyone reading `deps.py` sees why the flag is there; anyone
  calling `connect()` elsewhere gets the guard back.

# mcp

## Overview
`genealogy_pro.mcp` exposes a read-only MCP (JSON-RPC over stdio) server for Genealogy Pro. It provides four tools (`search`, `tree`, `evidence`, `explain`) backed by local retrieval/storage services and runs against a SQLite database path supplied on the command line.

## Interface
- `TOOLS` (`list[dict[str, Any]]`): MCP tool definitions and input schemas for `search`, `tree`, `evidence`, `explain`. [`__init__.py:TOOLS`]
- `_handle_search(db_path: Path, args: dict[str, Any]) -> dict[str, Any]`: runs `hybrid_search` and returns items plus budget/refusal fields. [`__init__.py:_handle_search`]
- `_handle_tree(db_path: Path, args: dict[str, Any]) -> dict[str, Any]`: opens DB, walks ancestors/descendants via `SqliteGraphStore`, returns edge records. [`__init__.py:_handle_tree`]
- `_handle_evidence(db_path: Path, args: dict[str, Any]) -> dict[str, Any]`: loads claim explanation via `SqliteGraphStore.explain_claim`; returns evidence or error. [`__init__.py:_handle_evidence`]
- `_handle_explain(db_path: Path, args: dict[str, Any]) -> dict[str, Any]`: reuses evidence handler and adds note when no error. [`__init__.py:_handle_explain`]
- `_HANDLERS`: dispatch table mapping tool names to handler functions. [`__init__.py:_HANDLERS`]
- `_process_request(db_path: Path, request: dict[str, Any]) -> dict[str, Any] | None`: handles `initialize`, `tools/list`, `tools/call`, notifications, and unknown methods. [`__init__.py:_process_request`]
- `run_server(db_path: Path) -> None`: stdio loop reading JSON lines and writing JSON-RPC responses. [`__init__.py:run_server`]
- `main(argv: list[str] | None = None) -> int`: CLI entry (`--db`), initializes DB when missing, then runs server. [`__init__.py:main`]
- `python -m genealogy_pro.mcp` entrypoint delegates to `main()`. [`__main__.py:module`]

## Invariants
- Server is read-only by contract and implementation: handlers call retrieval/graph read operations and return data; no write methods are invoked. [`__init__.py:_handle_search`, `__init__.py:_handle_tree`, `__init__.py:_handle_evidence`]
- Only the four declared tools are callable; unknown tool names return JSON-RPC error `-32601`. [`__init__.py:TOOLS`, `__init__.py:_process_request`]
- `tree` uses claim statuses `(HYPOTHESIS, PROVEN, REJECTED)` and direction `ancestors`/`descendants` (default ancestors). [`__init__.py:_handle_tree`]
- Notifications (requests with no `id`) produce no response. [`__init__.py:_process_request`]
- `main` creates/initializes the database when the `--db` path does not exist before serving. [`__init__.py:main`]

## Side Effects
- Reads stdin and writes JSON-RPC responses/newlines to stdout. [`__init__.py:run_server`]
- Opens SQLite connections (via `connect` / `hybrid_search` internals) and reads database state. [`__init__.py:_handle_tree`, `__init__.py:_handle_evidence`, `__init__.py:_handle_search`]
- May create/initialize the database file at the provided path when missing (`init_database`). [`__init__.py:main`]

## Verification
- Run: `pytest`

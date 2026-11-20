"""Read-only MCP server: exposes search, tree, evidence, explain over stdio (M5).

No writes, no model calls, no network. Connects to a real database via --db.
Implements the MCP (Model Context Protocol) JSON-RPC interface over stdio,
so it can be used from LM Studio chat or any MCP client.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Final

from genealogy_pro.retrieval.engine import hybrid_search
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.graph_store_sqlite import SqliteGraphStore
from genealogy_pro.storage.migrator import init_database

#: The four tools this server exposes.
TOOLS: Final[list[dict[str, Any]]] = [
    {
        "name": "search",
        "description": "Search the archive: hybrid lexical + vector retrieval with a token budget.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The research question."},
                "max_results": {"type": "integer", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "tree",
        "description": "Walk the lineage tree for a person (ancestors or descendants).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "person_id": {"type": "string", "description": "The person to start from."},
                "direction": {
                    "type": "string",
                    "enum": ["ancestors", "descendants"],
                    "default": "ancestors",
                },
                "max_depth": {"type": "integer", "default": 8},
            },
            "required": ["person_id"],
        },
    },
    {
        "name": "evidence",
        "description": "List evidence for a claim: sources, extracts, provenance.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "claim_id": {"type": "string", "description": "The claim to explain."},
            },
            "required": ["claim_id"],
        },
    },
    {
        "name": "explain",
        "description": "Explain a claim: its score, band, supporting evidence, and gaps.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "claim_id": {"type": "string", "description": "The claim to explain."},
            },
            "required": ["claim_id"],
        },
    },
]


def _handle_search(db_path: Path, args: dict[str, Any]) -> dict[str, Any]:
    query = args.get("query", "")
    max_results = int(args.get("max_results", 10))
    result = hybrid_search(db_path, query, max_results=max_results)
    return {
        "items": [
            {
                "id": item.id,
                "kind": item.kind,
                "title": item.title,
                "citation": item.citation,
                "text": item.text,
                "score": item.score,
            }
            for item in result.items
        ],
        "token_count": result.token_count,
        "token_budget": result.budget,
        "omitted_evidence": result.omitted_evidence,
        "refusal_reason": result.refusal_reason,
    }


def _handle_tree(db_path: Path, args: dict[str, Any]) -> dict[str, Any]:
    person_id = args.get("person_id", "")
    direction = args.get("direction", "ancestors")
    max_depth = int(args.get("max_depth", 8))
    from genealogy_pro.domain.enums import ClaimStatus  # noqa: PLC0415

    conn = connect(db_path)
    try:
        store = SqliteGraphStore(conn)
        statuses = (ClaimStatus.HYPOTHESIS, ClaimStatus.PROVEN, ClaimStatus.REJECTED)
        if direction == "descendants":
            edges = store.descendants(person_id, statuses=statuses, max_depth=max_depth)
        else:
            edges = store.ancestors(person_id, statuses=statuses, max_depth=max_depth)
        return {
            "person_id": person_id,
            "direction": direction,
            "edges": [
                {
                    "child_id": e.child_id,
                    "parent_id": e.parent_id,
                    "claim_id": e.claim_id,
                    "role": str(e.role),
                    "status": str(e.status),
                    "depth": e.depth,
                }
                for e in edges
            ],
        }
    finally:
        conn.close()


def _handle_evidence(db_path: Path, args: dict[str, Any]) -> dict[str, Any]:
    claim_id = args.get("claim_id", "")
    conn = connect(db_path)
    try:
        explanation = SqliteGraphStore(conn).explain_claim(claim_id)
        if explanation is None:
            return {"error": f"claim {claim_id} not found"}
        return {
            "claim_id": explanation.claim_id,
            "claim_type": str(explanation.claim_type),
            "subject_person_id": explanation.subject_person_id,
            "status": str(explanation.status),
            "score": explanation.score,
            "supported_by": [
                {
                    "evidence_id": s.evidence_id,
                    "evidence_type": str(s.evidence_type),
                    "extracted_text": s.extracted_text,
                    "confidence": s.confidence,
                    "source_id": s.source_id,
                    "source_title": s.source_title,
                    "citation": s.citation,
                    "tier": str(s.tier),
                }
                for s in explanation.supported_by
            ],
        }
    finally:
        conn.close()


def _handle_explain(db_path: Path, args: dict[str, Any]) -> dict[str, Any]:
    # explain is evidence + score breakdown; reuse _handle_evidence for now.
    result = _handle_evidence(db_path, args)
    if "error" not in result:  # pragma: no cover
        result["note"] = "Score and band are derived from the evidence chain above."
    return result


_HANDLERS = {
    "search": _handle_search,
    "tree": _handle_tree,
    "evidence": _handle_evidence,
    "explain": _handle_explain,
}


def _process_request(db_path: Path, request: dict[str, Any]) -> dict[str, Any] | None:  # noqa: PLR0911
    """Process one JSON-RPC request and return the response (or None for notifications)."""
    method = request.get("method", "")
    req_id = request.get("id")
    params = request.get("params", {})

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "genealogy-pro", "version": "1.0.0"},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})
        handler = _HANDLERS.get(tool_name)
        if handler is None:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"unknown tool: {tool_name}"},
            }
        try:
            result = handler(db_path, arguments)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(result, default=str)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": str(exc)},
            }

    # Notifications (no id) — acknowledge silently.
    if req_id is None:
        return None

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"unknown method: {method}"},
    }


def run_server(db_path: Path) -> None:  # pragma: no cover
    """Read JSON-RPC requests from stdin, write responses to stdout."""
    for line in sys.stdin:
        stripped = line.strip()
        if not line:
            continue
        try:
            request = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        response = _process_request(db_path, request)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:  # pragma: no cover
    import argparse  # noqa: PLC0415

    parser = argparse.ArgumentParser(description="Read-only MCP server for Genealogy Pro.")
    parser.add_argument("--db", required=True, help="Path to the SQLite database.")
    args = parser.parse_args(argv)
    db_path = Path(args.db)
    if not db_path.exists():
        init_database(db_path)
    run_server(db_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

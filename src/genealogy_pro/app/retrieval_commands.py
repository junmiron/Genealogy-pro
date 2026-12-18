"""`gpro retrieval query` / `gpro retrieval index`: hybrid search from the command line (M4).

JSON on stdout, not a pretty table, because the answer is a package — the items, their hybrid
scores, the budget they were packed into, and the evidence the budget dropped — and the researcher
piping it into `jq`, or into the next step of a session, should not have to re-parse prose.

A refusal exits 0 and prints its reason. "I will not answer this question from this corpus" is the
system answering honestly, which is a different thing from the command failing to run (SPEC §6 rule
1). A missing database, an unreadable database, or a missing embedding model are failures, and they
exit non-zero with the reason on stderr.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.retrieval import engine as retrieval_engine
from genealogy_pro.retrieval.engine import RetrievalResult, hybrid_search
from genealogy_pro.storage.engine import EngineError


def _no_database(command: str, db_path: Path) -> int:
    print(
        f"gpro {command}: no database at {db_path}; run `gpro db init` first",
        file=sys.stderr,
    )
    return EXIT_FAILURE


def as_document(question: str, result: RetrievalResult) -> dict[str, Any]:
    """The retrieval package as one JSON-ready document.

    The score keeps three decimals: it is a ranking aid, not a measurement, and printing more digits
    than bm25 and a cosine carry would read as precision the engine does not have (SPEC §4).
    """
    return {
        "question": question,
        "results": [
            {
                "id": item.id,
                "kind": item.kind,
                "title": item.title,
                "citation": item.citation,
                "text": item.text,
                "score": round(item.score, 3),
            }
            for item in result.items
        ],
        "token_count": result.token_count,
        "token_budget": result.budget,
        "omitted_evidence": dict(result.omitted_evidence),
        "refusal_reason": result.refusal_reason,
    }


def handle_retrieval_query(args: argparse.Namespace) -> int:
    """Run a hybrid search and print the evidence package."""
    db_path = Path(str(args.db))
    if not db_path.exists():
        return _no_database("retrieval query", db_path)

    try:
        result = hybrid_search(
            db_path,
            str(args.question),
            max_results=int(args.max_results),
            token_budget=args.token_budget,
            use_embeddings=bool(args.use_embeddings),
        )
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro retrieval query: cannot search {db_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    print(json.dumps(as_document(str(args.question), result), indent=2, ensure_ascii=False))
    return EXIT_OK


def handle_retrieval_index(args: argparse.Namespace) -> int:
    """Fill the vectors the search compares against.

    Separate from query on purpose: this is the slow half, and on a machine that has never loaded
    the embedding model it means downloading a few hundred megabytes. Nothing in the search path
    does that quietly behind a question.
    """
    db_path = Path(str(args.db))
    if not db_path.exists():
        return _no_database("retrieval index", db_path)

    try:
        store = retrieval_engine.EmbeddingStore()
        written = retrieval_engine.index_embeddings(
            db_path, limit=args.limit, reindex=bool(args.reindex), store=store
        )
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro retrieval index: cannot write to {db_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    except RuntimeError as exc:  # the optional CPU model is not installed
        print(f"gpro retrieval index: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    print(
        json.dumps(
            {
                "model": store.model_name,
                "embedded": written,
                "note": (
                    "existing vectors were replaced first"
                    if args.reindex
                    else "rows already carrying a vector were left alone"
                ),
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return EXIT_OK


__all__ = ["as_document", "handle_retrieval_index", "handle_retrieval_query"]

"""Unit tests for mcp/__init__.py handlers (M5)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from genealogy_pro.mcp import (
    _handle_evidence,
    _handle_explain,
    _handle_search,
    _handle_tree,
    _process_request,
)
from genealogy_pro.storage.migrator import init_database


def _db(tmp):
    db = tmp / "test.db"
    init_database(db)
    return db


def test_handle_search():
    db = _db(Path(tempfile.mkdtemp()))
    result = _handle_search(db, {"query": "test"})
    assert "items" in result
    assert "token_count" in result


def test_handle_tree():
    db = _db(Path(tempfile.mkdtemp()))
    result = _handle_tree(db, {"person_id": "PER-00000001"})
    assert "edges" in result
    assert result["person_id"] == "PER-00000001"


def test_handle_tree_ancestors():
    db = _db(Path(tempfile.mkdtemp()))
    result = _handle_tree(db, {"person_id": "PER-1", "direction": "ancestors"})
    assert "edges" in result


def test_handle_evidence():
    db = _db(Path(tempfile.mkdtemp()))
    from genealogy_pro.storage.engine import connect  # noqa: PLC0415

    conn = connect(db)
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?,?,?)",
        ("PER-1", "Alice", "2026-01-01T00:00:00"),
    )
    conn.execute(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, score, value, "
        "created_at) VALUES (?,?,?,?,?,?,?)",
        ("CLM-1", "birth", "PER-1", "HYPOTHESIS", 80, "test", "2026-01-01T00:00:00"),
    )
    conn.commit()
    conn.close()
    result = _handle_evidence(db, {"claim_id": "CLM-1"})
    assert "claim_id" in result


def test_handle_explain():
    db = _db(Path(tempfile.mkdtemp()))
    result = _handle_explain(db, {"claim_id": "CLM-001"})
    assert "error" in result or "claim_id" in result


def test_process_request_initialize():
    db = _db(Path(tempfile.mkdtemp()))
    resp = _process_request(db, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert resp is not None
    assert resp["result"]["protocolVersion"] == "2024-11-05"


def test_process_request_tools_list():
    db = _db(Path(tempfile.mkdtemp()))
    resp = _process_request(db, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    assert resp is not None
    names = [t["name"] for t in resp["result"]["tools"]]
    assert "search" in names
    assert "tree" in names
    assert "evidence" in names
    assert "explain" in names


def test_process_request_tools_call_search():
    db = _db(Path(tempfile.mkdtemp()))
    resp = _process_request(
        db,
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "search", "arguments": {"query": "test"}},
        },
    )
    assert resp is not None
    assert "result" in resp


def test_process_request_tools_call_tree():
    db = _db(Path(tempfile.mkdtemp()))
    resp = _process_request(
        db,
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "tree",
                "arguments": {"person_id": "PER-1", "direction": "descendants"},
            },
        },
    )
    assert resp is not None
    assert "result" in resp


def test_process_request_tools_call_evidence():
    db = _db(Path(tempfile.mkdtemp()))
    resp = _process_request(
        db,
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "evidence", "arguments": {"claim_id": "CLM-1"}},
        },
    )
    assert resp is not None
    assert "result" in resp


def test_process_request_tools_call_explain():
    db = _db(Path(tempfile.mkdtemp()))
    resp = _process_request(
        db,
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "explain", "arguments": {"claim_id": "CLM-1"}},
        },
    )
    assert resp is not None
    assert "result" in resp


def test_process_request_unknown_tool():
    db = _db(Path(tempfile.mkdtemp()))
    resp = _process_request(
        db,
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "nonexistent", "arguments": {}},
        },
    )
    assert resp is not None
    assert "error" in resp


def test_process_request_unknown_method():
    db = _db(Path(tempfile.mkdtemp()))
    resp = _process_request(db, {"jsonrpc": "2.0", "id": 8, "method": "foo/bar", "params": {}})
    assert resp is not None
    assert "error" in resp


def test_process_request_notification():
    db = _db(Path(tempfile.mkdtemp()))
    resp = _process_request(db, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert resp is None

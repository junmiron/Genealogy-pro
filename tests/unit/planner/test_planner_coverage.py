"""Additional coverage for planner/planner.py guard clauses (SPEC §11 floor)."""

from __future__ import annotations

import json

from genealogy_pro.planner.planner import _extract_keywords, _load_plan, _session_path


def test_extract_keywords_deduplicates():
    result = _extract_keywords("Xoan Xoan Xoan")
    assert result.count("xoan") == 1


def test_load_plan_returns_none_for_non_list_json(tmp_path):
    path = _session_path(tmp_path / "test.db", "Who is Xoan?")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"not": "a list"}), encoding="utf-8")
    result = _load_plan(tmp_path / "test.db", "Who is Xoan?")
    assert result is None


def test_load_plan_returns_none_for_empty_list(tmp_path):
    path = _session_path(tmp_path / "test.db", "Who is Xoan?")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([]), encoding="utf-8")
    result = _load_plan(tmp_path / "test.db", "Who is Xoan?")
    assert result is None


def test_load_plan_returns_none_for_non_dict_entry(tmp_path):
    path = _session_path(tmp_path / "test.db", "Who is Xoan?")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["not a dict"]), encoding="utf-8")
    result = _load_plan(tmp_path / "test.db", "Who is Xoan?")
    assert result is None

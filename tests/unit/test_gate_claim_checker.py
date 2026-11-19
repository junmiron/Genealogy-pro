"""The claim checker's own behaviour, tested the way every other gate is tested.

These tests are the reason the checker is trustworthy: each one writes a document and an artifact
and asserts what the checker must say about the pair. The M3 shape — a GREEN sentence with no
run behind it — is test 1, because that is the bug this file exists to prevent.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import check_gate_claims as claims  # noqa: E402


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    """A repository-shaped directory: the two ledger files plus a `.scratch/` for artifacts."""
    (tmp_path / "tasks").mkdir()
    (tmp_path / ".scratch").mkdir()
    (tmp_path / "tasks" / "todo.md").write_text("", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text("", encoding="utf-8")
    return tmp_path


def _doc(tree: Path, text: str) -> Path:
    doc = tree / "tasks" / "todo.md"
    doc.write_text(text, encoding="utf-8")
    return doc


def _log(tree: Path, name: str, text: str) -> Path:
    where = tree / ".scratch" / name
    where.write_text(text, encoding="utf-8")
    return where


def test_a_green_claim_with_no_artifact_is_an_unsupported_claim(tree: Path) -> None:
    """The M3 shape: the sentence is the only evidence, and the sentence is not evidence."""
    doc = _doc(tree, "full gate completed successfully (exit code 0, GREEN, 464.6s)\n")
    found = [f for f in claims.check_doc(doc, tree) if f.fatal]
    assert [f.kind for f in found] == ["claim-without-artifact"]


def test_a_cited_artifact_that_does_not_exist_fails(tree: Path) -> None:
    doc = _doc(tree, "Closing gate `.scratch/g999.txt`: 500.0s — GREEN.\n")
    found = [f for f in claims.check_doc(doc, tree) if f.fatal]
    assert [f.kind for f in found] == ["missing-artifact"]


def test_a_timing_no_artifact_records_fails(tree: Path) -> None:
    _log(tree, "g1.txt", "500.0s — GREEN\n")
    doc = _doc(tree, "Closing gate `.scratch/g1.txt`: 464.6s — GREEN.\n")
    found = [f for f in claims.check_doc(doc, tree) if f.fatal]
    assert [f.kind for f in found] == ["timing-mismatch"]


def test_a_verdict_the_artifact_disagrees_with_fails(tree: Path) -> None:
    _log(tree, "g1.txt", "500.0s — RED: backend suite\n")
    doc = _doc(tree, "Closing gate `.scratch/g1.txt`: 500.0s — GREEN.\n")
    found = [f for f in claims.check_doc(doc, tree) if f.fatal]
    assert [f.kind for f in found] == ["verdict-mismatch"]


def test_a_claim_the_artifact_confirms_passes(tree: Path) -> None:
    _log(tree, "g1.txt", "500.0s — GREEN\n")
    doc = _doc(tree, "Closing gate `.scratch/g1.txt`: 500.0s — GREEN.\n")
    assert claims.check_doc(doc, tree) == []


def test_the_nearest_verdict_judges_a_timing_not_the_first_word_in_the_line(tree: Path) -> None:
    """A correction sentence holds both the false claim and the true ones on one line."""
    _log(tree, "m3.txt", "375.4s — RED: backend suite\n")
    doc = _doc(
        tree,
        "It previously claimed GREEN at 999.9s (unverified: the retracted figure); the surviving "
        "run is RED — `m3.txt` (375.4s).\n",
    )
    assert claims.check_doc(doc, tree) == []


def test_an_explicitly_unverified_figure_is_waived_and_counted(tree: Path) -> None:
    doc = _doc(tree, "claimed a GREEN gate at 464.6s (unverified: the retracted figure)\n")
    assert [f.kind for f in claims.check_doc(doc, tree) if f.fatal] == []


def test_a_bare_log_name_resolves_under_scratch_like_every_other_one(tree: Path) -> None:
    _log(tree, "g2.txt", "645.3s — RED: acceptance\n")
    doc = _doc(tree, "the run in `g2.txt` (645.3s) is RED\n")
    assert claims.check_doc(doc, tree) == []


def test_an_acceptance_tally_has_to_be_in_the_artifact_it_is_attributed_to(tree: Path) -> None:
    _log(tree, "acc.txt", "10 of 17 M4 acceptance items verified, 0 skipped\n")
    doc = _doc(tree, "acceptance `.scratch/acc.txt`: 17 of 17 items verified.\n")
    found = [f for f in claims.check_doc(doc, tree) if f.fatal]
    assert [f.kind for f in found] == ["tally-not-in-artifact"]
    assert "17 of 17" in found[0].detail


def test_a_tally_the_runner_actually_printed_passes(tree: Path) -> None:
    _log(tree, "acc.txt", "17 of 17 M4 acceptance items verified, 0 skipped\n")
    doc = _doc(tree, "acceptance `.scratch/acc.txt`: 17 of 17 items verified.\n")
    assert claims.check_doc(doc, tree) == []


def test_numeric_detail_the_log_never_printed_is_a_warning_not_a_failure(tree: Path) -> None:
    _log(tree, "g3.txt", "472.7s — GREEN\n")
    doc = _doc(tree, "Closing gate `.scratch/g3.txt`: 472.7s — GREEN. 2480 backend tests.\n")
    found = claims.check_doc(doc, tree)
    assert not any(f.fatal for f in found)
    assert [f.kind for f in found] == ["detail-unconfirmed"]


def test_a_record_naming_a_revision_head_does_not_descend_from_fails(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stale-citation shape: a run of a tree this checkout is not built on."""
    monkeypatch.setattr(claims, "_is_ancestor", lambda revision: False)
    records = tree / ".scratch" / "gate-records"
    records.mkdir(parents=True)
    (records / "20261119T000000Z.json").write_text(
        json.dumps({"revision": "deadbeefdeadbeef", "verdict": "GREEN", "stages": []}),
        encoding="utf-8",
    )
    doc = _doc(tree, "record: `.scratch/gate-records/20261119T000000Z.json`\n")
    found = [f for f in claims.check_doc(doc, tree) if f.fatal]
    assert [f.kind for f in found] == ["revision-mismatch"]


def test_the_citation_grammar_reaches_a_log_at_any_depth_under_scratch() -> None:
    """A regex that matches nothing silently makes a gate that checks zero claims."""
    assert claims.ARTIFACT.findall("see `g.txt` here") == ["g.txt"]
    assert claims.ARTIFACT.findall("see `.scratch/g1.txt` here") == [".scratch/g1.txt"]
    assert claims.ARTIFACT.findall("record: `.scratch/gate-records/20261119T000000Z.json`") == [
        ".scratch/gate-records/20261119T000000Z.json"
    ]
    # A directory is where code writes, not evidence that a gate ran.
    assert claims.ARTIFACT.findall("a session file under `.scratch/research_plans/`") == []


def test_a_claim_citing_a_record_is_judged_against_that_record(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Task 1.1's record is an artifact like any other: its verdict line answers the claim."""
    monkeypatch.setattr(claims, "_is_ancestor", lambda revision: True)
    records = tree / ".scratch" / "gate-records"
    records.mkdir(parents=True)
    (records / "20261119T133659Z.json").write_text(
        json.dumps({"revision": "abc", "seconds": 24.9, "verdict": "GREEN", "stages": []}),
        encoding="utf-8",
    )
    doc = _doc(tree, "record `.scratch/gate-records/20261119T133659Z.json`: 24.9s — RED.\n")
    found = [f for f in claims.check_doc(doc, tree) if f.fatal]
    assert [f.kind for f in found] == ["verdict-mismatch"]
    doc = _doc(tree, "record `.scratch/gate-records/20261119T133659Z.json`: 24.9s — GREEN.\n")
    assert [f.kind for f in claims.check_doc(doc, tree) if f.fatal] == []


def test_a_malformed_record_fails_loudly(tree: Path) -> None:
    records = tree / ".scratch" / "gate-records"
    records.mkdir(parents=True)
    (records / "broken.json").write_text("{not json", encoding="utf-8")
    doc = _doc(tree, "record: `.scratch/gate-records/broken.json`\n")
    found = [f for f in claims.check_doc(doc, tree) if f.fatal]
    assert [f.kind for f in found] == ["unreadable-record"]


def test_main_exits_one_when_a_claim_is_unsupported(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(claims, "ROOT", tree)
    _doc(tree, "full gate completed successfully (GREEN, 464.6s)\n")
    assert claims.main([]) == 1


def test_main_exits_zero_on_a_clean_ledger(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claims, "ROOT", tree)
    _log(tree, "g1.txt", "500.0s — GREEN\n")
    _doc(tree, "Closing gate `.scratch/g1.txt`: 500.0s — GREEN.\n")
    assert claims.main([]) == 0


def test_the_real_ledgers_pass_the_checker() -> None:
    """The ledger as it stands today must satisfy its own checker; otherwise the gate is RED now."""
    assert claims.main([]) == 0


def test_the_checker_is_wired_as_a_gate_stage() -> None:
    """`gate.py` must run it, or the rule is a suggestion."""
    source = (ROOT / "scripts" / "gate.py").read_text(encoding="utf-8")
    assert "check_gate_claims.py" in source

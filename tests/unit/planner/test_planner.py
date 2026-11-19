"""The research planner's rules, its resumable session, and its gap report (ADR-034).

The planner is deterministic on purpose: a model would produce a different plan each run, and a plan
that changes between runs cannot be resumed, compared, or argued with. These tests pin the shape of
that determinism and the one claim that makes a gap report worth reading — that "observed" came from
retrieval, not from the plan's own wish list.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

from genealogy_pro.domain.entities import ResearchQuestion
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.planner.planner import (
    EVIDENCE_KIND_CLAIM,
    EVIDENCE_KIND_EXTRACT,
    EVIDENCE_KIND_PROOF,
    EVIDENCE_KIND_SOURCE,
    SESSION_SUBDIR,
    _question_hash,
    compute_gap_report,
    observed_evidence_kinds,
    plan,
)


def question(text: str) -> ResearchQuestion:
    return ResearchQuestion(id=new_id(IdPrefix.RESEARCH_QUESTION), question=text)


def session_file(db_path: Path, text: str) -> Path:
    return db_path.parent / SESSION_SUBDIR / f"{_question_hash(text)}.json"


def test_the_same_question_on_the_same_database_plans_the_same_way(tmp_path: Path) -> None:
    # Two researchers, two runs: the plan must be identical, or "resume where you stopped" has no
    # meaning and no plan can be compared with an earlier one.
    first = plan(question("Who witnessed the baptism of Xoan in 1884"), tmp_path / "a.db")
    second = plan(question("Who witnessed the baptism of Xoan in 1884"), tmp_path / "b.db")
    assert [(t.id, t.description, t.evidence_type) for t in first] == [
        (t.id, t.description, t.evidence_type) for t in second
    ]


def test_task_ids_are_unique_and_stable_within_a_plan(tmp_path: Path) -> None:
    tasks = plan(question("What place named Cambados?"), tmp_path / "a.db")
    ids = [task.id for task in tasks]
    assert len(ids) == len(set(ids))
    assert ids[0] == "task001"


def test_a_question_with_no_digits_gets_no_date_task(tmp_path: Path) -> None:
    without = plan(question("Who witnessed the baptism"), tmp_path / "a.db")
    with_date = plan(question("Who witnessed the baptism in 1884"), tmp_path / "b.db")
    date_tasks = [t for t in without + with_date if "date ranges" in t.description]
    assert len(date_tasks) == 1


def test_stop_words_do_not_become_research_tasks(tmp_path: Path) -> None:
    tasks = plan(question("Who was the father of Xoan?"), tmp_path / "a.db")
    descriptions = " ".join(task.description for task in tasks)
    assert "'xoan'" in descriptions
    assert "'who'" not in descriptions
    assert "'the'" not in descriptions
    # The auxiliary verb escaped this list once, and the plan printed "form a hypothesis about
    # 'was'" — the one sentence that makes a researcher stop trusting the tasks beside it.
    assert "'was'" not in descriptions
    assert "'of'" not in descriptions


def test_a_plan_is_persisted_beside_the_database_it_belongs_to(tmp_path: Path) -> None:
    text = "Which marriage links the Seoane family?"
    db = tmp_path / "family.db"
    plan(question(text), db)
    # Beside the database, not beside the current directory: after `gpro db restore` the plan that
    # resumes must be the plan for that database.
    assert session_file(db, text).exists()


def test_a_resumed_plan_keeps_the_work_already_done(tmp_path: Path) -> None:
    text = "Which marriage links the Seoane family?"
    db = tmp_path / "family.db"
    tasks = plan(question(text), db)

    # The session file as a worker would leave it after finishing the first task. `ResearchTask` is
    # frozen, so the only honest way to pose "some of this plan is already done" is the file the
    # next run actually reads.
    entries = [dataclasses.asdict(task) for task in tasks]
    entries[0]["status"] = "done"
    session_file(db, text).write_text(json.dumps(entries), encoding="utf-8")

    resumed = plan(question(text), db)
    assert resumed[0].status == "done"
    assert resumed[0].id == tasks[0].id
    assert len(resumed) == len(tasks)


def test_a_corrupt_session_rebuilds_the_plan_instead_of_answering_with_nothing(
    tmp_path: Path,
) -> None:
    text = "Which marriage links the Seoane family?"
    db = tmp_path / "family.db"
    plan(question(text), db)
    session_file(db, text).write_text('[{"id": "task001"}', encoding="utf-8")

    resumed = plan(question(text), db)
    assert resumed, "a half-written session must not leave the researcher with an empty plan"
    assert session_file(db, text).exists()


def test_a_truncated_session_file_is_not_read_as_an_empty_plan(tmp_path: Path) -> None:
    text = "Which marriage links the Seoane family?"
    db = tmp_path / "family.db"
    plan(question(text), db)
    session_file(db, text).write_text("not json at all", encoding="utf-8")
    assert plan(question(text), db)


def test_a_punctuated_last_word_still_becomes_a_task(tmp_path: Path) -> None:
    # The word carrying the question mark is usually the one being asked about. A whitespace split
    # hands back "xoan?" — not alphabetic, so it used to vanish from the plan.
    tasks = plan(question("Who was the father of Xoan?"), tmp_path / "a.db")
    assert any("about 'xoan'" in task.description for task in tasks)


def test_different_questions_do_not_share_a_session(tmp_path: Path) -> None:
    db = tmp_path / "family.db"
    one = plan(question("Who witnessed the baptism?"), db)
    two = plan(question("Who witnessed the burial?"), db)
    # The opening retrieve-tasks are the same by design; what must differ is the plan as a whole.
    assert [(t.id, t.description) for t in one] != [(t.id, t.description) for t in two]


def by_type(report: dict[str, object]) -> dict[str, int]:
    """The per-kind counts of a gap report — key present, shape checked, not assumed."""
    value = report["by_type"]
    assert isinstance(value, dict)
    return value


def missing(report: dict[str, object]) -> list[str]:
    """The kinds a plan asked for that nothing delivered."""
    value = report["missing"]
    assert isinstance(value, list)
    return value


def test_the_gap_report_counts_what_the_plan_asks_for(tmp_path: Path) -> None:
    tasks = plan(question("Who witnessed the baptism of Xoan in 1884?"), tmp_path / "a.db")
    report = compute_gap_report(tasks)
    assert report["total"] == len(tasks)
    counts = by_type(report)
    assert sum(counts.values()) == len(tasks)
    assert set(counts) == {
        EVIDENCE_KIND_SOURCE,
        EVIDENCE_KIND_EXTRACT,
        EVIDENCE_KIND_CLAIM,
        EVIDENCE_KIND_PROOF,
    }


def test_observed_evidence_only_closes_the_kinds_retrieval_actually_returned(
    tmp_path: Path,
) -> None:
    tasks = plan(question("Who witnessed the baptism of Xoan in 1884?"), tmp_path / "a.db")
    empty = set(missing(compute_gap_report(tasks)))
    after_search = set(
        missing(compute_gap_report(tasks, {EVIDENCE_KIND_SOURCE, EVIDENCE_KIND_EXTRACT}))
    )

    assert EVIDENCE_KIND_SOURCE not in after_search
    assert EVIDENCE_KIND_EXTRACT not in after_search
    # Retrieval returns documents and quotations. It does not return the researcher's hypotheses or
    # their argument, so those stay missing until a person writes them down.
    assert after_search == {EVIDENCE_KIND_CLAIM, EVIDENCE_KIND_PROOF}
    assert empty == {
        EVIDENCE_KIND_SOURCE,
        EVIDENCE_KIND_EXTRACT,
        EVIDENCE_KIND_CLAIM,
        EVIDENCE_KIND_PROOF,
    }


def test_retrieval_kinds_map_onto_the_kinds_a_plan_expects() -> None:
    assert observed_evidence_kinds(["source", "evidence"]) == {
        EVIDENCE_KIND_SOURCE,
        EVIDENCE_KIND_EXTRACT,
    }
    # An unrecognised kind is dropped rather than passed through: the plan's vocabulary is the one
    # the gap report is written in.
    assert observed_evidence_kinds(["person", "source"]) == {EVIDENCE_KIND_SOURCE}
    assert observed_evidence_kinds([]) == set()

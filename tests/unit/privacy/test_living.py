"""The living rule is a policy, so every branch of it has a test (Task 2.1, SPEC §4, AD-13).

Coverage tier for `privacy/` is the top tier: a wrong verdict here is a person either leaking detail
or vanishing from an export, and neither is a cosmetic bug. These tests pin the rule against a fixed
reference year, because the rule's whole determinism claim is that it does not read the clock.
"""

from __future__ import annotations

from typing import Final

import pytest

from genealogy_pro.domain.enums import TriState
from genealogy_pro.privacy.living import (
    LIVING_WINDOW_YEARS,
    LifeStatement,
    LivingJudgement,
    PersonSnapshot,
    derive_living,
    judgement_from_record,
    render_living_report,
    statements_from_rows,
)

#: Pinned, not read from the calendar: the same database answered in 2026 and in 2030 must give
# different verdicts only because the caller said so.
REFERENCE_YEAR: Final[int] = 2026


def snapshot(
    *,
    living: TriState = TriState.UNKNOWN,
    birth_year: int | None = None,
    death_year: int | None = None,
    label: str = "Doe, Jane",
    person_id: str = "PER-00000000-0000-7000-8000-000000000001",
) -> PersonSnapshot:
    return PersonSnapshot(
        person_id=person_id,
        label=label,
        living=living,
        birth_year=birth_year,
        death_year=death_year,
    )


def statements(*pairs: tuple[str, str | None]) -> tuple[LifeStatement, ...]:
    """(`claim_type`, `event_date`) pairs, run through the same parser the database uses."""
    return statements_from_rows(
        [(f"CLM-{index}", claim_type, date) for index, (claim_type, date) in enumerate(pairs, 1)]
    )


def test_the_window_is_the_number_the_spec_names() -> None:
    assert LIVING_WINDOW_YEARS == 100


def test_a_person_who_said_so_is_never_overruled_by_the_rule() -> None:
    judgement = derive_living(
        snapshot(living=TriState.NO, birth_year=1990),
        statements(("birth", "1990")),
        reference_year=REFERENCE_YEAR,
    )
    assert judgement.effective is TriState.NO
    assert judgement.overridden
    assert "the record says no" in judgement.reason


def test_a_stored_yes_is_still_a_yes_even_with_a_death_record() -> None:
    judgement = derive_living(
        snapshot(living=TriState.YES, death_year=1901),
        statements(("death", "12 MAR 1901")),
        reference_year=REFERENCE_YEAR,
    )
    assert judgement.effective is TriState.YES
    assert judgement.derived is TriState.YES


def test_a_death_claim_decides_it_before_any_inference_about_birth() -> None:
    judgement = derive_living(
        snapshot(birth_year=1998),
        statements(("death", "3 JAN 2019"), ("birth", "1998")),
        reference_year=REFERENCE_YEAR,
    )
    assert judgement.effective is TriState.NO
    assert "a death record exists (3 JAN 2019)" in judgement.reason


def test_the_death_year_column_alone_counts_as_a_death_record() -> None:
    judgement = derive_living(
        snapshot(birth_year=1940, death_year=2011), (), reference_year=REFERENCE_YEAR
    )
    assert judgement.effective is TriState.NO
    assert "death year 2011" in judgement.reason


def test_a_death_claim_with_no_year_is_not_a_death() -> None:
    judgement = derive_living(
        snapshot(birth_year=1960),
        statements(("death", "unknown day, same parish")),
        reference_year=REFERENCE_YEAR,
    )
    assert judgement.effective is TriState.YES
    assert "born 1960" in judgement.reason


def test_a_birth_inside_the_window_with_no_death_record_is_living() -> None:
    judgement = derive_living(snapshot(birth_year=1954), (), reference_year=REFERENCE_YEAR)
    assert judgement.effective is TriState.YES
    assert "born 1954 (72 years), no death record" in judgement.reason


def test_a_birth_exactly_on_the_window_edge_is_still_inside_it() -> None:
    judgement = derive_living(
        snapshot(birth_year=REFERENCE_YEAR - LIVING_WINDOW_YEARS),
        (),
        reference_year=REFERENCE_YEAR,
    )
    assert judgement.effective is TriState.YES


def test_a_birth_outside_the_window_is_not_living_even_without_a_death_record() -> None:
    judgement = derive_living(snapshot(birth_year=1885), (), reference_year=REFERENCE_YEAR)
    assert judgement.effective is TriState.NO
    assert "outside the 100-year window" in judgement.reason


def test_a_birth_year_after_the_reference_year_is_reported_not_decided() -> None:
    judgement = derive_living(snapshot(birth_year=2030), (), reference_year=REFERENCE_YEAR)
    assert judgement.effective is TriState.UNKNOWN
    assert "later than the reference year" in judgement.reason


def test_evidence_of_recent_life_decides_a_person_with_no_birth_year() -> None:
    judgement = derive_living(
        snapshot(),
        statements(("residence", "1981")),
        reference_year=REFERENCE_YEAR,
    )
    assert judgement.effective is TriState.YES
    assert "evidence of recent life" in judgement.reason
    assert "residence is dated 1981" in judgement.reason


def test_a_dated_record_outside_the_window_is_not_evidence_of_recent_life() -> None:
    judgement = derive_living(
        snapshot(), statements(("residence", "1881")), reference_year=REFERENCE_YEAR
    )
    assert judgement.effective is TriState.UNKNOWN
    assert "nothing dated inside the living window" in judgement.reason


def test_silence_about_a_person_is_unknown_and_not_dead() -> None:
    judgement = derive_living(snapshot(), (), reference_year=REFERENCE_YEAR)
    assert judgement.effective is TriState.UNKNOWN
    assert "no birth year, no death record" in judgement.reason
    assert not judgement.redact


def test_undatable_statements_are_kept_without_a_year() -> None:
    parsed = statements_from_rows(
        [("CLM-1", "birth", "JAN 1884"), ("CLM-2", "death", None), ("CLM-3", "residence", "")]
    )
    assert [statement.year for statement in parsed] == [1884, None, None]
    assert parsed[2].citation() == "no year"
    assert parsed[1].citation() == "no year"


def test_a_bare_year_is_a_date_the_rule_can_use() -> None:
    parsed = statements(("birth", "1884"), ("residence", "ABT 1902"))
    assert [statement.year for statement in parsed] == [1884, 1902]
    assert parsed[1].citation() == "ABT 1902"


def test_export_redacts_only_a_decided_yes() -> None:
    assert judgement_from_record("PER-1", "A", TriState.YES).redact
    assert not judgement_from_record("PER-2", "B", TriState.NO).redact
    assert not judgement_from_record("PER-3", "C", TriState.UNKNOWN).redact


def test_an_export_verdict_never_invents_a_status_it_was_not_given() -> None:
    judgement = judgement_from_record("PER-1", "A", TriState.UNKNOWN)
    assert judgement.reason == "the record says unknown"
    assert not judgement.overridden
    assert judgement.derived is TriState.UNKNOWN


def test_a_report_line_carries_the_verdict_and_its_reason() -> None:
    judgements = (
        LivingJudgement(
            "PER-1", "A", TriState.YES, TriState.YES, TriState.YES, "the record says yes", True
        ),
        derive_living(snapshot(birth_year=1954), (), reference_year=REFERENCE_YEAR),
    )
    report = render_living_report(judgements, "2 person(s), reference year 2026")
    assert report.splitlines()[0] == "2 person(s), reference year 2026"
    assert "yes        the record says yes" in report
    assert "born 1954 (72 years), no death record" in report


def test_an_empty_database_reports_itself_as_empty() -> None:
    assert render_living_report([], "0 person(s)") == "0 person(s)\n  no people in this database"


@pytest.mark.parametrize("living", list(TriState))
def test_every_stored_value_produces_a_verdict(living: TriState) -> None:
    judgement = derive_living(snapshot(living=living), (), reference_year=REFERENCE_YEAR)
    assert judgement.stored is living

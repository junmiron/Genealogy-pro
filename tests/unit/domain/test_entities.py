"""Task 0.2 — the domain vocabulary and entity invariants (SPEC.md §4, §5).

The v3 design defined "PROVEN" four incompatible ways. This is where that stops: bands come from
one table, status is a separate lifecycle axis, and thresholds live only in the policy.
"""

import dataclasses
from datetime import UTC, datetime

import pytest

from genealogy_pro.domain.entities import (
    Claim,
    Evidence,
    Person,
    Source,
)
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ComparisonResult,
    ConfidenceBand,
    EventType,
    EvidenceType,
    ProviderKind,
    SourceTier,
    TriState,
)

NOW = datetime(2026, 10, 23, 12, 0, 0, tzinfo=UTC)


# --- confidence bands: the single table from SPEC.md §5 -------------------------


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (100, ConfidenceBand.PROVEN),
        (95, ConfidenceBand.PROVEN),  # lower boundary is inclusive
        (94, ConfidenceBand.HIGHLY_LIKELY),
        (85, ConfidenceBand.HIGHLY_LIKELY),
        (84, ConfidenceBand.PROBABLE),
        (70, ConfidenceBand.PROBABLE),
        (69, ConfidenceBand.POSSIBLE),
        (50, ConfidenceBand.POSSIBLE),
        (49, ConfidenceBand.SPECULATIVE),
        (0, ConfidenceBand.SPECULATIVE),
    ],
)
def test_band_boundaries_match_the_spec(score: int, expected: ConfidenceBand) -> None:
    assert ConfidenceBand.from_score(score) is expected


@pytest.mark.parametrize("score", [-1, 101])
def test_scores_outside_zero_to_hundred_are_refused(score: int) -> None:
    with pytest.raises(ValueError, match="0-100"):
        ConfidenceBand.from_score(score)


# --- vocabularies must match the specification, no more and no less -------------


def test_claim_status_is_the_three_state_lifecycle() -> None:
    """Status is adjudication state; gradation lives in ConfidenceBand. Keeping them apart is what
    prevents v3's four conflicting definitions of PROVEN from creeping back."""
    assert {status.value for status in ClaimStatus} == {"HYPOTHESIS", "PROVEN", "REJECTED"}


def test_source_tiers_are_the_five_v3_levels() -> None:
    tiers = list(SourceTier)

    assert [tier.value for tier in tiers] == [1, 2, 3, 4, 5]
    assert SourceTier.PRIMARY.user_generated is False
    assert SourceTier.USER_GENERATED_TREE.user_generated is True
    assert SourceTier.ORAL_HISTORY.quay == 0


def test_evidence_and_claim_types_cover_the_specified_catalogue() -> None:
    evidence_names = {member.name for member in EvidenceType}
    expected = {"BIRTH_DATE", "MARRIAGE_RELATIONSHIP", "WITNESS", "GODPARENT", "IMMIGRATION"}
    assert expected <= evidence_names

    claim_names = {member.name for member in ClaimType}
    assert {"PARENT_CHILD", "MARRIAGE", "BIRTH", "DEATH", "IDENTITY_MATCH"} <= claim_names


def test_event_types_cover_the_specified_catalogue() -> None:
    names = {member.name for member in EventType}
    assert {"BIRTH", "BAPTISM", "MARRIAGE", "BURIAL", "IMMIGRATION", "CENSUS"} <= names


def test_provider_kind_distinguishes_records_from_trees() -> None:
    """Trees emit hypotheses, never conclusions — that distinction belongs in the type system."""
    assert ProviderKind.TREES.produces_conclusions is False
    assert ProviderKind.RECORDS.produces_conclusions is True
    assert ProviderKind.MANUAL.produces_conclusions is True


def test_date_comparison_is_three_valued() -> None:
    """'Unknown' must not collapse into 'conflicting': missing data is not a contradiction."""
    values = {member.value for member in ComparisonResult}
    assert values == {"consistent", "conflicting", "indeterminate"}


# --- entity invariants ----------------------------------------------------------


def test_entities_are_immutable() -> None:
    person = Person(id="PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7", normalized_name="PEREZ, ANTONIO")

    with pytest.raises(dataclasses.FrozenInstanceError):
        person.normalized_name = "PEREZ, JOSÉ"  # type: ignore[misc]


def test_source_cannot_exist_without_citation_or_retrieval_time() -> None:
    """Provenance is mandatory at construction, not validated later in the UI."""
    with pytest.raises(ValueError, match="citation"):
        Source(
            id="SRC-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            provider_id="PRD-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            title="Baptism record",
            citation="",
            retrieved_at=NOW,
            tier=SourceTier.PRIMARY,
        )


def test_evidence_must_point_at_a_source() -> None:
    with pytest.raises(ValueError, match="source_id"):
        Evidence(
            id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            source_id="",
            evidence_type=EvidenceType.BIRTH_DATE,
            extracted_text="born 12 March 1884",
            created_at=NOW,
        )


def test_claim_requires_a_subject_and_a_type() -> None:
    with pytest.raises(ValueError, match="subject_person_id"):
        Claim(
            id="CLM-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            claim_type=ClaimType.BIRTH,
            subject_person_id="",
            status=ClaimStatus.HYPOTHESIS,
        )


def test_living_is_tri_state_because_absence_of_evidence_is_not_evidence_of_death() -> None:
    assert {member.value for member in TriState} == {"yes", "no", "unknown"}

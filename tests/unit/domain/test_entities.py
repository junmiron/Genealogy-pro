"""Task 0.2 — the domain vocabulary and entity invariants (SPEC.md §4, §5).

The v3 design defined "PROVEN" four incompatible ways. This is where that stops: bands come from
one table, status is a separate lifecycle axis, and thresholds live only in the policy.
"""

import dataclasses
from datetime import UTC, datetime

import pytest

from genealogy_pro.domain import enums as domain_enums
from genealogy_pro.domain.entities import (
    Claim,
    ContradictionResolution,
    Evidence,
    Hypothesis,
    MediaLink,
    MediaObject,
    Person,
    ProposedEvidence,
    ResearchQuestion,
    Source,
)
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ComparisonResult,
    ConfidenceBand,
    EventType,
    EvidenceType,
    ProposalStatus,
    ProviderKind,
    ResolutionOutcome,
    ScoreComponent,
    SourceTier,
    TriState,
)
from genealogy_pro.domain.ids import IdPrefix, new_id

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


@pytest.mark.parametrize(
    ("band", "lower_bound"),
    [
        (ConfidenceBand.PROVEN, 95),
        (ConfidenceBand.HIGHLY_LIKELY, 85),
        (ConfidenceBand.PROBABLE, 70),
        (ConfidenceBand.POSSIBLE, 50),
        (ConfidenceBand.SPECULATIVE, 0),
    ],
)
def test_each_band_can_be_asked_for_its_own_lower_bound(
    band: ConfidenceBand, lower_bound: int
) -> None:
    """`evidence/policy.py` has to express "score >= 95" without writing 95 down. Reading the floor
    back off this table is what keeps SPEC §5's single copy of the number single."""
    assert band.lower_bound == lower_bound


@pytest.mark.parametrize("band", list(ConfidenceBand))
def test_a_lower_bound_always_derives_the_band_it_came_from(band: ConfidenceBand) -> None:
    """Catches a boundary typo in either direction: if `proven` said 94 while the table said 95,
    the gate and the band would disagree by one point and no test elsewhere would notice."""
    assert ConfidenceBand.from_score(band.lower_bound) is band


def test_the_band_table_covers_every_band_exactly_once() -> None:
    """`lower_bound` reads this table, so a sixth band added without a row would raise ``KeyError``
    at the worst possible moment -- while explaining somebody's conclusion."""
    rows = [band for _, band in domain_enums._BAND_LOWER_BOUNDS]

    assert len(rows) == len(ConfidenceBand)
    assert set(rows) == set(ConfidenceBand)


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


def test_score_components_are_the_five_named_in_spec_5() -> None:
    """These strings are stored in `claim_score_component.component` and the confidence policy is
    keyed by them, so a rename here is a data migration -- not a refactor."""
    assert [component.value for component in ScoreComponent] == [
        "source_quality",
        "independence",
        "corroboration",
        "consistency",
        "event_proximity",
    ]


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


def test_only_authoritative_tiers_can_establish_proof_on_their_own() -> None:
    """SPEC §5: a user-contributed tree or an oral tradition never satisfies `PROVEN` alone.

    The rule is stated per tier here so that adding a sixth tier forces the question -- is this
    something a lineage can be proven from? -- instead of inheriting `True` silently.
    """
    assert [tier.can_alone_establish_proof for tier in SourceTier] == [
        True,  # PRIMARY
        True,  # SECONDARY
        True,  # CONTEMPORARY_NARRATIVE
        False,  # USER_GENERATED_TREE
        False,  # ORAL_HISTORY
    ]


def test_a_band_table_with_a_hole_falls_through_loudly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unreachable while the table spans 0--100, which is exactly why it is tested.

    Trim the bottom row and `from_score(37)` would return ``None`` into a field typed
    ``ConfidenceBand``: a policy edit would become a silent data-quality bug rather than a crash at
    the edit. The guard converts that into one loud sentence.
    """
    monkeypatch.setattr(domain_enums, "_BAND_LOWER_BOUNDS", ((95, ConfidenceBand.PROVEN),))

    with pytest.raises(AssertionError, match="fell through the band table"):
        ConfidenceBand.from_score(37)


def test_a_naive_retrieval_time_is_refused() -> None:
    """A timestamp without an offset means two machines will disagree about when it happened.

    Retrieval time decides `event_proximity`, so an ambiguous one moves a score depending on whose
    clock read it. Refusing at construction keeps the decision out of every later comparison.
    """
    with pytest.raises(ValueError, match="timezone-aware"):
        Source(
            id="SRC-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            provider_id="PRD-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            title="Baptism record",
            citation="AHCA, libro 12, f.47v",
            retrieved_at=datetime(2026, 10, 23, 12, 0),
            tier=SourceTier.PRIMARY,
        )


@pytest.mark.parametrize("confidence", [-1, 101])
def test_evidence_confidence_outside_zero_to_hundred_is_refused(confidence: int) -> None:
    """Both ends, because a transcription pipeline that overflows in one direction will do it in the
    other, and a stored 480 reads as certainty nobody claimed."""
    with pytest.raises(ValueError, match="0-100"):
        Evidence(
            id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            source_id="SRC-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            evidence_type=EvidenceType.BIRTH_DATE,
            extracted_text="born 12 March 1884",
            created_at=NOW,
            confidence=confidence,
        )


def test_evidence_confidence_may_be_left_unasserted() -> None:
    """Nothing stated is not the same claim as zero confidence, so `None` has to stay available."""
    evidence = Evidence(
        id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
        source_id="SRC-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text="born 12 March 1884",
        created_at=NOW,
    )

    assert evidence.confidence is None


def test_a_hypothesis_has_to_say_something() -> None:
    """Competing explanations are kept forever (SPEC §4); a blank one says nothing.

    Retaining alternatives is only useful if a reviewer can still read what each one claimed.
    """
    with pytest.raises(ValueError, match="statement"):
        Hypothesis(id="HYP-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7", statement="   ")


def test_a_research_question_has_to_ask_something() -> None:
    with pytest.raises(ValueError, match="question"):
        ResearchQuestion(id="RQV-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7", question="")


# --- media: a remote object has no hash yet ------------------------------------


def test_a_media_object_may_point_at_a_url_with_no_local_bytes() -> None:
    """A URL-only row is the normal shape for an imported photograph (ADR-014)."""
    media = MediaObject(
        id="MED-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
        mime_type="image/jpeg",
        url="https://example.org/photo.jpg",
    )

    assert media.path is None
    assert media.sha256 is None


def test_a_media_object_pointing_at_nothing_is_refused() -> None:
    """The schema refuses it too; this keeps the same mistake from reaching the insert."""
    with pytest.raises(ValueError, match="must point at a file or a URL"):
        MediaObject(id="MED-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7", mime_type="image/jpeg")


@pytest.mark.parametrize("sha256", ["", "abc", "a" * 63, "a" * 65])
def test_a_present_media_hash_must_be_a_full_content_address(sha256: str) -> None:
    """A truncated hash would sit in a column documented as a content address."""
    with pytest.raises(ValueError, match="64 characters"):
        MediaObject(
            id="MED-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            mime_type="image/jpeg",
            path="data/media/scan.jpg",
            sha256=sha256,
        )


def test_a_media_object_keeps_both_its_file_and_its_url() -> None:
    """Caching a download must not erase where the object came from."""
    media = MediaObject(
        id="MED-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
        mime_type="image/jpeg",
        path="data/media/photo.jpg",
        url="https://example.org/photo.jpg",
        sha256="b" * 64,
    )

    assert (media.path, media.url, media.sha256) == (
        "data/media/photo.jpg",
        "https://example.org/photo.jpg",
        "b" * 64,
    )


# --- media links: a photo belongs to exactly one subject (Task 1.7, ADR-015) -----


def test_a_media_link_names_exactly_one_owner() -> None:
    link = MediaLink(
        id="MLK-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
        media_id="MED-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
        person_id="PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
        role="depicts",
    )
    assert link.claim_id is None


@pytest.mark.parametrize(
    ("person_id", "claim_id"),
    [(None, None), ("PER-x", "CLM-x")],
    ids=["no-owner", "two-owners"],
)
def test_a_media_link_without_exactly_one_owner_is_refused(
    person_id: str | None, claim_id: str | None
) -> None:
    with pytest.raises(ValueError, match="exactly one owner"):
        MediaLink(
            id="MLK-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            media_id="MED-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            person_id=person_id,
            claim_id=claim_id,
            role="depicts",
        )


def test_a_media_link_must_say_how_the_media_relates() -> None:
    """A link with no role records an association whose meaning nobody can reconstruct."""
    with pytest.raises(ValueError, match="role"):
        MediaLink(
            id="MLK-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            media_id="MED-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            person_id="PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",
            role="  ",
        )


# ---------------------------------------------------------------- entity invariants


def test_a_proposal_without_text_is_not_reviewable() -> None:
    """An empty extract cannot be judged: the reviewer would be deciding on nothing."""
    with pytest.raises(ValueError, match="no text"):
        ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=new_id(IdPrefix.SOURCE),
            subject_person_id=new_id(IdPrefix.PERSON),
            claim_type=ClaimType.BIRTH.value,
            extracted_text="",
            model_id="qwen2.5-7b-instruct",
            prompt_hash="a" * 64,
        )


def test_a_proposal_must_name_the_model_that_made_it() -> None:
    """SPEC §6 rule 5: a suggestion whose model is unknown cannot be reproduced or re-run."""
    with pytest.raises(ValueError, match="name the model"):
        ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=new_id(IdPrefix.SOURCE),
            subject_person_id=new_id(IdPrefix.PERSON),
            claim_type=ClaimType.BIRTH.value,
            extracted_text="nació el 3 de enero de 1884",
            model_id="",
            prompt_hash="a" * 64,
        )


def test_confidence_outside_zero_to_hundred_is_refused() -> None:
    """A band outside 0..100 would be shown to a reviewer as a meaningless percentage."""
    for bad in (-1, 101, 1000):
        with pytest.raises(ValueError, match=r"0\.\.100"):
            ProposedEvidence(
                id=new_id(IdPrefix.PROPOSAL),
                source_id=new_id(IdPrefix.SOURCE),
                subject_person_id=new_id(IdPrefix.PERSON),
                claim_type=ClaimType.BIRTH.value,
                extracted_text="nació el 3 de enero de 1884",
                model_id="qwen2.5-7b-instruct",
                prompt_hash="a" * 64,
                confidence=bad,
            )
    # The ends of the range are legal, and None means "the model gave no number".
    for good in (0, 100, None):
        proposal = ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=new_id(IdPrefix.SOURCE),
            subject_person_id=new_id(IdPrefix.PERSON),
            claim_type=ClaimType.BIRTH.value,
            extracted_text="nació el 3 de enero de 1884",
            model_id="qwen2.5-7b-instruct",
            prompt_hash="a" * 64,
            confidence=good,
        )
        assert proposal.confidence == good


def test_a_decided_proposal_without_a_timestamp_is_refused() -> None:
    """A decision with no time cannot be placed in the audit trail (SPEC §4)."""
    for status in (ProposalStatus.ACCEPTED, ProposalStatus.REJECTED):
        with pytest.raises(ValueError, match="decision timestamp"):
            ProposedEvidence(
                id=new_id(IdPrefix.PROPOSAL),
                source_id=new_id(IdPrefix.SOURCE),
                subject_person_id=new_id(IdPrefix.PERSON),
                claim_type=ClaimType.BIRTH.value,
                extracted_text="nació el 3 de enero de 1884",
                model_id="qwen2.5-7b-instruct",
                prompt_hash="a" * 64,
                status=status,
                decided_at=None,
            )


def test_an_accepted_proposal_must_point_at_the_claim_it_created() -> None:
    """Acceptance without an outcome is exactly how an untraceable conclusion is born."""
    with pytest.raises(ValueError, match="claim it created"):
        ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=new_id(IdPrefix.SOURCE),
            subject_person_id=new_id(IdPrefix.PERSON),
            claim_type=ClaimType.BIRTH.value,
            extracted_text="nació el 3 de enero de 1884",
            model_id="qwen2.5-7b-instruct",
            prompt_hash="a" * 64,
            status=ProposalStatus.ACCEPTED,
            decided_at=datetime(2026, 10, 31, tzinfo=UTC),
            result_claim_id=None,
        )


def test_display_name_falls_back_when_a_name_is_partial() -> None:
    """SPEC §11's rule about uncovered guards, applied to the property the queue and the API use.

    A record with only a surname is common in parish registers; the label must not become "None"
    or an empty string in the review queue.
    """
    only_surname = Person(id=new_id(IdPrefix.PERSON), normalized_name="nuñez", surname="Núñez")
    only_given = Person(id=new_id(IdPrefix.PERSON), normalized_name="aurora", given_name="Aurora")
    full = Person(
        id=new_id(IdPrefix.PERSON),
        normalized_name="nunez, aurora",
        given_name="Aurora",
        surname="Núñez",
    )

    assert only_surname.display_name == "Núñez"
    assert only_given.display_name == "Aurora"
    assert full.display_name == "Aurora Núñez"


def test_a_resolution_written_as_a_plain_string_is_coerced_or_refused() -> None:
    """Storage hands back a TEXT column; the object still has to be the enum.

    A resolution whose outcome is a word nobody recognises would score with a number the policy
    never defined, so construction names the vocabulary rather than accepting the stray string.
    """
    reconciled = ContradictionResolution(outcome="reconciled")
    assert reconciled.outcome is ResolutionOutcome.RECONCILED

    try:
        ContradictionResolution(outcome="split_the_difference")
    except ValueError as exc:
        assert "is not a ResolutionOutcome" in str(exc)
        assert "reconciled" in str(exc)
    else:
        raise AssertionError("an unknown outcome should never be accepted")

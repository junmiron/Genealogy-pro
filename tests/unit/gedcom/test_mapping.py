"""GEDCOM-to-domain mapping tests (Task 1.5, slice 5).

Mapping is pure, so these tests read drafts directly: what each record means before any row is
written. The importer's own guarantees (idempotency, no-op re-import) belong to slice 7.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import Provider
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    EvidenceType,
    LineageRole,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix
from genealogy_pro.gedcom.mapping import (
    ClaimDraft,
    IdFactory,
    ImportContext,
    MappedImport,
    SourceKey,
    map_import,
    provider_name,
    tree_provider,
)
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.repair import FindingCode, FindingSeverity
from genealogy_pro.gedcom.tokenizer import tokenize

FIXTURE = (
    Path(__file__).parents[3]
    / "tests"
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)

MOMENT = datetime(2026, 10, 27, 12, 0, tzinfo=UTC)
SHA256 = "a" * 64


@pytest.fixture
def ids() -> IdFactory:
    """Deterministic ids, so a draft can be asserted field by field."""
    counter: Iterator[int] = itertools.count(1)
    return lambda prefix: f"{prefix.value}-{next(counter)}"


def _mapped(
    text: str,
    ids: IdFactory,
    *,
    file_name: str = "sample.ged",
    sha256: str = SHA256,
) -> MappedImport:
    parsed = parse(tokenize(text.encode("utf-8")))
    provider = tree_provider(provider_name(parsed), id_factory=ids)
    context = ImportContext(
        provider=provider,
        file_sha256=sha256,
        file_name=file_name,
        retrieved_at=MOMENT,
    )
    return map_import(parsed, context, id_factory=ids)


def _codes(mapped: MappedImport) -> list[FindingCode]:
    return [finding.code for finding in mapped.findings]


def _claims_of(mapped: MappedImport, claim_type: ClaimType) -> list[ClaimDraft]:
    return [draft for draft in mapped.claims if draft.claim.claim_type is claim_type]


# ------------------------------------------------------------------ the build-target fixture


def test_the_fixture_maps_every_person_with_names_verbatim(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)

    assert [draft.record_id for draft in mapped.people] == ["I1", "I2", "I3"]
    jose, maria, ana = (draft.person for draft in mapped.people)
    assert jose.normalized_name == "José /Fouron Bar/"
    assert (jose.given_name, jose.surname, jose.sex) == ("José", "Fouron Bar", "M")
    assert (maria.given_name, maria.surname) == ("María", "Pérez Seoane")
    assert (ana.given_name, ana.surname) == ("Ana", "García López")


def test_index_years_come_from_the_event_date_and_only_when_readable(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)
    jose, maria, ana = (draft.person for draft in mapped.people)

    assert (jose.birth_year, jose.death_year) == (1910, 1980)  # ABT 1910 keeps its stated year
    assert (maria.birth_year, maria.death_year) == (1915, None)
    assert (ana.birth_year, ana.death_year) == (1940, None)


def test_a_married_surname_becomes_a_variant_and_never_a_second_person(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)
    variants = {draft.record_id: draft.name_variants for draft in mapped.people}

    assert variants["I2"] == (mapped.people[1].name_variants[0],)
    assert [(v.variant_name, v.kind) for v in variants["I2"]] == [("López", "married")]
    assert variants["I1"] == variants["I3"] == ()


def test_a_married_surname_nested_under_name_is_read_as_a_variant(ids: IdFactory) -> None:
    """MyHeritage writes `_MARNM` below `NAME`, not as its own level-1 tag.

    The real sample nests it: `1 NAME Susana Maria /Lubieniecki/` then `2 _MARNM Miron`. A reader
    that only looks for level-1 tags loses every married surname in the file, and SPEC §4 requires
    both surnames to stay searchable.
    """
    mapped = _mapped("0 @I1@ INDI\n1 _UID a\n1 NAME Susana /Lubieniecki/\n2 _MARNM Miron", ids)
    (person,) = mapped.people

    assert [(v.variant_name, v.kind) for v in person.name_variants] == [("Miron", "married")]


def test_a_married_surname_stated_both_ways_is_recorded_once(ids: IdFactory) -> None:
    """A file that carries `_MARNM` under the name and as a top-level tag yields one variant."""
    mapped = _mapped(
        "0 @I1@ INDI\n1 _UID a\n1 NAME Susana /Lubieniecki/\n2 _MARNM Miron\n1 _MARNM Miron",
        ids,
    )
    (person,) = mapped.people

    assert [(v.variant_name, v.kind) for v in person.name_variants] == [("Miron", "married")]


def test_event_claims_keep_the_raw_date_and_place_as_hypotheses(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)
    births = _claims_of(mapped, ClaimType.BIRTH)

    assert [(c.claim.event_date, c.claim.value) for c in births] == [
        ("ABT 1910", "Buenos Aires, Argentina"),
        ("12 MAR 1915", "A Coruña, Galicia, Spain"),
        ("8 SEP 1940", None),
    ]
    assert all(c.claim.status is ClaimStatus.HYPOTHESIS for c in mapped.claims)
    assert all(c.evidence_type is EvidenceType.BIRTH_DATE for c in births)


def test_a_family_yields_one_parent_child_claim_per_child_plus_one_marriage(
    ids: IdFactory,
) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)
    parent_child = _claims_of(mapped, ClaimType.PARENT_CHILD)
    marriages = _claims_of(mapped, ClaimType.MARRIAGE)

    assert len(parent_child) == 1  # only F1 names a CHIL; F2 names I3 as the wife
    assert len(marriages) == 2
    roles = {(role.person_id, role.role) for role in parent_child[0].roles}
    assert {role for _, role in roles} == {
        LineageRole.CHILD.value,
        LineageRole.FATHER.value,
        LineageRole.MOTHER.value,
    }


def test_the_marriage_claim_is_subject_husband_else_wife_and_carries_the_family_uid(
    ids: IdFactory,
) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)
    jose, _, ana = (draft.person for draft in mapped.people)
    first, second = _claims_of(mapped, ClaimType.MARRIAGE)

    assert first.claim.subject_person_id == jose.id
    assert (first.claim.event_date, first.claim.value) == (
        "1 JUN 1935",
        "Buenos Aires, Argentina",
    )
    assert [(role.role) for role in first.roles] == ["husband", "wife"]
    assert first.external_refs == (first.external_refs[0],)
    assert first.external_refs[0].tag == "_UID"
    # F2 has no MARR block: the claim says so by staying empty rather than borrowing a date.
    assert second.claim.subject_person_id == jose.id
    assert (second.claim.event_date, second.claim.value) == (None, None)
    assert [role.person_id for role in second.roles] == [jose.id, ana.id]


def test_places_are_collected_once_for_the_resolution_queue(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)

    assert mapped.place_candidates == (
        "A Coruña, Galicia, Spain",
        "Buenos Aires, Argentina",
    )


def test_the_file_is_a_t4_source_identified_by_its_content_hash(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids, file_name="export.ged")
    source = mapped.tree_source.source

    assert source.tier is SourceTier.USER_GENERATED_TREE
    assert source.title == "GEDCOM export from MyHeritage (GEDCOM 5.5.1)"
    assert "export.ged" in source.citation
    assert SHA256 in source.citation
    assert mapped.tree_source.external_refs[0].tag == "export_sha256"
    assert mapped.tree_source.external_refs[0].value == SHA256
    assert mapped.tree_source.key == SourceKey()


def test_a_sour_record_becomes_a_t4_source_with_its_own_text(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)
    (record_source,) = mapped.sources
    source = record_source.source

    assert record_source.key == SourceKey(record_id="S1")
    assert source.title == "Civil registry of Buenos Aires, Argentina"
    assert source.citation == (
        "Civil registry of Buenos Aires, Argentina; author: Registro Nacional de las Personas;"
        " published: 1951"
    )
    assert source.created_or_published == "1951"
    assert source.tier is SourceTier.USER_GENERATED_TREE
    assert record_source.external_refs[0].value == "eeeeeeee-ffff-4aaa-8bbb-cccccccccccc"


def test_a_record_level_citation_lands_on_every_claim_with_its_quay(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)
    jose_birth = _claims_of(mapped, ClaimType.BIRTH)[0]
    (jose_death,) = _claims_of(mapped, ClaimType.DEATH)

    assert [support.source for support in jose_birth.supports] == [
        SourceKey(),
        SourceKey(record_id="S1"),
    ]
    citation = jose_birth.supports[1]
    assert citation.extracted_text == "Civil registry entry for the individual"
    assert citation.quality == 3
    assert citation.note == citation.extracted_text
    assert jose_death.supports[1].quality == 3


def test_the_tree_extract_quotes_the_block_verbatim(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)
    jose_birth = _claims_of(mapped, ClaimType.BIRTH)[0]

    assert jose_birth.supports[0].extracted_text == (
        "1 BIRT\n2 DATE ABT 1910\n2 PLAC Buenos Aires, Argentina"
    )


def test_an_obje_record_becomes_a_url_carrying_media_object(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)
    (draft,) = mapped.media

    assert draft.record_id == "O1"
    assert draft.media.url == "https://www.myheritage.com/photos/00000000.jpg"
    assert draft.media.path is None
    assert draft.media.sha256 is None  # nothing fetched, so nothing to hash (ADR-014)
    assert draft.media.mime_type == "image/jpeg"
    assert draft.external_refs[0].tag == "_UID"


def test_only_a_record_without_a_uid_is_flagged_in_the_fixture(ids: IdFactory) -> None:
    mapped = _mapped(FIXTURE.read_text(encoding="utf-8-sig"), ids)

    assert _codes(mapped) == [FindingCode.RECORD_WITHOUT_UID]
    (finding,) = mapped.findings
    assert finding.severity is FindingSeverity.WARNING
    assert "I3" in finding.message


def test_a_source_without_a_uid_says_it_is_matched_by_its_text(ids: IdFactory) -> None:
    mapped = _mapped("0 @S1@ SOUR\n1 DATA\n2 TEXT Parish register", ids)

    (finding,) = mapped.findings
    assert finding.code is FindingCode.RECORD_WITHOUT_UID
    assert "by its own text" in finding.message


def test_a_media_record_without_a_uid_says_it_is_matched_by_its_url(ids: IdFactory) -> None:
    mapped = _mapped("0 @O1@ OBJE\n1 FILE https://example.org/a.jpg", ids)

    (finding,) = mapped.findings
    assert finding.code is FindingCode.RECORD_WITHOUT_UID
    assert "by its URL" in finding.message


# ------------------------------------------------------------------ the traps, one at a time


def test_the_producer_comes_from_head_sour_and_never_becomes_a_source(ids: IdFactory) -> None:
    text = "0 HEAD\n1 SOUR MyHeritage\n0 @I1@ INDI\n1 NAME A /X/"
    mapped = _mapped(text, ids)

    assert mapped.provider.name == "MyHeritage"
    assert mapped.provider.kind is ProviderKind.TREES
    assert mapped.sources == ()  # the producer is not a document


def test_a_file_without_a_head_gets_an_unknown_provider(ids: IdFactory) -> None:
    mapped = _mapped("0 @I1@ INDI\n1 NAME A /X/", ids)

    assert mapped.provider.name == "Unknown"


def test_competing_birth_blocks_stay_separate_claims(ids: IdFactory) -> None:
    text = (
        "0 @I1@ INDI\n"
        "1 NAME A /X/\n"
        "1 BIRT\n2 DATE 1 JAN 1900\n2 PLAC Ourense\n"
        "1 BIRT\n2 DATE 2 FEB 1901\n2 PLAC Vigo"
    )
    mapped = _mapped(text, ids)

    assert [(c.claim.event_date, c.claim.value) for c in _claims_of(mapped, ClaimType.BIRTH)] == [
        ("1 JAN 1900", "Ourense"),
        ("2 FEB 1901", "Vigo"),
    ]


def test_a_residence_block_maps_to_a_residence_claim(ids: IdFactory) -> None:
    mapped = _mapped("0 @I1@ INDI\n1 NAME A /X/\n1 RESI\n2 PLAC Vigo, Galicia", ids)
    (residence,) = _claims_of(mapped, ClaimType.RESIDENCE)

    assert residence.claim.value == "Vigo, Galicia"
    assert residence.evidence_type is EvidenceType.RESIDENCE


def test_an_event_tag_outside_the_mapped_set_is_preserved_not_claimed(ids: IdFactory) -> None:
    mapped = _mapped("0 @I1@ INDI\n1 NAME A /X/\n1 OCCU Carpenter", ids)

    assert mapped.claims == ()


def test_an_individual_without_a_name_is_reported_and_skipped(ids: IdFactory) -> None:
    mapped = _mapped("0 @I1@ INDI\n1 _UID x\n1 SEX M", ids)

    assert mapped.people == ()
    assert _codes(mapped) == [FindingCode.RECORD_WITHOUT_NAME]
    assert mapped.findings[0].severity is FindingSeverity.ERROR


def test_an_unreadable_date_keeps_the_claim_and_flags_the_year(ids: IdFactory) -> None:
    text = "0 @I1@ INDI\n1 _UID x\n1 NAME A /X/\n1 BIRT\n2 DATE sometime in spring"
    mapped = _mapped(text, ids)
    (person,) = mapped.people

    assert person.person.birth_year is None
    (claim,) = mapped.claims
    assert claim.claim.event_date == "sometime in spring"
    assert _codes(mapped) == [FindingCode.UNPARSED_DATE]
    assert mapped.findings[0].detail == "sometime in spring"


def test_a_family_without_a_usable_spouse_is_reported_and_skipped(ids: IdFactory) -> None:
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n"
        "0 @F1@ FAM\n1 CHIL @I1@\n1 HUSB @I9@"  # dangling: no such individual
    )
    mapped = _mapped(text, ids)

    assert mapped.claims == ()
    assert _codes(mapped) == [FindingCode.FAMILY_WITHOUT_SPOUSE]
    assert mapped.findings[0].severity is FindingSeverity.ERROR
    assert "1 child link(s)" in mapped.findings[0].message


def test_a_quay_outside_zero_to_three_is_an_error_and_asserts_nothing(ids: IdFactory) -> None:
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n1 BIRT\n2 DATE 1 JAN 1900\n"
        "1 SOUR @S1@\n2 QUAY 7\n"
        "0 @S1@ SOUR\n1 _UID b\n1 DATA\n2 TEXT Registry"
    )
    mapped = _mapped(text, ids)
    (claim,) = mapped.claims

    assert claim.supports[1].quality is None
    assert _codes(mapped) == [FindingCode.INVALID_QUAY]
    assert mapped.findings[0].severity is FindingSeverity.ERROR


def test_a_citation_inside_an_event_block_supports_that_event_only(ids: IdFactory) -> None:
    """`1 BIRT ... 2 SOUR @S1@` cites the baptism, not the death (mapping doc §3, Task 1.16).

    The exporter writes citations where the format puts them -- on the event. A reader that only
    looks at record level would fold the citation into the block's raw text and lose its QUAY, so
    an export round trip silently downgrades a rated document to unquoted text.
    """
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n"
        "1 BIRT\n2 DATE 12 MAR 1915\n2 PLAC Ourense\n2 SOUR @S1@\n3 QUAY 3\n3 TEXT Register entry\n"
        "1 DEAT\n2 DATE 5 JUN 1980\n"
        "0 @S1@ SOUR\n1 _UID b\n1 DATA\n2 TEXT Parish register"
    )
    mapped = _mapped(text, ids)
    birth, death = mapped.claims

    assert [support.quality for support in birth.supports] == [None, 3]
    assert birth.supports[1].extracted_text == "Register entry"
    assert len(death.supports) == 1  # the baptism's document says nothing about the death


def test_an_event_block_extract_keeps_its_own_lines_and_not_the_citations(ids: IdFactory) -> None:
    """The extract is what the event says; the citing document is a separate row, not a repeat."""
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n"
        "1 BIRT\n2 DATE 12 MAR 1915\n2 SOUR @S1@\n3 TEXT Register entry\n"
        "0 @S1@ SOUR\n1 _UID b\n1 DATA\n2 TEXT Parish register"
    )
    mapped = _mapped(text, ids)
    (claim,) = mapped.claims

    assert claim.supports[0].extracted_text == "1 BIRT\n2 DATE 12 MAR 1915"
    assert "SOUR" not in claim.supports[0].extracted_text


def test_a_citation_in_a_marriage_block_supports_the_marriage_not_the_child(
    ids: IdFactory,
) -> None:
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n"
        "0 @I2@ INDI\n1 _UID b\n1 NAME B /Y/\n"
        "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n1 CHIL @I1@\n"
        "1 MARR\n2 DATE 1 JUN 1935\n2 SOUR @S1@\n3 QUAY 2\n3 TEXT Wedding notice\n"
        "0 @S1@ SOUR\n1 _UID c\n1 DATA\n2 TEXT Civil registry"
    )
    mapped = _mapped(text, ids)
    marriage = next(d for d in mapped.claims if d.claim.claim_type is ClaimType.MARRIAGE)
    parentage = next(d for d in mapped.claims if d.claim.claim_type is ClaimType.PARENT_CHILD)

    assert any(s.quality == 2 for s in marriage.supports)
    assert not any(s.quality == 2 for s in parentage.supports)


def test_a_dangling_source_pointer_is_skipped_and_was_already_named_by_the_parser(
    ids: IdFactory,
) -> None:
    text = "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n1 BIRT\n2 DATE 1 JAN 1900\n1 SOUR @S9@"
    mapped = _mapped(text, ids)

    (claim,) = mapped.claims
    assert [support.source for support in claim.supports] == [SourceKey()]
    assert mapped.sources == ()


def test_an_inline_source_text_becomes_a_real_source_and_a_citation(ids: IdFactory) -> None:
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n1 BIRT\n2 DATE 1 JAN 1900\n"
        "1 SOUR Parish register of Ourense"
    )
    mapped = _mapped(text, ids)
    (source,) = mapped.sources
    (claim,) = mapped.claims

    assert source.key == SourceKey(description="Parish register of Ourense")
    assert source.source.title == "Parish register of Ourense"
    assert source.source.tier is SourceTier.USER_GENERATED_TREE
    assert claim.supports[1].source == source.key
    assert claim.supports[1].extracted_text == "1 SOUR Parish register of Ourense"


def test_two_records_citing_one_inline_source_share_it(ids: IdFactory) -> None:
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n1 SOUR One register\n"
        "0 @I2@ INDI\n1 _UID b\n1 NAME B /Y/\n1 SOUR One register"
    )
    mapped = _mapped(text, ids)

    assert len(mapped.sources) == 1


def test_media_mime_falls_back_to_the_suffix_then_to_a_labelled_guess(ids: IdFactory) -> None:
    text = (
        "0 @O1@ OBJE\n1 _UID a\n1 FILE https://example.org/scan.png\n"
        "0 @O2@ OBJE\n1 _UID b\n1 FILE https://example.org/scan\n"
        "0 @O3@ OBJE\n1 _UID c\n1 FILE https://example.org/document.PDF?v=2"
    )
    mapped = _mapped(text, ids)

    assert [draft.media.mime_type for draft in mapped.media] == [
        "image/png",
        "application/octet-stream",
        "application/pdf",
    ]


def test_a_stated_form_wins_over_the_suffix_guess(ids: IdFactory) -> None:
    text = "0 @O1@ OBJE\n1 _UID a\n1 FILE https://example.org/photo.jpg\n2 FORM image/webp"
    mapped = _mapped(text, ids)

    (draft,) = mapped.media
    assert draft.media.mime_type == "image/webp"


def test_a_media_record_without_a_file_is_reported_and_skipped(ids: IdFactory) -> None:
    mapped = _mapped("0 @O1@ OBJE\n1 _UID a\n1 _PHOTO_RIN 1", ids)

    assert mapped.media == ()
    assert _codes(mapped) == [FindingCode.MEDIA_WITHOUT_FILE]


def test_an_inline_obje_under_a_person_becomes_a_media_object(ids: IdFactory) -> None:
    """MyHeritage writes photos inline; the block is a media object even without a record id."""
    text = (
        "0 @I1@ INDI\n"
        "1 _UID p\n"
        "1 NAME A /B/\n"
        "1 OBJE\n"
        "2 FORM image/jpeg\n"
        "2 FILE https://example.org/photo.jpg\n"
        "2 _PHOTO_RIN 7"
    )
    mapped = _mapped(text, ids)

    (draft,) = mapped.media
    assert draft.record_id == "I1"
    assert draft.media.url == "https://example.org/photo.jpg"
    assert draft.media.mime_type == "image/jpeg"
    assert draft.external_refs == ()  # the URL is the identity; an inline block has no _UID
    assert _codes(mapped) == []


def test_an_inline_obje_pointer_does_not_duplicate_the_record(ids: IdFactory) -> None:
    text = (
        "0 @O1@ OBJE\n1 _UID a\n1 FILE https://example.org/photo.jpg\n"
        "0 @I1@ INDI\n1 _UID p\n1 NAME A /B/\n1 OBJE @O1@\n"
    )
    mapped = _mapped(text, ids)

    (draft,) = mapped.media
    assert draft.record_id == "O1"
    assert draft.external_refs[0].value == "a"


def test_the_same_inline_url_is_one_media_object(ids: IdFactory) -> None:
    text = (
        "0 @I1@ INDI\n1 _UID p\n1 NAME A /B/\n"
        "1 OBJE\n2 FILE https://example.org/photo.jpg\n"
        "0 @I2@ INDI\n1 _UID q\n1 NAME C /D/\n"
        "1 OBJE\n2 FILE https://example.org/photo.jpg\n"
    )
    mapped = _mapped(text, ids)

    assert len(mapped.media) == 1


def test_an_inline_obje_without_a_file_is_reported_with_its_owner(ids: IdFactory) -> None:
    text = "0 @I1@ INDI\n1 _UID p\n1 NAME A /B/\n1 OBJE\n2 _PHOTO_RIN 1"
    mapped = _mapped(text, ids)

    assert mapped.media == ()
    (finding,) = mapped.findings
    assert finding.code is FindingCode.MEDIA_WITHOUT_FILE
    assert "I1" in finding.message


def test_a_level_zero_obje_without_a_record_id_is_still_mapped(ids: IdFactory) -> None:
    """A malformed `0 OBJE` has no record id, but its URL is still a usable identity."""
    mapped = _mapped("0 OBJE\n1 FILE https://example.org/a.jpg", ids)

    (draft,) = mapped.media
    assert draft.record_id == "OBJE"
    assert draft.media.url == "https://example.org/a.jpg"
    assert draft.external_refs == ()
    assert _codes(mapped) == []


def test_a_form_after_another_file_child_still_wins(ids: IdFactory) -> None:
    text = (
        "0 @O1@ OBJE\n1 _UID a\n1 FILE https://example.org/photo.jpg\n"
        "2 TITL A photo\n2 FORM image/webp"
    )
    mapped = _mapped(text, ids)

    (draft,) = mapped.media
    assert draft.media.mime_type == "image/webp"


def test_a_duplicate_record_id_keeps_the_first_copy(ids: IdFactory) -> None:
    text = "0 @I1@ INDI\n1 _UID a\n1 NAME First /X/\n0 @I1@ INDI\n1 _UID b\n1 NAME Second /X/"
    mapped = _mapped(text, ids)

    (person,) = mapped.people
    assert person.person.normalized_name == "First /X/"
    assert person.external_refs[0].value == "a"


def test_a_source_record_without_data_text_falls_back_to_its_label(ids: IdFactory) -> None:
    mapped = _mapped("0 @S1@ SOUR\n1 _UID a\n1 AUTHR Someone", ids)
    (source,) = mapped.sources

    assert source.source.title == "Source S1"
    assert source.source.citation == "Source S1; author: Someone"
    assert source.source.created_or_published is None


def test_a_person_without_sex_or_dates_states_nothing(ids: IdFactory) -> None:
    mapped = _mapped("0 @I1@ INDI\n1 _UID a\n1 NAME A /X/", ids)
    (person,) = mapped.people

    assert person.person.sex is None
    assert (person.person.birth_year, person.person.death_year) == (None, None)


def test_the_provider_is_a_tree_site_so_nothing_imported_can_be_proven(ids: IdFactory) -> None:
    provider = tree_provider("MyHeritage", id_factory=ids)

    assert provider.kind is ProviderKind.TREES
    assert provider.kind.produces_conclusions is False
    assert provider.id == f"{IdPrefix.PROVIDER.value}-1"


def test_a_missing_head_reports_no_producer(ids: IdFactory) -> None:
    parsed = parse(tokenize(b"0 @I1@ INDI\n1 NAME A /X/"))

    assert provider_name(parsed) == "Unknown"
    assert isinstance(tree_provider("Unknown", id_factory=ids), Provider)


# ------------------------------------------------------------------ edges the fixture lacks


def test_a_family_naming_only_one_parent_records_only_that_position(ids: IdFactory) -> None:
    """A single-parent record is common; the missing position must stay absent, not be guessed."""
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME Parent /X/\n"
        "0 @I2@ INDI\n1 _UID b\n1 NAME Child /Y/\n"
        "0 @F1@ FAM\n1 _UID c\n1 HUSB @I1@\n1 CHIL @I2@\n"
        "0 @F2@ FAM\n1 _UID d\n1 WIFE @I1@\n1 CHIL @I2@\n"
    )
    mapped = _mapped(text, ids)
    parent_children = _claims_of(mapped, ClaimType.PARENT_CHILD)
    marriages = _claims_of(mapped, ClaimType.MARRIAGE)

    assert [{role.role for role in draft.roles} for draft in parent_children] == [
        {LineageRole.CHILD.value, LineageRole.FATHER.value},
        {LineageRole.CHILD.value, LineageRole.MOTHER.value},
    ]
    assert [[role.role for role in draft.roles] for draft in marriages] == [
        ["husband"],
        ["wife"],
    ]


def test_a_citation_without_quay_asserts_no_quality(ids: IdFactory) -> None:
    """Absent means nothing was asserted, which is not the same as QUAY 0 (mapping doc §5)."""
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n1 BIRT\n2 DATE 1 JAN 1900\n1 SOUR @S1@\n"
        "0 @S1@ SOUR\n1 _UID b\n1 DATA\n2 TEXT Registry"
    )
    mapped = _mapped(text, ids)
    (claim,) = mapped.claims

    assert claim.supports[1].quality is None
    assert claim.supports[1].extracted_text == "1 SOUR @S1@"  # no TEXT: the pointer line itself


def test_a_non_numeric_quay_is_an_error_and_asserts_nothing(ids: IdFactory) -> None:
    text = (
        "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n1 BIRT\n2 DATE 1 JAN 1900\n"
        "1 SOUR @S1@\n2 QUAY strong\n"
        "0 @S1@ SOUR\n1 _UID b\n1 DATA\n2 TEXT Registry"
    )
    mapped = _mapped(text, ids)
    (claim,) = mapped.claims

    assert claim.supports[1].quality is None
    assert _codes(mapped) == [FindingCode.INVALID_QUAY]


def test_a_source_line_with_no_value_is_not_a_citation(ids: IdFactory) -> None:
    text = "0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n1 BIRT\n2 DATE 1 JAN 1900\n1 SOUR"
    mapped = _mapped(text, ids)
    (claim,) = mapped.claims

    assert [support.source for support in claim.supports] == [SourceKey()]


def test_duplicate_married_names_are_recorded_once(ids: IdFactory) -> None:
    mapped = _mapped("0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n1 _MARNM López\n1 _MARNM López", ids)
    (person,) = mapped.people

    assert [(v.variant_name, v.kind) for v in person.name_variants] == [("López", "married")]


def test_a_birth_block_with_only_a_place_derives_no_year(ids: IdFactory) -> None:
    """No DATE is not an unreadable date: nothing is flagged and no year is invented."""
    mapped = _mapped("0 @I1@ INDI\n1 _UID a\n1 NAME A /X/\n1 BIRT\n2 PLAC Vigo", ids)
    (person,) = mapped.people

    assert person.person.birth_year is None
    assert mapped.findings == ()


def test_a_source_record_with_data_but_no_text_falls_back_to_its_label(ids: IdFactory) -> None:
    mapped = _mapped("0 @S1@ SOUR\n1 _UID a\n1 DATA\n2 DATE 1 JAN 1900", ids)
    (source,) = mapped.sources

    assert source.source.title == "Source S1"

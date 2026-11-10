"""Place-string grammar and offline resolution (SPEC.md §4, §7 — Task 0.5).

Two properties matter here and each has a test that would fail loudly if broken:

* nothing meaning "unknown" may become a place (a joinable parish called *Unknown* would fuse every
  unrecorded birthplace into one cluster), and
* a resolver never picks between candidates — ambiguity is returned whole for the review queue.
"""

from __future__ import annotations

from types import MappingProxyType

import pytest

from genealogy_pro.domain.enums import TriState
from genealogy_pro.domain.places import (
    AmbiguousPlaces,
    JurisdictionAssertion,
    PlaceCandidate,
    PlaceKey,
    ResolvedPlace,
    contains_ancestor,
)
from genealogy_pro.normalization.places import (
    DEFAULT_CATALOG,
    DEFAULT_PLACE_LEVELS,
    CatalogEntry,
    CatalogPlaceResolver,
    ParsedPlace,
    PlaceLevelVocabulary,
    parse_place_string,
)

# --------------------------------------------------------------------------- reading a place string


def test_gedcom_order_is_kept_most_specific_first() -> None:
    parsed = parse_place_string("San Xoán, Cambados, Pontevedra, Galicia, España")
    assert parsed.labels == ("San Xoán", "Cambados", "Pontevedra", "Galicia", "España")
    assert parsed.raw == "San Xoán, Cambados, Pontevedra, Galicia, España"


def test_the_raw_string_is_never_rewritten() -> None:
    """The researcher compares the app's reading against the page; folding is for matching only."""
    raw = "  Ribeira ,   A Coruña ,   Galicia "
    parsed = parse_place_string(raw)
    assert parsed.raw == raw.strip()
    assert parsed.labels == ("Ribeira", "A Coruña", "Galicia")


def test_inner_whitespace_is_collapsed_without_touching_the_words() -> None:
    parsed = parse_place_string("San Xoán   de  Coto, Cambados")
    assert parsed.labels[0] == "San Xoán de Coto"


@pytest.mark.parametrize(
    "raw",
    [
        "Ribeira > A Coruña > Galicia",
        "Ribeira\nA Coruña\nGalicia",
        "Ribeira; A Coruña; Galicia",
    ],
)
def test_hierarchy_separators_other_than_commas_are_read(raw: str) -> None:
    """Exports and transcripts write hierarchies with ">" or line breaks, not just GEDCOM commas."""
    assert parse_place_string(raw).labels == ("Ribeira", "A Coruña", "Galicia")


def test_a_blank_tier_is_dropped_and_reported_as_the_gap_it_is() -> None:
    """``Ribeira,, Galicia`` means the writer did not know the province — a gap, not a place."""
    parsed = parse_place_string("Ribeira,, Galicia")
    assert parsed.labels == ("Ribeira", "Galicia")
    assert any("empty tier removed" in note for note in parsed.notes)


def test_a_trailing_comma_is_punctuation_rather_than_a_missing_tier() -> None:
    """Reporting a gap that is only a stray comma would train the researcher to ignore the notes."""
    parsed = parse_place_string("Ribeira, Galicia,")
    assert parsed.labels == ("Ribeira", "Galicia")
    assert parsed.notes == ()


def test_trailing_map_coordinates_leave_the_label_alone() -> None:
    """GEDCOM allows ``;N 42°...`` after the last place; it is geometry, not part of the name."""
    parsed = parse_place_string("Ribeira, A Coruña;N 42° 35' 0\" ,W 8º 99' 0\"")
    assert parsed.labels[0] == "Ribeira"
    assert any("map coordinates" in note for note in parsed.notes)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "?",
        "n/a",
        "unknown",
        "Unknown Place",
        "desconocido",
        "Desconocida",
        "s/d",
        "no consta",
        "sin datos",
    ],
)
def test_a_marker_for_ignorance_never_becomes_a_place(raw: str) -> None:
    parsed = parse_place_string(raw)
    assert parsed.is_empty is True, f"{raw!r} must not yield a joinable place"


def test_an_unknown_tier_inside_a_chain_is_dropped_but_the_rest_survives() -> None:
    parsed = parse_place_string("San Xoán, desconocido, Galicia")
    assert parsed.labels == ("San Xoán", "Galicia")
    assert any("non-place token" in note for note in parsed.notes)


def test_nothing_given_is_empty_and_says_so() -> None:
    parsed = parse_place_string(None)
    assert parsed.is_empty is True
    assert parsed.raw == ""
    assert parsed.notes == ("no place given",)


# --------------------------------------------------------------------------- reading tiers


@pytest.mark.parametrize(
    ("component", "level"),
    [
        ("Parroquia de San Xoán", "parish"),
        ("Concello de Cambados", "municipality"),
        ("Provincia de Pontevedra", "province"),
        ("Partido de la Costa", "department"),
        ("Województwo pomorskie", "voivodeship"),
        ("Comune di Genova", "municipality"),
        ("Département du Finistère", "department"),
    ],
)
def test_a_tier_the_record_names_for_itself_is_captured(component: str, level: str) -> None:
    parsed = parse_place_string(component)
    assert parsed.components[0].level == level


@pytest.mark.parametrize("component", ["Pontevedra", "Cambados", "Genova"])
def test_a_bare_name_gets_no_level_from_its_position(component: str) -> None:
    """Position means different things in Spanish and Argentine strings; guessing invents one."""
    assert parse_place_string(f"San Xoán, {component}").components[1].level is None


def test_margin_abbreviations_are_understood() -> None:
    parsed = parse_place_string("Prov. de Ourense")
    assert parsed.components[0].level == "province"
    assert parsed.components[0].label == "Prov. de Ourense"  # the abbreviation itself is evidence


def test_a_pack_can_supply_its_own_vocabulary_without_touching_the_default() -> None:
    """SPEC §7: hierarchy names are pack data, and one pack must not change another's reading."""
    custom = PlaceLevelVocabulary(keywords=MappingProxyType({"obrzad": "ritual district"}))
    assert parse_place_string("Obrząd parafialny", vocabulary=custom).components[0].level == (
        "ritual district"
    )
    assert parse_place_string("Obrząd parafialny").components[0].level is None
    assert DEFAULT_PLACE_LEVELS.level_of("gmina") == "municipality"


# --------------------------------------------------------------------------- nothing ships resolved


def test_no_catalog_ships_with_the_engine() -> None:
    """Authority data belongs to packs (Task 1.8) and Wikidata (M3), never to the engine."""
    assert DEFAULT_CATALOG == ()
    result = CatalogPlaceResolver().resolve("Ribeira, Galicia")
    assert isinstance(result, PlaceCandidate)


def test_an_empty_catalog_keeps_every_place_as_a_visible_candidate() -> None:
    resolver = CatalogPlaceResolver(())
    candidate = resolver.resolve("San Xoán de Coto, Cambados, Pontevedra")
    assert isinstance(candidate, PlaceCandidate)
    assert candidate.raw == "San Xoán de Coto, Cambados, Pontevedra"
    assert "no catalog entry named" in (candidate.reason or "")


# --------------------------------------------------------------------------- catalog resolution

RIBEIRA_CORUNA = CatalogEntry(
    label="Ribeira",
    level="municipality",
    authority_id="Q41183",
    parents=(JurisdictionAssertion(parent_label="A Coruña", level="province"),),
)
RIBEIRA_PIQUIN = CatalogEntry(
    label="Ribeira de Piquín",
    level="municipality",
    authority_id="Q1645802",
    parents=(JurisdictionAssertion(parent_label="Lugo", level="province"),),
)
TWO_RIBEIRAS = CatalogEntry(
    label="Ribeira",
    level="settlement",
    authority_id=None,
    parents=(JurisdictionAssertion(parent_label="Lugo", level="province"),),
)


def test_a_unique_match_resolves_with_its_qid_and_chain() -> None:
    resolver = CatalogPlaceResolver([RIBEIRA_CORUNA])
    result = resolver.resolve("Ribeira, A Coruña")
    assert isinstance(result, ResolvedPlace)
    assert result.authority_id == "Q41183"
    assert (
        contains_ancestor(result.chain, PlaceKey(label="A Coruña", level="province"), year=1850)
        is TriState.YES
    )


def test_a_place_written_without_an_enclosing_part_is_not_rejected_for_lacking_one() -> None:
    """A bare parish name is common in a baptismal record. The enclosing check compares what the
    record *said* against the catalog's parents; when the record said nothing, there is nothing to
    contradict, and a unique match must not be demoted to a candidate for the review queue."""
    resolver = CatalogPlaceResolver([RIBEIRA_CORUNA])
    result = resolver.resolve("Ribeira")
    assert isinstance(result, ResolvedPlace)
    assert result.authority_id == "Q41183"


def test_matching_ignores_accents_and_case_but_the_label_keeps_them() -> None:
    resolver = CatalogPlaceResolver([CatalogEntry(label="A Coruña", level="province")])
    result = resolver.resolve("a coruna")
    assert isinstance(result, ResolvedPlace)
    assert result.label == "A Coruña"


def test_a_name_shared_by_two_places_is_returned_whole_instead_of_guessed() -> None:
    """The failure this prevents is attaching an ancestor to the wrong town — invisibly, forever."""
    resolver = CatalogPlaceResolver([RIBEIRA_CORUNA, TWO_RIBEIRAS])
    result = resolver.resolve("Ribeira")
    assert isinstance(result, AmbiguousPlaces)
    assert len(result.matches) == 2


def test_an_enclosing_place_narrows_the_ambiguity_to_one() -> None:
    resolver = CatalogPlaceResolver([RIBEIRA_CORUNA, TWO_RIBEIRAS])
    result = resolver.resolve("Ribeira, A Coruña")
    assert isinstance(result, ResolvedPlace)
    assert result.authority_id == "Q41183"


def test_the_enclosing_place_may_be_written_without_its_accents_or_capitals() -> None:
    """Clerks dropped accents. Deeper variant matching ("La Coruña"/"A Coruña") wants qids plus the
    Task 0.4 rules, so it is deliberately not attempted here."""
    resolver = CatalogPlaceResolver([RIBEIRA_CORUNA, TWO_RIBEIRAS])
    result = resolver.resolve("RIBEIRA, a coruna")
    assert isinstance(result, ResolvedPlace)
    assert result.authority_id == "Q41183"


def test_narrowing_that_rules_out_every_candidate_is_reported_rather_than_reverted() -> None:
    """'A Ribeira exists, but not in Pontevedra' is a finding; falling back would invent a match."""
    resolver = CatalogPlaceResolver([RIBEIRA_CORUNA, TWO_RIBEIRAS])
    result = resolver.resolve("Ribeira, Pontevedra")
    assert isinstance(result, PlaceCandidate)
    assert "none of them sits inside" in (result.reason or "")


def test_a_single_match_whose_parents_disagree_with_the_record_is_not_silently_accepted() -> None:
    """A unique label with the wrong enclosing places is likelier another place than a typo."""
    resolver = CatalogPlaceResolver([RIBEIRA_CORUNA])
    result = resolver.resolve("Ribeira, Buenos Aires")
    assert isinstance(result, PlaceCandidate)
    assert "none of its parents matches the enclosing places given" in (result.reason or "")


def test_a_name_that_is_not_in_the_catalog_keeps_its_components_for_later_work() -> None:
    resolver = CatalogPlaceResolver([RIBEIRA_CORUNA])
    result = resolver.resolve("San Xoán de Coto, Cambados")
    assert isinstance(result, PlaceCandidate)
    assert result.components == ("San Xoán de Coto", "Cambados")


def test_a_string_naming_no_place_resolves_to_a_candidate_with_that_reason() -> None:
    resolver = CatalogPlaceResolver([RIBEIRA_CORUNA])
    result = resolver.resolve("desconocido")
    assert isinstance(result, PlaceCandidate)
    assert result.reason == "the record named no place"


def test_the_resolver_accepts_an_already_parsed_place() -> None:
    parsed = parse_place_string("Ribeira, A Coruña")
    result = CatalogPlaceResolver([RIBEIRA_CORUNA]).resolve(parsed)
    assert isinstance(result, ResolvedPlace)


def test_a_parsed_place_can_be_handed_over_explicitly_without_repair_notes() -> None:
    parsed = ParsedPlace(raw="Ribeira", components=())
    result = CatalogPlaceResolver([RIBEIRA_CORUNA]).resolve(parsed)
    assert isinstance(result, PlaceCandidate)
    assert result.raw == "Ribeira"


def test_catalog_entries_refuse_qids_that_were_never_normalized() -> None:
    """One bad id in a catalog would join two places; it has to fail when the pack is loaded."""
    with pytest.raises(ValueError, match="canonical qid"):
        CatalogEntry(label="Ribeira", level="municipality", authority_id="q41183")


def test_catalog_entries_need_a_label() -> None:
    with pytest.raises(ValueError, match="label must not be empty"):
        CatalogEntry(label=" ", level="municipality")


def test_resolver_counts_what_it_can_vouch_for() -> None:
    assert CatalogPlaceResolver(()).size == 0
    assert CatalogPlaceResolver([RIBEIRA_CORUNA, RIBEIRA_PIQUIN]).size == 2

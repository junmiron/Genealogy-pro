"""Place value objects and jurisdiction chains (SPEC.md §4 "Place authority", Task 0.5).

The tests here exist to pin down three failure modes that would each corrupt a tree quietly:

* reading silence as contradiction (a thin record omits an ancestor → must be `UNKNOWN`),
* reading a boundary change as contradiction (same parish, different parent, different century),
* letting an unresolved place string into a FAN or migration join, where it would match on nothing.

Municipality names and the 1936 transfer year are illustrative fixtures, not an assertion about any
particular parish's administrative history.
"""

from __future__ import annotations

import dataclasses

import pytest
from hypothesis import given
from hypothesis import strategies as st

from genealogy_pro.domain.entities import Place
from genealogy_pro.domain.enums import ComparisonResult, TriState
from genealogy_pro.domain.places import (
    AmbiguousPlaces,
    JurisdictionAssertion,
    PlaceCandidate,
    PlaceKey,
    ResolvedPlace,
    UnresolvedPlaceError,
    contains_ancestor,
    is_valid_qid,
    join_key,
    jurisdiction_conflict,
    normalize_qid,
    parent_at,
    partition_joinable,
    spans_overlap,
)

# --------------------------------------------------------------------------- qids


@pytest.mark.parametrize("value", ["Q42", "Q1", "Q9", "Q123456789"])
def test_canonical_qids_are_accepted(value: str) -> None:
    assert is_valid_qid(value) is True


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "  ",
        "q42",  # lower case only survives normalize_qid(), never a direct comparison
        "Q0",  # Wikidata ids start at Q1
        "Q042",  # leading zero would make two spellings of one id compare as different places
        "P42",  # property id, not an entity
        "Q",
        "Q4x",
        "https://www.wikidata.org/wiki/Q42",  # a URI is input for normalize_qid, not an id
    ],
)
def test_non_canonical_qids_are_rejected(value: str | None) -> None:
    assert is_valid_qid(value) is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Q42", "Q42"),
        ("  Q42 ", "Q42"),
        ("q42", "Q42"),
        ("wikidata:Q42", "Q42"),
        ("WIKIDATA:q42", "Q42"),
        ("https://www.wikidata.org/wiki/Q42", "Q42"),
        ("https://www.wikidata.org/entity/q9", "Q9"),
        ("", None),
        ("   ", None),
        (None, None),
        ("Q0", None),
        ("Q4x", None),
        ("https://example.org/nothing-here", None),
    ],
)
def test_qid_normalization_is_forgiving_on_input_and_strict_on_output(
    raw: str | None, expected: str | None
) -> None:
    assert normalize_qid(raw) == expected


@given(st.text(max_size=40))
def test_normalize_qid_only_ever_returns_a_canonical_qid_or_none(value: str) -> None:
    result = normalize_qid(value)
    assert result is None or is_valid_qid(result)


@given(st.from_regex(r"Q[1-9][0-9]{0,6}", fullmatch=True))
def test_normalize_qid_is_idempotent_on_valid_ids(qid: str) -> None:
    assert normalize_qid(normalize_qid(qid)) == qid


# --------------------------------------------------------------------------- building an assertion


def test_an_assertion_needs_a_parent_and_a_level() -> None:
    """A link without a level can never be compared: containment is decided level by level."""
    with pytest.raises(ValueError, match="parent_label"):
        JurisdictionAssertion(parent_label="  ", level="municipality")
    with pytest.raises(ValueError, match="level"):
        JurisdictionAssertion(parent_label="Cambados", level=" ")


def test_an_assertion_refuses_a_qid_that_was_never_normalized() -> None:
    """Storing `q42` makes one place compare as two; normalize upstream, where it can report."""
    with pytest.raises(ValueError, match="canonical qid"):
        JurisdictionAssertion(
            parent_label="Cambados", level="municipality", parent_authority_id="q42"
        )


def test_an_assertion_cannot_end_before_it_began() -> None:
    with pytest.raises(ValueError, match="end before it began"):
        JurisdictionAssertion(
            parent_label="Cambados", level="municipality", from_year=1900, to_year=1800
        )


@pytest.mark.parametrize("year", [0, -50])
def test_years_are_ce_integers(year: int) -> None:
    with pytest.raises(ValueError, match="CE year"):
        JurisdictionAssertion(parent_label="Cambados", level="municipality", from_year=year)


def test_assertions_are_frozen_values() -> None:
    assertion = JurisdictionAssertion(parent_label="Cambados", level="municipality")
    assert dataclasses.is_dataclass(assertion)
    with pytest.raises(dataclasses.FrozenInstanceError):

        def _mutate() -> None:
            assertion.parent_label = "Meis"  # type: ignore[misc]

        _mutate()


# --------------------------------------------------------------------------- spans and coverage


def test_a_closed_span_answers_yes_inside_and_no_outside() -> None:
    span = JurisdictionAssertion(
        parent_label="Cambados", level="municipality", from_year=1834, to_year=1927
    )
    assert span.covers(1900) is TriState.YES
    assert (
        span.covers(1834) is TriState.YES
    )  # bounds are inclusive: a transfer year belongs to the record
    assert span.covers(1927) is TriState.YES
    assert span.covers(1800) is TriState.NO
    assert span.covers(1950) is TriState.NO


def test_an_open_end_is_read_as_continuing_and_flagged_as_assumed() -> None:
    """A successor with no end year speaks for later years asked, and flags itself as assumed."""
    open_end = JurisdictionAssertion(
        parent_label="Meis", level="municipality", from_year=1936, to_year=None
    )
    assert open_end.covers(1950) is TriState.YES
    assert open_end.covers(2026) is TriState.YES
    assert open_end.has_open_extent is True  # the assumption stays visible for reports (SPEC §4)
    # A known start still excludes everything earlier — that much the record does say.
    assert open_end.covers(1900) is TriState.NO


def test_an_open_start_behaves_the_same_way_in_reverse() -> None:
    open_start = JurisdictionAssertion(
        parent_label="Galicia", level="region", from_year=None, to_year=1833
    )
    assert open_start.covers(1700) is TriState.YES
    assert open_start.covers(1900) is TriState.NO
    assert open_start.has_open_extent is True


def test_a_fully_dated_assertion_carries_no_assumption() -> None:
    dated = JurisdictionAssertion(
        parent_label="Cambados", level="municipality", from_year=1834, to_year=1927
    )
    assert dated.has_open_extent is False


def test_an_unknown_year_can_never_be_answered() -> None:
    span = JurisdictionAssertion(
        parent_label="Cambados", level="municipality", from_year=1834, to_year=1927
    )
    assert span.covers(None) is TriState.UNKNOWN


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ((1800, 1900), (1850, 1950), TriState.YES),
        ((1800, 1900), (1900, 1950), TriState.YES),
        ((1800, 1900), (1901, 1950), TriState.NO),
        ((1800, 1900), (1700, 1799), TriState.NO),
        ((1800, None), (1950, None), TriState.UNKNOWN),
        ((None, None), (1950, 2000), TriState.UNKNOWN),
    ],
)
def test_span_overlap_is_only_no_when_a_bound_separates_them(
    left: tuple[int | None, int | None],
    right: tuple[int | None, int | None],
    expected: TriState,
) -> None:
    assert spans_overlap(left[0], left[1], right[0], right[1]) is expected, (
        "an open bound must never prove separation"
    )


# --------------------------------------------------------------------------- identity of a parent


def test_a_qid_on_both_sides_decides_identity_even_when_the_labels_differ() -> None:
    """Labels drift between Galician and Castilian spelling; the qid is the same place."""
    assertion = JurisdictionAssertion(
        parent_label="A Coruña", level="province", parent_authority_id="Q20431"
    )
    assert assertion.parent_identity("Q20431", "La Coruña") is TriState.YES
    assert assertion.parent_identity("Q9", "A Coruña") is TriState.NO


def test_a_qid_on_one_side_only_is_unknown_rather_than_a_conflict() -> None:
    """One source knowing the qid and the other only a label tells us nothing about disagreement."""
    with_id = JurisdictionAssertion(
        parent_label="Ourense", level="province", parent_authority_id="Q20431"
    )
    assert with_id.parent_identity(None, "Lugo") is TriState.UNKNOWN
    without_id = JurisdictionAssertion(parent_label="Ourense", level="province")
    assert without_id.parent_identity("Q20431", None) is TriState.UNKNOWN


@pytest.mark.parametrize(
    ("recorded", "queried"),
    [
        ("A Coruña", "a coruna"),  # accents and case are not two different provinces
        ("Vigo ", " Vigo"),  # stray spacing from a transcription line break
        ("PONTEVEDRA", "Pontevedra"),
    ],
)
def test_labels_compare_case_and_accent_insensitively(recorded: str, queried: str) -> None:
    assertion = JurisdictionAssertion(parent_label=recorded, level="province")
    assert assertion.parent_identity(None, queried) is TriState.YES


# --------------------------------------------------------------------------- containment at a year

PARISH_BEFORE_1936 = JurisdictionAssertion(
    parent_label="Cambados", level="municipality", from_year=None, to_year=1935
)
PARISH_AFTER_1936 = JurisdictionAssertion(
    parent_label="Meis", level="municipality", from_year=1936, to_year=None
)
IN_GALICIA = JurisdictionAssertion(parent_label="Galicia", level="region")
CHAIN = (PARISH_BEFORE_1936, PARISH_AFTER_1936, IN_GALICIA)


def test_a_parish_is_inside_the_municipality_that_held_it_at_that_year() -> None:
    key = PlaceKey(label="Cambados", level="municipality")
    assert contains_ancestor(CHAIN, key, year=1800) is TriState.YES


def test_the_same_parish_is_not_inside_the_old_municipality_after_the_transfer() -> None:
    """Boundary change: we can answer `NO` because a dated assertion names who held it instead."""
    assert contains_ancestor(
        CHAIN, PlaceKey(label="Cambados", level="municipality"), year=1950
    ) is (TriState.NO)
    assert contains_ancestor(CHAIN, PlaceKey(label="Meis", level="municipality"), year=1950) is (
        TriState.YES
    )


def test_an_ancestor_the_chain_never_mentions_is_unknown_not_absent() -> None:
    """A place has several ancestors at once; "not listed" cannot mean "not an ancestor"."""
    key = PlaceKey(label="España", level="country")
    assert contains_ancestor(CHAIN, key, year=1800) is TriState.UNKNOWN


def test_an_empty_chain_answers_unknown_rather_than_no() -> None:
    assert contains_ancestor((), PlaceKey(label="Galicia", level="region"), year=1800) is (
        TriState.UNKNOWN
    )


def test_a_question_without_a_level_can_never_be_answered_no() -> None:
    """Without a level we would guess which tier was meant, so `NO` stays unreachable."""
    key = PlaceKey(label="Cambados")
    assert contains_ancestor(CHAIN, key, year=1950) is TriState.UNKNOWN


def test_an_unknown_year_never_produces_yes() -> None:
    """Saying "inside Cambados" without a year would silently pick one of two competing answers."""
    assert contains_ancestor(
        CHAIN, PlaceKey(label="Cambados", level="municipality"), year=None
    ) is (TriState.UNKNOWN)


def test_containment_matches_by_qid_across_languages() -> None:
    chain = (
        JurisdictionAssertion(
            parent_label="La Coruña", level="province", parent_authority_id="Q20431", to_year=1990
        ),
    )
    assert contains_ancestor(
        chain, PlaceKey(label="A Coruña", authority_id="Q20431"), year=1900
    ) is (TriState.YES)


def test_a_chain_that_disagrees_about_one_year_reports_unknown() -> None:
    """Both parents named for one year: containment cannot be answered, so the conflict surfaces
    in :func:`jurisdiction_conflict` instead of being resolved silently."""
    contested = (
        JurisdictionAssertion(parent_label="Cambados", level="municipality", from_year=1900),
        JurisdictionAssertion(parent_label="Meis", level="municipality", from_year=1900),
    )
    assert contains_ancestor(
        contested, PlaceKey(label="Cambados", level="municipality"), year=1950
    ) is (TriState.UNKNOWN)


def test_parent_at_returns_every_contending_assertion() -> None:
    """Two sources, two parents, same year: both survive so the contradiction stays visible."""
    contested = (
        JurisdictionAssertion(parent_label="Cambados", level="municipality"),
        JurisdictionAssertion(parent_label="Meis", level="municipality"),
    )
    parents = parent_at(contested, level="municipality", year=1900)
    assert {p.parent_label for p in parents} == {"Cambados", "Meis"}


def test_parent_at_drops_assertions_provably_outside_the_year() -> None:
    parents = parent_at(CHAIN, level="municipality", year=1800)
    assert [p.parent_label for p in parents] == ["Cambados"]


def test_parent_at_ignores_other_levels() -> None:
    assert parent_at(CHAIN, level="region", year=1800) == (IN_GALICIA,)
    assert parent_at(CHAIN, level="diocese", year=1800) == ()


def test_parent_at_refuses_an_empty_level() -> None:
    with pytest.raises(ValueError, match="level must not be empty"):
        parent_at(CHAIN, level=" ", year=1800)


# --------------------------------------------------------------------------- boundary or conflict


def test_two_chains_naming_the_same_parent_are_consistent() -> None:
    left = (JurisdictionAssertion(parent_label="Pontevedra", level="province"),)
    right = (
        JurisdictionAssertion(
            parent_label="Provincia de Pontevedra", level="province", parent_authority_id="Q20431"
        ),
    )
    # Different labels and one side has a qid: identity is unknown, so nothing can be asserted.
    assert jurisdiction_conflict(left, right) is ComparisonResult.INDETERMINATE
    both_qids = (
        JurisdictionAssertion(
            parent_label="Pontevedra", level="province", parent_authority_id="Q20431"
        ),
    )
    assert jurisdiction_conflict(both_qids, right) is ComparisonResult.CONSISTENT


def test_a_parish_that_moved_municipality_is_not_a_contradiction() -> None:
    """Successive jurisdictions with provably disjoint spans are history, not an error."""
    before = (PARISH_BEFORE_1936,)
    after = (PARISH_AFTER_1936,)
    assert jurisdiction_conflict(before, after) is ComparisonResult.CONSISTENT


def test_two_parents_over_the_same_period_is_a_conflict() -> None:
    """Bounds known on both sides: the overlap is a fact, so two parents cannot both be right."""
    left = (
        JurisdictionAssertion(
            parent_label="Cambados", level="municipality", from_year=1900, to_year=1940
        ),
    )
    right = (
        JurisdictionAssertion(
            parent_label="Meis", level="municipality", from_year=1930, to_year=1960
        ),
    )
    assert jurisdiction_conflict(left, right) is ComparisonResult.CONFLICTING


def test_an_open_span_cannot_prove_separation_so_the_verdict_is_indeterminate() -> None:
    left = (JurisdictionAssertion(parent_label="Cambados", level="municipality"),)
    right = (JurisdictionAssertion(parent_label="Meis", level="municipality", from_year=1936),)
    assert jurisdiction_conflict(left, right) is ComparisonResult.INDETERMINATE


def test_a_shorter_chain_reads_as_partial_knowledge_not_disagreement() -> None:
    short = (JurisdictionAssertion(parent_label="Galicia", level="region"),)
    long = (PARISH_BEFORE_1936, IN_GALICIA)
    assert jurisdiction_conflict(short, long) is ComparisonResult.CONSISTENT


def test_chains_with_no_level_in_common_decide_nothing() -> None:
    """Agreeing by having nothing to say would let an empty chain vouch for anything."""
    one = (JurisdictionAssertion(parent_label="Cambados", level="municipality"),)
    other = (JurisdictionAssertion(parent_label="Galicia", level="region"),)
    assert jurisdiction_conflict(one, other) is ComparisonResult.INDETERMINATE
    assert jurisdiction_conflict((), ()) is ComparisonResult.INDETERMINATE


def test_one_conflicting_level_is_enough_to_call_two_chains_conflicting() -> None:
    """Agreeing about the region does not cancel a provable disagreement about the municipality."""
    left = (
        IN_GALICIA,
        JurisdictionAssertion(
            parent_label="Cambados", level="municipality", from_year=1900, to_year=1940
        ),
    )
    right = (
        IN_GALICIA,
        JurisdictionAssertion(
            parent_label="Meis", level="municipality", from_year=1930, to_year=1960
        ),
    )
    assert jurisdiction_conflict(left, right) is ComparisonResult.CONFLICTING


def test_two_undated_claims_that_disagree_are_not_yet_a_conflict() -> None:
    """Neither side says when, so overlap is unprovable: undecided; SPEC §4 keeps both claims."""
    left = (JurisdictionAssertion(parent_label="Cambados", level="municipality"),)
    right = (JurisdictionAssertion(parent_label="Meis", level="municipality"),)
    assert jurisdiction_conflict(left, right) is ComparisonResult.INDETERMINATE


_YEAR = st.integers(min_value=1, max_value=2100)


@st.composite
def _assertion(draw: st.DrawFn) -> JurisdictionAssertion:
    """Build well-formed assertions; ordering the years beats filtering, which would let
    `__post_init__` raise during generation."""
    from_year = draw(st.one_of(st.none(), _YEAR))
    to_year = draw(st.one_of(st.none(), _YEAR))
    if from_year is not None and to_year is not None and from_year > to_year:
        from_year, to_year = to_year, from_year
    return JurisdictionAssertion(
        parent_label=draw(st.sampled_from(["Cambados", "Meis", "O Grove"])),
        level="municipality",
        from_year=from_year,
        to_year=to_year,
    )


def test_a_chain_that_disagrees_with_itself_is_reported_as_conflicting() -> None:
    """The disagreement is real wherever it comes from — including inside one person's notes."""
    chain = (
        JurisdictionAssertion(
            parent_label="Cambados", level="municipality", from_year=1900, to_year=1940
        ),
        JurisdictionAssertion(
            parent_label="Meis", level="municipality", from_year=1930, to_year=1960
        ),
    )
    assert jurisdiction_conflict(chain, chain) is ComparisonResult.CONFLICTING


@given(_assertion(), _YEAR)
def test_an_assertion_only_denies_years_a_known_bound_excludes(
    assertion: JurisdictionAssertion, year: int
) -> None:
    """`NO` must always be attributable to a written bound — never to our own caution."""
    if assertion.covers(year) is TriState.NO:
        excluded = (assertion.from_year is not None and year < assertion.from_year) or (
            assertion.to_year is not None and year > assertion.to_year
        )
        assert excluded


@given(st.lists(_assertion(), max_size=4), st.lists(_assertion(), max_size=4))
def test_chain_comparison_is_symmetric(
    left: list[JurisdictionAssertion], right: list[JurisdictionAssertion]
) -> None:
    assert jurisdiction_conflict(left, right) is jurisdiction_conflict(right, left)


# --------------------------------------------------------------------------- unresolved stay out


def test_a_candidate_carries_no_id_and_no_chain_by_construction() -> None:
    """SPEC §4: an unresolved string must not participate in joins — it has nothing to join on."""
    candidate = PlaceCandidate(raw="Ribeira, Galicia", components=("Ribeira", "Galicia"))
    for forbidden in ("id", "authority_id", "chain"):
        assert not hasattr(candidate, forbidden), f"{forbidden} would let a candidate into a join"


def test_a_candidate_refuses_to_be_blank() -> None:
    with pytest.raises(ValueError, match="raw must not be empty"):
        PlaceCandidate(raw="   ")


def test_a_candidate_keeps_the_string_exactly_as_written() -> None:
    raw = " San Xoán ,  Ribeira ,, Galicia "
    assert PlaceCandidate(raw=raw).raw == raw


class _StoredPlace:
    """Stand-in for `entities.Place` to show the join guard is structural, not a name check."""

    def __init__(self, place_id: str, qid: str | None = None) -> None:
        self.id = place_id
        self.authority_id = qid


def test_join_key_prefers_the_qid_so_two_databases_agree() -> None:
    assert join_key(_StoredPlace("0196", "Q20431")) == "Q20431"


def test_join_key_falls_back_to_the_local_id_when_no_authority_is_known() -> None:
    assert join_key(_StoredPlace("0196")) == "local:0196"


def test_a_candidate_reaching_a_join_is_refused_at_runtime_as_well_as_by_mypy() -> None:
    """The static type already rejects this; the guard covers values arriving untyped from JSON."""
    with pytest.raises(UnresolvedPlaceError, match="unresolved place candidate"):
        join_key(PlaceCandidate(raw="Ribeira"))  # type: ignore[arg-type]


def test_partition_keeps_unresolved_strings_visible_instead_of_dropping_them() -> None:
    """Silent filtering is how "no matches found" gets mistaken for "no evidence"."""
    first, second = _StoredPlace("0196", "Q41183"), _StoredPlace("0197")
    lost = PlaceCandidate(raw="San Xoán", reason="no catalog entry matched")
    partition = partition_joinable([first, lost, second])
    assert partition.joinable == (first, second)
    assert partition.withheld == (lost,)
    assert partition.withheld_raw == ("San Xoán",)


def test_partition_of_only_resolved_places_withholds_nothing() -> None:
    partition = partition_joinable([_StoredPlace("0196")])
    assert len(partition.joinable) == 1
    assert partition.withheld == ()
    assert partition.withheld_raw == ()


# --------------------------------------------------------------------------- resolution results


def test_a_resolution_names_the_place_it_vouches_for() -> None:
    resolved = ResolvedPlace(label="Ribeira", level="municipality", authority_id="Q41183")
    assert resolved.chain == ()


def test_a_resolution_refuses_an_unnormalized_qid() -> None:
    with pytest.raises(ValueError, match="canonical qid"):
        ResolvedPlace(label="Ribeira", authority_id="q41183")


def test_ambiguity_needs_something_to_be_ambiguous_between() -> None:
    one = ResolvedPlace(label="Ribeira", level="municipality")
    with pytest.raises(ValueError, match="at least two candidates"):
        AmbiguousPlaces(raw="Ribeira", matches=(one,))


def test_ambiguity_keeps_every_candidate_for_the_review_queue() -> None:
    result = AmbiguousPlaces(
        raw="Ribeira",
        matches=(ResolvedPlace(label="Ribeira"), ResolvedPlace(label="Ribeira de Piquín")),
    )
    assert len(result.matches) == 2, (
        "picking one silently is the failure this type exists to prevent"
    )


def test_place_entity_carries_the_jurisdiction_chain() -> None:
    """SPEC §4 wants `jurisdiction_chain[]`, `from_year`, `to_year` on the place record itself."""
    place = Place(
        id="0196place",
        label="San Xoán de Coto",
        chain=(PARISH_BEFORE_1936, PARISH_AFTER_1936),
        from_year=1600,
    )
    assert contains_ancestor(
        place.chain, PlaceKey(label="Cambados", level="municipality"), year=1800
    ) is (TriState.YES)
    assert place.to_year is None


# --------------------------------------------------------------------------- what cannot be asked


def test_a_resolution_refuses_a_blank_label() -> None:
    """A resolution that does not name the place it vouches for can be trusted but not reviewed."""
    with pytest.raises(ValueError, match="label must not be empty"):
        ResolvedPlace(label="   ", level="municipality")


@pytest.mark.parametrize("label", [None, "", "   "])
def test_a_place_key_needs_a_label_or_an_authority_id(label: str | None) -> None:
    """Asking about nothing would match everything: an empty label folds to the same key as any
    other empty label, so a blank key is a wildcard nobody intended to draw."""
    with pytest.raises(ValueError, match="needs a label, a qid, or both"):
        PlaceKey(label=label)


def test_a_place_key_refuses_an_authority_id_that_is_not_canonical() -> None:
    """`q41183` and `Q41183` are one place to a reader and two places in a join."""
    with pytest.raises(ValueError, match="not a canonical qid"):
        PlaceKey(label="Ribeira", authority_id="q41183")


def test_join_key_refuses_a_row_without_an_id() -> None:
    """Every such row would fall back to the same `local:` prefix and merge unrelated places."""
    with pytest.raises(ValueError, match="non-empty id"):
        join_key(_StoredPlace("   "))


def test_a_parent_the_record_never_named_is_unknown_rather_than_absent() -> None:
    """`parent_identity` is asked when a caller wonders whether an ancestor is the parent.

    With nothing on either side to compare there is no answer, and `NO` would start a contradiction
    report about a gap in the transcription. Silence stays `UNKNOWN` (SPEC §4).
    """
    assert PARISH_BEFORE_1936.parent_identity(authority_id=None, label=None) is TriState.UNKNOWN
    assert PARISH_BEFORE_1936.parent_identity(None, "") is TriState.UNKNOWN

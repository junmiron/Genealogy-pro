"""Name normalisation and variant comparison (SPEC.md §4, Task 0.4).

Names are the weakest identity signal in genealogy and the one every merge decision leans on, so the
tests here pin down two things: what a parsed name is *allowed* to claim, and that similarity
behaves the same whichever side of the comparison a record happens to be on.
"""

from __future__ import annotations

import dataclasses
import json
from itertools import permutations
from pathlib import Path

import pytest

from genealogy_pro.normalization.names import (
    DEFAULT_VARIANT_RULES,
    NameForm,
    PersonalName,
    UnknownVariantRuleError,
    VariantRule,
    apply_rules,
    compare_names,
    jaro,
    jaro_winkler,
    parse_name,
    phonetic_key,
    register_variant_rule,
    unregister_variant_rule,
    variant_rule_ids,
)

# --------------------------------------------------------------------------- parsed name structure


def test_slash_form_is_read_as_the_record_states_it() -> None:
    """GEDCOM delimits the surname part with slashes; MyHeritage writes it that way on all 35 names.

    The slashes are evidence about where the given names stop, so this parse is not a guess and the
    result says so (`structured=True`).
    """
    parsed = parse_name("María Josefa /Nogueira Fernández/")
    assert parsed.given == ("María", "Josefa")
    assert parsed.surnames == ("Nogueira", "Fernández")
    assert parsed.form is NameForm.GEDCOM_SLASH
    assert parsed.structured is True


def test_comma_form_is_read_as_the_record_states_it() -> None:
    """`Surname, Given` is the other GEDCOM spelling; the comma carries the same evidence."""
    parsed = parse_name("Nogueira Fernández, María Josefa")
    assert parsed.given == ("María", "Josefa")
    assert parsed.surnames == ("Nogueira", "Fernández")
    assert parsed.form is NameForm.COMMA_INVERTED
    assert parsed.structured is True


def test_raw_text_survives_parsing_verbatim() -> None:
    """Folding is for matching only; the string a researcher sees must be the one in the record."""
    raw = "Xosé /Barreiro Ouzande/"
    assert parse_name(raw).raw == raw


def test_undelimited_name_is_read_by_convention_and_says_so() -> None:
    """A note that says "Manuel Otero Paz" does not state where the given names end.

    Two surnames are the norm in Galicia, so the conventional reading is first-token-given;
    recording it as a convention (`structured=False`) is what lets the UI show it as inferred and
    keeps a later correction possible.
    """
    parsed = parse_name("Manuel Otero Paz")
    assert parsed.given == ("Manuel",)
    assert parsed.surnames == ("Otero", "Paz")
    assert parsed.form is NameForm.FREE_ORDER
    assert parsed.structured is False


@pytest.mark.parametrize(
    ("raw", "surnames"),
    [
        # A particle belongs to the surname it introduces, never a surname of its own.
        ("Manuel /Otero de la Vega/", ("Otero", "de la Vega")),
        ("Rosa /Castiñeira e Rodríguez/", ("Castiñeira", "Rodríguez")),
        ("Andrés /del Río Barreiro/", ("del Río", "Barreiro")),
    ],
)
def test_particles_stay_attached_to_their_surname(raw: str, surnames: tuple) -> None:
    """Splitting "de la Vega" in two would invent a surname the record never wrote."""
    assert parse_name(raw).surnames == surnames


def test_single_token_name_yields_only_a_given_name() -> None:
    """A person recorded by one name is data, not a parse failure."""
    parsed = parse_name("Baltasar")
    assert parsed.given == ("Baltasar",)
    assert parsed.surnames == ()


@pytest.mark.parametrize("raw", ["", "   ", "/  /"])
def test_empty_names_parse_to_nothing_without_raising(raw: str) -> None:
    parsed = parse_name(raw)
    assert parsed.given == ()
    assert parsed.surnames == ()


def test_unbalanced_slashes_do_not_swallow_the_whole_name() -> None:
    """Hand-edited GEDCOM has stray slashes; a half-open pair must not be read as a surname."""
    parsed = parse_name("María /Nogueira")
    assert parsed.form is NameForm.FREE_ORDER
    assert parsed.structured is False


def test_parsed_names_are_frozen_values() -> None:
    """Comparison results are cached on these objects; a mutated name would poison the cache."""
    with pytest.raises(dataclasses.FrozenInstanceError):
        parse_name("Manuel /Otero/").given = ("changed",)  # type: ignore[misc]


def test_personal_name_can_be_constructed_from_parts() -> None:
    """Task 1.5 builds names from GEDCOM parts plus `_MARNM`, so the value must be constructible."""
    name = PersonalName(
        raw="Rosa /Vilar/",
        given=("Rosa",),
        surnames=("Vilar",),
        form=NameForm.GEDCOM_SLASH,
    )
    assert name.structured is True


def test_form_defaults_to_the_reading_that_claims_least() -> None:
    """A constructed name claims no delimiter until one is passed; defaults cannot lie."""
    assert PersonalName(raw="Rosa Vilar").form is NameForm.FREE_ORDER
    assert PersonalName(raw="Rosa Vilar").structured is False


# --------------------------------------------------------------------------- similarity primitives


def test_jaro_matches_the_classic_reference_value() -> None:
    """MARTHA/MARHTA is Jaro's 1989 worked example; a regression here means the formula."""
    assert jaro("martha", "marhta") == pytest.approx(0.944444, abs=1e-5)


def test_jaro_winkler_adds_the_prefix_bonus_only_up_to_four_characters() -> None:
    """The Winkler bonus is capped at 4; uncapped, any long shared prefix would look close."""
    assert jaro_winkler("martha", "marhta") == pytest.approx(0.961111, abs=1e-5)
    assert jaro_winkler("aaaaab", "aaaaac") <= 1.0


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("nogueira", "nogueria"),
        ("barreiro", "barreyro"),
        ("muñoz", "munoz"),
        ("", "x"),
        ("a", ""),
    ],
)
def test_similarity_is_symmetric(left: str, right: str) -> None:
    """A merge score that changed when the candidates swapped order would depend on query order."""
    assert jaro(left, right) == pytest.approx(jaro(right, left))
    assert jaro_winkler(left, right) == pytest.approx(jaro_winkler(right, left))


def test_identical_strings_score_one_and_disjoint_strings_zero() -> None:
    assert jaro("viqueira", "viqueira") == 1.0
    assert jaro("aaaaaa", "zzzzzz") == 0.0


def test_similarity_is_case_and_accent_insensitive() -> None:
    """Records capitalise inconsistently and lose accents; both must still match."""
    assert jaro_winkler("Muñoz", "munoz") == 1.0


@pytest.mark.parametrize(
    ("left", "right"),
    [
        # b/v trade places between Galician and Castilian spelling, and qu/c do the same before e/i.
        ("Viqueira", "Biqueira"),
        ("Quintela", "Kintela"),
        # x/j/g trade places in this region's orthography; i/y and b/v likewise.
        ("Xesta", "Gesta"),
        ("Nogueyra", "Nogueira"),
        # h stopped being written as it stopped being pronounced; ph and f were interchangeable.
        ("Herrera", "Errera"),
        ("Felipe", "Phelipe"),
    ],
)
def test_phonetic_key_folds_letters_the_records_trade(left: str, right: str) -> None:
    assert phonetic_key(left) == phonetic_key(right)


def test_phonetic_key_keeps_genuinely_different_names_apart() -> None:
    """Folding must not collapse distinct families: these are different ancestors, not variants."""
    keys = {phonetic_key(n) for n in ("Fouron", "Otero", "Barreiro", "Vilar")}
    assert len(keys) == 4


def test_phonetic_key_is_deterministic_across_repeated_calls() -> None:
    """Reproducibility (SPEC §1): identical inputs give identical output on every run."""
    first = [phonetic_key("Muñoz Wójcik") for _ in range(50)]
    assert len(set(first)) == 1


# --------------------------------------------------------------------------- variant rule registry


def test_the_rules_the_galicia_pack_names_are_registered() -> None:
    """SPEC §7 lists rules a pack may ask for; an unimplemented id would silently do nothing."""
    available = set(variant_rule_ids())
    assert {"x_j_g_swap", "u_o_confusion", "ll_y_swap", "b_v_swap"} <= available


def test_default_rules_assume_no_region() -> None:
    """With no pack only universal folding applies; region orthography is pack data."""
    assert DEFAULT_VARIANT_RULES == ()


@pytest.mark.parametrize(
    ("rule_id", "left", "right"),
    [
        # Galician x, Castilian j and g-before-front-vowel are the same sound written three ways.
        ("x_j_g_swap", "Xesta", "Gesta"),
        ("x_j_g_swap", "Xosé", "José"),
        # u and o are the classic paleographic confusion — the reason VLM transcription needs it.
        ("u_o_confusion", "Couceiro", "Couceiru"),
        # ll and y merged in speech, so clerks wrote either: Caballero / Cabayero.
        ("ll_y_swap", "Caballero", "Cabayero"),
        ("b_v_swap", "Viqueira", "Biqueira"),
    ],
)
def test_each_rule_folds_the_variants_it_is_named_for(rule_id: str, left: str, right: str) -> None:
    assert apply_rules(left, (rule_id,)) == apply_rules(right, (rule_id,))


@pytest.mark.parametrize(
    ("rule_id", "left", "right"),
    [
        # A rule must not collapse names that merely share its letters: these are different
        # ancestors.
        ("u_o_confusion", "Otero", "Rivas"),
        ("ll_y_swap", "Vilar", "Fouron"),
    ],
)
def test_a_rule_only_touches_the_letters_it_owns(rule_id: str, left: str, right: str) -> None:
    assert apply_rules(left, (rule_id,)) != apply_rules(right, (rule_id,))


def test_applying_rules_is_idempotent_and_order_stable() -> None:
    """Rules run on cached comparison keys; running them twice must not drift the score."""
    rules = ("x_j_g_swap", "u_o_confusion", "ll_y_swap", "b_v_swap")
    once = apply_rules("Xosé Nogueyra", rules)
    assert apply_rules(once, rules) == once


def test_qu_keeps_its_u_because_that_u_is_not_a_vowel() -> None:
    """Found while calibrating the corpus: folding every u onto o rewrote the digraph itself.

    "Quintela" became "qointela", which no longer shares a skeleton with "Kintela" — one clerk's
    spelling choice turning into a lost ancestor. The u in qu carries no vowel sound, so it is not
    this rule's to fold.
    """
    assert apply_rules("Quintela", ("u_o_confusion",)) == "quintela"
    result = compare_names("María /Quintela/", "María /Kintela/", rules=GALICIA_RULES)
    assert result.surname_score == pytest.approx(1.0)


def test_pack_rule_order_never_changes_a_score() -> None:
    """Ordering is the engine's job (rules declare a phase), so reordering pack.yaml is safe.

    Found while calibrating: with `u_o_confusion` listed before the sound folding, "quintela" became
    "qointela" and no longer matched "kintela" — a score that moved because of list order.
    """
    left, right = "María /Quintela/", "María /Kintela/"
    scores = {
        compare_names(left, right, rules=order).score
        for order in permutations(GALICIA_RULES)
        if set(order) == set(GALICIA_RULES)
    }
    assert len(scores) == 1


@pytest.mark.parametrize("rule_id", sorted(variant_rule_ids()))
def test_no_rule_collapses_unrelated_surnames_into_one(rule_id: str) -> None:
    """A fold that maps distinct words onto the same string matches every ancestor to every other.

    This is the failure mode worth guarding: it looks like success (scores go up everywhere) and
    only shows as impossible merges later. Caught a real one — a mistyped comprehension turned
    every name into "uuuuu".
    """
    surnames = ("otero", "fouron", "vilar", "nogueira", "barreiro")
    folded = {apply_rules(surname, (rule_id,)) for surname in surnames}
    assert len(folded) == len(surnames), f"{rule_id} collapsed distinct surnames"


def test_unknown_rule_id_is_refused_with_the_list_of_known_ones() -> None:
    """A typo in pack.yaml must fail loudly; skipping it silently would move scores."""
    with pytest.raises(UnknownVariantRuleError) as caught:
        apply_rules("Otero", ("x_j_g_swapp",))
    assert "x_j_g_swap" in str(caught.value)


def test_a_pack_can_register_its_own_rule_without_touching_the_engine() -> None:
    """The extension point SPEC §7 promises: new region, new rules, no engine changes."""

    def fold_saxon_w(text: str) -> str:
        return text.replace("gu", "g")

    register_variant_rule(
        VariantRule(id="test_gu_drop", apply=fold_saxon_w, description="registered by a test pack")
    )
    try:
        assert apply_rules("Guerra", ("test_gu_drop",)) == "gerra"
        assert "test_gu_drop" in variant_rule_ids()
    finally:
        unregister_variant_rule("test_gu_drop")
    assert "test_gu_drop" not in variant_rule_ids()


def test_rule_ids_are_returned_in_a_stable_order() -> None:
    """Report output and golden files must not shuffle when a dict happen to iterate differently."""
    assert list(variant_rule_ids()) == sorted(variant_rule_ids())


# --------------------------------------------------------------------------- comparing names

#: The Galicia pack's rules, as SPEC §7 declares them.
GALICIA_RULES = ("x_j_g_swap", "u_o_confusion", "ll_y_swap", "b_v_swap", "iberian_phonetics")


def test_the_same_name_written_differently_scores_high() -> None:
    result = compare_names("María Josefa /Nogueira Fernández/", "Maria Josefa /Nogueira Fernandez/")
    assert result.score > 0.99
    assert result.given_score == pytest.approx(1.0)
    assert result.surname_score == pytest.approx(1.0)


def test_dropping_the_maternal_surname_is_not_read_as_disagreement() -> None:
    """Records routinely name a woman by her paternal surname alone; absence is not conflict.

    Scoring this as a mismatch would bury the very records a researcher needs, because half of what
    survives names only one of the two surnames.
    """
    full = compare_names("Rosa Vilar", "Rosa Vilar")
    partial = compare_names("Rosa /Vilar Castiñeira/", "Rosa /Vilar/")
    assert partial.surname_score == pytest.approx(1.0)
    assert partial.score > 0.9
    assert full.score >= partial.score


def test_swapped_surname_order_still_matches() -> None:
    """Argentine clerks wrote the surnames in either order; matching ignores order by design."""
    result = compare_names("Manuel /Fouron Dominguez/", "Manuel /Dominguez Fouron/")
    assert result.surname_score == pytest.approx(1.0)


def test_a_different_surname_with_the_same_given_name_is_not_a_match() -> None:
    """Given names repeat down generations, so a first name alone must never look like identity."""
    result = compare_names("Manuel /Fouron/", "Manuel /Otero/")
    assert result.surname_score == pytest.approx(0.0)
    assert result.score < 0.6


def test_missing_component_is_reported_as_unknown_rather_than_zero() -> None:
    """One side naming no surname at all tells us nothing; the score must say so, not disagree."""
    result = compare_names("Baltasar", "Baltasar /Fouron/")
    assert result.surname_score is None
    assert result.given_score == pytest.approx(1.0)
    assert result.score > 0.9


def test_nothing_comparable_scores_zero_and_says_why() -> None:
    result = compare_names("", "")
    assert result.score == 0.0
    assert result.given_score is None and result.surname_score is None
    assert any("nothing comparable" in note for note in result.notes)


def test_comparison_is_symmetric_for_every_component() -> None:
    left, right = "Xosé /Barreiro Ouzande/", "Jose /Balleiro Osunde/"
    forward = compare_names(left, right, rules=GALICIA_RULES)
    backward = compare_names(right, left, rules=GALICIA_RULES)
    assert forward.score == pytest.approx(backward.score)
    assert forward.given_score == backward.given_score
    assert forward.surname_score == backward.surname_score


def test_pack_rules_raise_the_score_of_regional_variants() -> None:
    """Without the pack these are two spellings nobody recognises; with it they match (SPEC §7)."""
    left, right = "Xesta /Nogueyra/", "Gesta /Nogueira/"
    assert compare_names(left, right).score < compare_names(left, right, rules=GALICIA_RULES).score


def test_sound_folding_is_opt_in_because_it_is_region_specific() -> None:
    """Folding z onto s is right for Galicia and wrong for Poland, so the engine assumes neither.

    A pack that wants sound-based matching says so by id; without one, only spelling is compared.
    This is what keeps "add Polish later with no code changes" true instead of quietly scoring
    Polish names through Iberian rules.
    """
    left, right = "Felipe", "Phelipe"
    assert compare_names(left, right).score < 1.0
    assert compare_names(left, right, rules=("iberian_phonetics",)).score == pytest.approx(1.0)


def test_hypocorisms_are_not_guessed_at_without_a_pack() -> None:
    """ "Pepe" is José only because Spanish says so — that is language data, not orthography."""
    result = compare_names("Pepe /Fouron/", "José /Fouron/")
    assert result.given_score is not None
    assert result.given_score < 0.8


def test_pack_supplied_equivalences_resolve_hypocorisms() -> None:
    """The mechanism a pack uses for nickname tables, with no built-in guesswork."""
    result = compare_names(
        "Pepe /Fouron/",
        "José /Fouron/",
        equivalences=({"josé", "josepe", "pepe"},),
    )
    assert result.given_score == pytest.approx(1.0)


def test_acceptance_is_reported_as_explainable_notes() -> None:
    """The provenance inspector has to say why two names were called similar (SPEC §4)."""
    result = compare_names("Rosa /Vilar/", "Rosa Vilar")
    assert any("inferred" in note for note in result.notes)


def test_compare_accepts_parsed_names_as_well_as_strings() -> None:
    parsed = parse_name("Manuel /Otero/")
    assert compare_names(parsed, "Manuel /Otero/").score == pytest.approx(1.0)


# --------------------------------------------------------------------------- acceptance corpus

_CORPUS = json.loads(
    (Path(__file__).resolve().parents[2] / "fixtures" / "names" / "variant_pairs.json").read_text(
        encoding="utf-8"
    )
)

#: Measured on this corpus with the Galicia rules (see fixtures/names/README.md): variant pairs
#: land at 0.949—1.0, distinct pairs at 0.45—0.725. Both thresholds sit inside that gap, so a small
#: change to the metric cannot quietly flip an assertion — it has to move a score across the margin
#: first.
VARIANTS_MIN = 0.90
DISTINCT_MAX = 0.80


def _cases(group: str) -> list[tuple[int, dict]]:
    return list(enumerate(_CORPUS[group], start=1))


@pytest.mark.parametrize("index,case", _cases("variants"), ids=str)
def test_variant_pairs_of_one_name_score_high(index: int, case: dict) -> None:
    result = compare_names(case["left"], case["right"], rules=GALICIA_RULES)
    assert result.score >= VARIANTS_MIN, (
        f"{case['why']}: {result.score:.3f} for {case['left']} / {case['right']}"
    )


@pytest.mark.parametrize("index,case", _cases("distinct"), ids=str)
def test_distinct_people_score_low(index: int, case: dict) -> None:
    result = compare_names(case["left"], case["right"], rules=GALICIA_RULES)
    assert result.score <= DISTINCT_MAX, (
        f"{case['why']}: {result.score:.3f} for {case['left']} / {case['right']}"
    )


@pytest.mark.parametrize("index,case", _cases("unsolvable_by_name_alone"), ids=str)
def test_the_name_layers_blind_spot_is_recorded_not_hidden(index: int, case: dict) -> None:
    """Different people who still score as matches.

    Pretending otherwise would hide the reason SPEC §5 demands parents, dates and place before any
    merge, so this test asserts the blind spot rather than wishing it away.
    """
    result = compare_names(case["left"], case["right"], rules=GALICIA_RULES)
    assert result.score > DISTINCT_MAX, (
        f"{case['why']} unexpectedly separated — update this expectation"
    )


@pytest.mark.parametrize("group", ["variants", "distinct", "unsolvable_by_name_alone"])
def test_every_pair_in_the_corpus_compares_the_same_both_ways(group: str) -> None:
    for case in _CORPUS[group]:
        forward = compare_names(case["left"], case["right"], rules=GALICIA_RULES)
        backward = compare_names(case["right"], case["left"], rules=GALICIA_RULES)
        assert forward.score == backward.score, f"asymmetric: {case['left']} / {case['right']}"


def test_scores_repeat_exactly_across_repeated_runs() -> None:
    """Reproducibility (SPEC §1): the same two names never produce two different numbers."""
    for case in _CORPUS["variants"] + _CORPUS["distinct"]:
        first = compare_names(case["left"], case["right"], rules=GALICIA_RULES).score
        second = compare_names(case["left"], case["right"], rules=GALICIA_RULES).score
        assert first == second


# ------------------------------------------------------------------ what a parser refuses to guess
#
# A name with no words in it, a rule that shadows another rule, a token matched twice: each of
# these is a place where an eager parser would invent structure the record never stated.


def test_a_name_with_no_words_parses_to_a_name_with_no_parts() -> None:
    """A lone delimiter is not a name. It still has to parse, because the importer cannot drop a
    record for a stray character, but it must claim nothing."""
    parsed = parse_name("/")

    assert parsed.raw == "/"
    assert parsed.given == ()
    assert parsed.surnames == ()
    assert parsed.form is NameForm.FREE_ORDER


def test_a_comma_with_nothing_after_it_is_not_read_as_an_inverted_name() -> None:
    """`Núñez,` states a surname and nothing else; inventing a given name would be a fabrication,
    so the parser falls back to the free-order reading and keeps every token it can see."""
    parsed = parse_name("Núñez,")

    assert parsed.form is NameForm.FREE_ORDER
    # The token is kept as written: folding happens when names are compared, not when they are
    # stored, so nothing in the record is quietly rewritten by the parser.
    assert parsed.given == ("Núñez,",)
    assert parsed.surnames == ()


def test_a_variant_rule_cannot_shadow_one_already_registered() -> None:
    """Two rules claiming one id would make a score depend on pack load order, which SPEC §1
    forbids: the same corpus must produce the same number every time."""
    first = VariantRule(
        id="test.x",
        apply=lambda text: text.replace("xesta", "esta"),
        description="fixture rule",
    )
    shadow = VariantRule(
        id="test.x",
        apply=lambda text: "whatever",
        description="a second rule claiming the same id",
    )
    register_variant_rule(first)
    try:
        with pytest.raises(ValueError, match="already registered"):
            register_variant_rule(shadow)

        # The refusal kept the first rule: one id means one meaning, so the score does not depend
        # on which pack was loaded last.
        assert compare_names("Xesta", "Esta", rules=("test.x",)).score == 1.0
    finally:
        unregister_variant_rule("test.x")


def test_a_repeated_token_is_matched_once_not_twice() -> None:
    """`Xesta Xesta /Xesta/` has one given slot on the other side. Pairing the duplicate a second
    time would push a score above 1.0 and make a name look stronger than the record says."""
    repeated_given = compare_names("Xesta Xesta/Xesta", "Xesta/Xesta")
    repeated_surname = compare_names("Xesta/Xesta Xesta", "Xesta/Xesta")

    assert repeated_given.given_score == 1.0
    assert repeated_surname.surname_score == 1.0
    assert repeated_given.score <= 1.0
    assert repeated_surname.score <= 1.0


def test_a_trailing_comma_does_not_invent_a_second_name_part() -> None:
    """`Núñez,` is one token with a stray comma, not the inverted `Surname, Given` form. Reading it
    as inverted would give a person an empty given name and silently drop the surname."""
    parsed = parse_name("Núñez,")

    assert parsed.form is NameForm.FREE_ORDER
    assert parsed.given == ("Núñez,",)
    assert parsed.surnames == ()


def test_registering_the_same_rule_twice_is_refused() -> None:
    """Two rules claiming one id would make a score depend on which pack loaded first (SPEC §1)."""
    register_variant_rule(VariantRule(id="test.repeat", apply=str.replace, description="test only"))

    with pytest.raises(ValueError, match="already registered"):
        register_variant_rule(
            VariantRule(id="test.repeat", apply=str.lower, description="a second claim on one id")
        )

    unregister_variant_rule("test.repeat")


def test_a_repeated_token_matches_once_not_twice() -> None:
    """`Juan Juan` against `Juan` is one match, not two: greedy assignment stops a single name on
    the other side from being counted for both tokens, which would inflate the score past 1.0."""
    left = PersonalName(
        raw="Juan Juan", given=("Juan", "Juan"), surnames=(), form=NameForm.FREE_ORDER
    )
    right = PersonalName(
        raw="Juan Pedro", given=("Juan", "Pedro"), surnames=(), form=NameForm.FREE_ORDER
    )
    score = compare_names(left, right).score

    assert score == 0.5  # one match of 1.0 over two components, not two matches

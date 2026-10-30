"""The two packs the project ships are validated by the same loader as any hand edit (Task 1.8).

Galicia is the record side, `ar` the receiving side; between them sits the corridor the
whole project exists to survive. These tests pin the decisions the packs encode —
the 1871 civil-registration cutover, the two-surname order, the Iberian trade list — so a
future edit that drops one is a failing test, not a silent confidence shift.
"""

from __future__ import annotations

from pathlib import Path

from genealogy_pro.normalization.dates import DEFAULT_MONTH_VOCABULARY
from genealogy_pro.normalization.names import compare_names, variant_rule_ids
from genealogy_pro.normalization.places import DEFAULT_PLACE_LEVELS
from genealogy_pro.packs.loader import load_pack

PACKS_ROOT = Path(__file__).resolve().parents[3] / "packs"


def test_both_shipped_packs_load_under_the_same_rules() -> None:
    galicia = load_pack(PACKS_ROOT / "es-ES" / "galicia")
    argentina = load_pack(PACKS_ROOT / "ar")

    assert galicia.id == "es-ES.galicia"
    assert argentina.id == "ar"
    assert "gl" in galicia.languages and "es" in galicia.languages
    assert "es" in argentina.languages


def test_galicia_encodes_the_record_side_decisions() -> None:
    galicia = load_pack(PACKS_ROOT / "es-ES" / "galicia")

    by_id = {rt.id: rt for rt in galicia.record_types}
    assert by_id["parish_baptism"].tier == 1
    assert "witnesses" in by_id["parish_baptism"].expected_fields
    assert by_id["civil_birth"].from_year == 1871  # Spain's civil-registration cutover

    assert galicia.naming.surname_order == ("paternal", "maternal")
    assert galicia.naming.patronymics is True
    assert set(galicia.name_variant_rules) <= set(variant_rule_ids())
    assert "iberian_phonetics" in galicia.name_variant_rules  # opt-in, and this pack opts in
    assert "es-ES.galicia -> ar.buenos_aires" in galicia.corridors
    argentina_corridors = load_pack(PACKS_ROOT / "ar").corridors
    assert any(corridor.startswith("ar ->") for corridor in argentina_corridors)


def test_the_receiving_side_carries_the_recast_risk() -> None:
    argentina = load_pack(PACKS_ROOT / "ar")
    assert argentina.naming.castilianisation_risk is True
    ids = {rt.id for rt in argentina.record_types}
    assert {"immigration_record", "naturalisation", "cemetery_register"} <= ids
    # the trade list the recast needs is the same registry, no invented ids
    assert set(argentina.name_variant_rules) <= set(variant_rule_ids())
    for rule in ("x_j_g_swap", "ll_y_swap", "b_v_swap"):
        assert rule in argentina.name_variant_rules


def test_shipped_hypocorisms_fold_names_through_the_engine() -> None:
    galicia = load_pack(PACKS_ROOT / "es-ES" / "galicia")

    pepe = compare_names("Pepe Núñez", "José Núñez", equivalences=galicia.hypocorisms)
    assert pepe.score == 1.0
    assert any("equivalence" in note for note in pepe.notes)

    xoan = compare_names("Xoán Álvarez", "Juan Álvarez", equivalences=galicia.hypocorisms)
    assert xoan.score == 1.0


def test_no_pack_invents_a_qid() -> None:
    """Authority ids are Wikidata's to hand out (M3); a guessed qid joins places wrongly."""
    for sub in ("es-ES/galicia", "ar"):
        pack = load_pack(PACKS_ROOT / sub)
        assert pack.catalog == ()


def test_packs_feed_the_vocabularies_the_engine_already_ships() -> None:
    """Packs extend, never replace: the default month and level vocabularies stay intact."""
    galicia = load_pack(PACKS_ROOT / "es-ES" / "galicia")
    months = galicia.month_vocabulary(DEFAULT_MONTH_VOCABULARY)
    assert months.lookup("xaneiro") == 1  # Galician January, declared by the pack's month data
    assert DEFAULT_MONTH_VOCABULARY.lookup("january") == 1  # base untouched
    levels = galicia.place_vocabulary(DEFAULT_PLACE_LEVELS)
    assert levels.level_of("Freguesía") == "parish"

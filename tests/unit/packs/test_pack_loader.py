"""The pack loader validates, and validation means refusing (Task 1.8; SPEC §7).

A pack is the only way a geography enters this engine without code changes — which makes
the loader the one place where a typo can silently move confidence numbers. So every
refusal below names the exact field and value: an error that lists three possible causes
sends the researcher hunting through a hand-edited YAML file for nothing.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
import yaml

from genealogy_pro.normalization.dates import DEFAULT_MONTH_VOCABULARY
from genealogy_pro.normalization.places import DEFAULT_PLACE_LEVELS
from genealogy_pro.packs.loader import PackValidationError, load_pack

MINIMAL = {
    "id": "it-IT.test",
    "languages": ["it"],
    "record_types": [{"id": "parish_baptism", "tier": 1}],
}


def write_pack(tmp_path: Path, data: dict[str, object], name: str = "it-IT/test") -> Path:
    pack_dir = tmp_path / "packs" / name
    pack_dir.mkdir(parents=True, exist_ok=True)
    path = pack_dir / "pack.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


# ---------------------------------------------------------------- happy paths


def test_a_minimal_pack_loads_with_every_default_filled(tmp_path: Path) -> None:
    pack = load_pack(write_pack(tmp_path, MINIMAL))

    assert pack.id == "it-IT.test"
    assert pack.languages == ("it",)
    assert pack.record_types[0].id == "parish_baptism"
    assert pack.record_types[0].tier == 1
    assert pack.name_variant_rules == ()
    assert pack.corridors == ()
    assert pack.providers_free == ()
    assert pack.hypocorisms == ()


def test_a_directory_or_a_file_path_both_load(tmp_path: Path) -> None:
    path = write_pack(tmp_path, MINIMAL)
    assert load_pack(path).id == load_pack(path.parent).id


def test_a_rule_free_pack_needs_no_registry(tmp_path: Path) -> None:
    """The point of SPEC §7: a new geography with no code changes and no Iberian assumptions."""
    pack = load_pack(write_pack(tmp_path, MINIMAL))
    assert "iberian_phonetics" not in pack.name_variant_rules


# ---------------------------------------------------------------- refusals


def test_a_variant_rule_with_no_implementation_fails_loudly(tmp_path: Path) -> None:
    data = {**MINIMAL, "name_variant_rules": ["x_j_g_swap", "polish_z_s"]}
    with pytest.raises(PackValidationError, match="polish_z_s") as exc:
        load_pack(write_pack(tmp_path, data))
    # the error must also show what IS available, or every pack edit becomes a guessing game
    assert "x_j_g_swap" in str(exc.value)


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda d: d.pop("id"), "id"),
        (lambda d: d.update(id="IT-test.bad"), "id"),
        (lambda d: d.update(languages=[]), "languages"),
        (lambda d: d.update(languages=["english"]), "languages"),
        (lambda d: d.update(record_types=[]), "record_types"),
        (lambda d: d.update(record_types=[{"id": "a", "tier": 9}]), "tier"),
        (lambda d: d.update(record_types=[{"id": "a", "tier": "1"}]), "tier"),
        (
            lambda d: d.update(record_types=[{"id": "a", "tier": 1}, {"id": "a", "tier": 2}]),
            "duplicate",
        ),
        (lambda d: d.update(record_types=[{"tier": 1}]), "record_types"),
        (
            lambda d: d.update(
                record_types=[{"id": "a", "tier": 1, "from_year": 1900, "to_year": 1800}]
            ),
            "from_year",
        ),
        (lambda d: d.update(name_variant_rules=["x_j_g_swap", "x_j_g_swap"]), "duplicate"),
        (lambda d: d.update(corridors=["it-IT.test ->"]), "corridors"),
        (lambda d: d.update(corridors=["not an id shape"]), "corridors"),
        (lambda d: d.update(unknown_field=1), "unknown_field"),
        (lambda d: d.update(schema_version=2), "schema_version"),
        (lambda d: d.update(naming={"surname_order": [], "patronymics": "yes"}), "naming"),
        (
            lambda d: d.update(place_authority={"primary": "google"}),
            "place_authority",
        ),
        (
            lambda d: d.update(hypocorisms=[["josé", "pepe"], ["pepe", "pepito"]]),
            "pepe",
        ),
        (lambda d: d.update(hypocorisms=[["solo"]]), "hypocorisms"),
        (lambda d: d.update(months={"0": ["ciao"], "13": ["ciao"], "x": ["y"]}), "months"),
        (lambda d: d.update(months={"3": []}), "months"),
        (
            lambda d: d.update(
                catalog=[{"label": "Roma", "level": "city", "authority_id": "not-a-qid"}]
            ),
            "authority_id",
        ),
        (lambda d: d.update(catalog=[{"level": "city"}]), "catalog"),
        (
            lambda d: d.update(
                catalog=[{"label": "R", "level": "city", "parents": [{"level": "x"}]}]
            ),
            "parents",
        ),
    ],
)
def test_broken_packs_are_refused_by_name(tmp_path: Path, mutate: object, needle: str) -> None:
    data = {k: (list(v) if isinstance(v, list) else v) for k, v in MINIMAL.items()}
    mutate(data)  # type: ignore[operator]
    with pytest.raises(PackValidationError, match=needle):
        load_pack(write_pack(tmp_path, data))


def test_all_problems_are_reported_at_once(tmp_path: Path) -> None:
    """A hand-edited file with three mistakes should not need three edit-reload cycles."""
    data = {**MINIMAL, "languages": [], "providers_free": "not-a-list"}
    with pytest.raises(PackValidationError) as exc:
        load_pack(write_pack(tmp_path, data))
    message = str(exc.value)
    assert "languages" in message and "providers_free" in message


# ---------------------------------------------------------------- the raw file itself


def test_a_file_that_is_not_a_mapping_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "pack.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(PackValidationError, match="mapping"):
        load_pack(path)


def test_a_file_that_is_not_valid_yaml_says_so(tmp_path: Path) -> None:
    path = tmp_path / "pack.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("id: [unclosed\n", encoding="utf-8")
    with pytest.raises(PackValidationError, match="YAML"):
        load_pack(path)


def test_a_directory_without_a_pack_yaml_is_named(tmp_path: Path) -> None:
    empty = tmp_path / "nowhere"
    empty.mkdir()
    with pytest.raises(PackValidationError, match=r"no pack\.yaml"):
        load_pack(empty)


@pytest.mark.parametrize(
    ("field", "junk"),
    [
        ("hypocorisms", "just a string"),
        ("months", "just a string"),
        ("catalog", "just a mapping-as-string"),
        ("naming", "just a string"),
        ("place_levels", 5),
    ],
)
def test_a_section_of_the_wrong_shape_names_the_section(
    tmp_path: Path, field: str, junk: object
) -> None:
    with pytest.raises(PackValidationError, match=field):
        load_pack(write_pack(tmp_path, {**MINIMAL, field: junk}))


def test_catalog_parents_of_the_wrong_shape_name_the_entry(tmp_path: Path) -> None:
    data = {**MINIMAL, "catalog": [{"label": "Roma", "level": "city", "parents": "no"}]}
    with pytest.raises(PackValidationError, match="parents must be a list"):
        load_pack(write_pack(tmp_path, data))


# ---------------------------------------------------------------- the seams the engine reads


def test_months_extend_a_supplied_vocabulary_without_touching_the_base(tmp_path: Path) -> None:
    data = {**MINIMAL, "months": {1: ["janeiro"]}}  # a token no shipped language claims
    pack = load_pack(write_pack(tmp_path, data))

    extended = pack.month_vocabulary(DEFAULT_MONTH_VOCABULARY)
    assert extended.lookup("janeiro") == 1
    assert DEFAULT_MONTH_VOCABULARY.lookup("janeiro") is None  # base untouched


def test_place_levels_extend_the_default_vocabulary(tmp_path: Path) -> None:
    data = {
        **MINIMAL,
        "place_levels": {
            "keywords": {"bulvar": "boulevard"},
            "abbreviations": {"prov": "province"},
        },
    }
    pack = load_pack(write_pack(tmp_path, data))

    vocab = pack.place_vocabulary(DEFAULT_PLACE_LEVELS)
    assert vocab.level_of("Bulvar") == "boulevard"
    assert vocab.level_of("Prov. de Ourense") == "province"  # abbreviations ride along
    assert DEFAULT_PLACE_LEVELS.level_of("bulvar") is None  # base untouched


def test_catalog_entries_arrive_as_engine_objects(tmp_path: Path) -> None:
    data = {
        **MINIMAL,
        "catalog": [
            {
                "label": "Roma",
                "level": "city",
                "authority_id": "https://www.wikidata.org/wiki/Q220",
                "parents": [{"parent_label": "Lazio", "level": "region"}],
            }
        ],
    }
    pack = load_pack(write_pack(tmp_path, data))

    entry = pack.catalog[0]
    assert entry.label == "Roma"
    assert entry.authority_id == "Q220"  # normalized once, at load
    assert entry.parents[0].parent_label == "Lazio"


def test_packs_import_nothing_below_them() -> None:
    """Boundary: packs feed domain and normalization; nothing feeds on packs."""
    packs_dir = Path(__file__).resolve().parents[3] / "src" / "genealogy_pro" / "packs"
    forbidden = ("storage", "evidence", "ai", "providers", "app", "capture", "gedcom")
    for file in packs_dir.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module:
                parts = node.module.split(".")
                assert not any(part in forbidden for part in parts), (
                    f"{file.name} imports {node.module}"
                )


# ---------------------------------------------------------------- every guard is driven

# Each guard in the loader is a refusal a researcher can hit by hand-editing a YAML file. A
# branch no test reaches is a branch that will fail differently than advertised the first time
# someone types it.


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda d: d.update(record_types=[{"id": "a", "tier": 1, "note": "typo"}]), "sub-field"),
        (
            lambda d: d.update(record_types=[{"id": "a", "tier": 1, "expected_fields": "date"}]),
            "expected_fields",
        ),
        (lambda d: d.update(record_types=[{"id": "a", "tier": 1, "authority": 7}]), "authority"),
        (
            lambda d: d.update(record_types=[{"id": "a", "tier": 1, "from_year": True}]),
            "from_year",
        ),
        (lambda d: d.update(naming={"surname_order": "paternal"}), "surname_order"),
        (lambda d: d.update(name_variant_rules=["Bad Rule"]), "lowercase"),
        (lambda d: d.update(corridors=["IT.bad -> it-IT.test"]), "pack id shape"),
        (lambda d: d.update(hypocorisms=[["pepe", "\u0301"]]), "folds to nothing"),
        (lambda d: d.update(months={1: "janeiro"}), "non-empty list of spellings"),
        (lambda d: d.update(place_levels={"keywords": ["parroquia"]}), "word to level name"),
        (lambda d: d.update(catalog=[{"label": "Roma", "level": ""}]), "a level is required"),
        (
            lambda d: d.update(
                catalog=[{"label": "Roma", "level": "city", "parents": [{"parent_label": "Lazio"}]}]
            ),
            "level is required",
        ),
        (
            lambda d: d.update(
                catalog=[
                    {
                        "label": "Roma",
                        "level": "city",
                        "parents": [
                            {"parent_label": "Lazio", "level": "region", "parent_authority_id": "x"}
                        ],
                    }
                ]
            ),
            "parent_authority_id",
        ),
        (
            lambda d: d.update(
                catalog=[
                    {
                        "label": "Roma",
                        "level": "city",
                        "parents": [
                            {"parent_label": "Lazio", "level": "region", "from_year": "1800"}
                        ],
                    }
                ]
            ),
            "years must be integers",
        ),
    ],
)
def test_each_hand_edit_the_loader_guarded_is_refused_by_name(
    tmp_path: Path, mutate: object, needle: str
) -> None:
    data = {k: (list(v) if isinstance(v, list) else v) for k, v in MINIMAL.items()}
    mutate(data)  # type: ignore[operator]
    with pytest.raises(PackValidationError, match=needle):
        load_pack(write_pack(tmp_path, data))


def test_an_empty_hypocorism_group_is_skipped_not_invented(tmp_path: Path) -> None:
    """A group with no members declares nothing, so there is nothing to refuse."""
    pack = load_pack(write_pack(tmp_path, {**MINIMAL, "hypocorisms": [[]]}))
    assert pack.hypocorisms == ()


def test_an_entry_with_no_chain_is_a_valid_entry_without_one(tmp_path: Path) -> None:
    """A catalog entry may name a place and say nothing about its parents (Task 1.8)."""
    data = {**MINIMAL, "catalog": [{"label": "Roma", "level": "city", "authority_id": "Q220"}]}
    pack = load_pack(write_pack(tmp_path, data))
    assert pack.catalog[0].parents == ()


def test_a_parent_link_may_carry_no_authority(tmp_path: Path) -> None:
    data = {
        **MINIMAL,
        "catalog": [
            {
                "label": "Roma",
                "level": "city",
                "parents": [{"parent_label": "Lazio", "level": "region", "from_year": 1800}],
            }
        ],
    }
    pack = load_pack(write_pack(tmp_path, data))
    parent = pack.catalog[0].parents[0]
    assert parent.parent_authority_id is None
    assert parent.from_year == 1800


def test_a_pack_with_no_months_leaves_the_vocabulary_alone(tmp_path: Path) -> None:
    """Setting a pack that declares no month data must not change how dates read."""
    pack = load_pack(write_pack(tmp_path, MINIMAL))
    assert pack.months == {}
    assert pack.month_vocabulary(DEFAULT_MONTH_VOCABULARY) is DEFAULT_MONTH_VOCABULARY


def test_a_pack_with_no_place_levels_leaves_the_tiers_alone(tmp_path: Path) -> None:
    pack = load_pack(write_pack(tmp_path, MINIMAL))
    assert pack.place_keywords == {}
    assert pack.place_abbreviations == {}
    assert pack.place_vocabulary(DEFAULT_PLACE_LEVELS) is DEFAULT_PLACE_LEVELS


def test_a_catalog_parent_may_carry_a_wikidata_id(tmp_path: Path) -> None:
    """A jurisdiction chain is only checkable if it can name the parent authority. The loader
    normalises the id it is given instead of dropping the entry (SPEC §7, migration 0004)."""
    pack = load_pack(
        write_pack(
            tmp_path,
            {
                **MINIMAL,
                "catalog": [
                    {
                        "label": "Cambados",
                        "level": "municipality",
                        "authority_id": "Q99837",
                        "parents": [
                            {
                                "parent_label": "Pontevedra",
                                "level": "province",
                                "parent_authority_id": "q99837",
                            },
                            {"parent_label": "Galicia", "level": "community"},
                        ],
                    }
                ],
            },
        )
    )

    entry = pack.catalog[0]
    assert entry.authority_id == "Q99837"
    assert [parent.parent_authority_id for parent in entry.parents] == ["Q99837", None]


# ---------------------------------------------------------------- open registers

REGISTER = {
    "id": "example",
    "name": "Example Register",
    "search_url_template": "https://example.org/?q={surname}",
}

ACCESS = {
    "checked_on": "2026-12-20",
    "link": "ok",
    "prefill": "ignored",
    "barrier": "none",
    "interface": "form",
    "renders": "server",
    "robots": "allows",
    "terms": "allows",
    "terms_url": "https://example.org/terms",
    "notes": "Read on 2026-12-20.",
}


def with_access(access: dict[str, object]) -> dict[str, object]:
    return {**MINIMAL, "open_registers": [{**REGISTER, "access": access}]}


def test_a_valid_access_profile_loads(tmp_path: Path) -> None:
    pack = load_pack(write_pack(tmp_path, with_access(ACCESS)))

    assert pack.open_registers[0]["access"]["terms"] == "allows"  # type: ignore[index]


def test_permission_and_owner_decision_load(tmp_path: Path) -> None:
    access = {
        **ACCESS,
        "permission": {"granted_on": "2027-01-10", "note": "Email from the site."},
        "owner_decision": {"decided_on": "2027-01-10", "note": "One search per click is fine."},
    }

    pack = load_pack(write_pack(tmp_path, with_access(access)))

    assert "permission" in pack.open_registers[0]["access"]  # type: ignore[operator]


def test_a_source_without_a_profile_still_loads(tmp_path: Path) -> None:
    pack = load_pack(write_pack(tmp_path, {**MINIMAL, "open_registers": [REGISTER]}))

    assert "access" not in pack.open_registers[0]


def test_an_unknown_access_field_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PackValidationError, match="not_a_fact"):
        load_pack(write_pack(tmp_path, with_access({**ACCESS, "not_a_fact": "x"})))


def test_an_unknown_value_names_the_source_field_and_allowed_values(tmp_path: Path) -> None:
    with pytest.raises(PackValidationError) as exc:
        load_pack(write_pack(tmp_path, with_access({**ACCESS, "barrier": "maze"})))

    message = str(exc.value)
    assert "open_registers[0] (example)" in message
    assert "barrier" in message
    assert "maze" in message
    assert "image_captcha" in message


def test_a_pack_cannot_declare_its_own_method(tmp_path: Path) -> None:
    with pytest.raises(PackValidationError) as exc:
        load_pack(write_pack(tmp_path, with_access({**ACCESS, "method": "http"})))

    message = str(exc.value)
    assert "method" in message
    assert "derived from it" in message


def test_a_profile_without_a_check_date_is_refused(tmp_path: Path) -> None:
    access = {k: v for k, v in ACCESS.items() if k != "checked_on"}
    with pytest.raises(PackValidationError, match="checked_on"):
        load_pack(write_pack(tmp_path, with_access(access)))


def test_a_permission_without_a_date_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PackValidationError, match="granted_on"):
        load_pack(write_pack(tmp_path, with_access({**ACCESS, "permission": {"note": "said so"}})))

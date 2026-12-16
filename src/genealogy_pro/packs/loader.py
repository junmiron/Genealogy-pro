"""Region packs: declarative data that decides how the engine reads a place's records (SPEC §7).

Adding a geography must not require code changes — but the loader is the one place where a
typo in hand-edited YAML can silently move confidence numbers. So validation is strict by
construction: unknown fields are refused (a misspelled key is data the researcher believes
is live), rule ids must exist in the registry (a skipped rule would quietly re-score every
variant comparison), and every problem in the file is named in one error, because the
researcher editing a pack cannot debug by repeated reload.

Boundary: this package reads *domain* and *normalization* values only — never storage,
evidence, ai or app. A pack feeds engines; nothing below an engine feeds on packs.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final

import yaml

from genealogy_pro.domain.enums import SourceTier
from genealogy_pro.domain.places import JurisdictionAssertion, normalize_qid
from genealogy_pro.domain.text import canonical_token
from genealogy_pro.normalization.dates import MonthVocabulary
from genealogy_pro.normalization.names import variant_rule_ids
from genealogy_pro.normalization.places import CatalogEntry, PlaceLevelVocabulary

#: The one schema this loader understands. A future version lands as a second reader, not
#: as a silent reinterpretation of what is on disk today.
SUPPORTED_SCHEMA_VERSION: Final[int] = 1

_PACK_ID = re.compile(r"^[a-z]{2}(?:-[A-Z]{2})?(?:\.[a-z0-9_]+)?$")
_RULE_ID = re.compile(r"^[a-z0-9_]+$")
_CORRIDOR = re.compile(r"^([a-zA-Z0-9_.-]+)\s*->\s*([a-zA-Z0-9_.-]+)$")
_LANGUAGE = re.compile(r"^[a-z]{2}$")

_TOP_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "schema_version",
        "id",
        "languages",
        "record_types",
        "naming",
        "name_variant_rules",
        "paleography_hints",
        "place_authority",
        "corridors",
        "providers_free",
        "hypocorisms",
        "months",
        "place_levels",
        "catalog",
        "open_registers",
    }
)
_RECORD_FIELDS: Final[frozenset[str]] = frozenset(
    {"id", "tier", "from_year", "to_year", "expected_fields", "authority"}
)
_NAMING_FIELDS: Final[frozenset[str]] = frozenset(
    {"surname_order", "patronymics", "castilianisation_risk"}
)
_PLACE_AUTHORITY_FIELDS: Final[frozenset[str]] = frozenset(
    {"primary", "jurisdiction_chain_required"}
)
_CATALOG_FIELDS: Final[frozenset[str]] = frozenset({"label", "level", "authority_id", "parents"})
_PARENT_FIELDS: Final[frozenset[str]] = frozenset(
    {"parent_label", "level", "parent_authority_id", "from_year", "to_year"}
)
_PLACE_LEVELS_FIELDS: Final[frozenset[str]] = frozenset({"keywords", "abbreviations"})
_PLACE_AUTHORITY_PRIMARY: Final[frozenset[str]] = frozenset({"wikidata", "catalog"})

_OPEN_REGISTER_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "id",
        "name",
        "category",
        "base_url",
        "search_url_template",
        "description",
        "tier",
        "record_types",
        "authority",
        "expected_fields",
        "from_year",
        "access",
    }
)
#: A profile holds observed facts. The access *method* is derived from them
#: (providers/access.py), so it is not a field here at all.
_ACCESS_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "checked_on",
        "link",
        "prefill",
        "barrier",
        "interface",
        "renders",
        "robots",
        "terms",
        "terms_url",
        "notes",
        "permission",
        "owner_decision",
    }
)
_ACCESS_VALUES: Final[dict[str, frozenset[str]]] = {
    "link": frozenset({"ok", "broken", "unreachable", "unchecked"}),
    "prefill": frozenset({"works", "ignored", "broken", "untested"}),
    "barrier": frozenset(
        {"none", "image_captcha", "widget_captcha", "login", "blocked", "unknown"}
    ),
    "interface": frozenset({"api", "dataset", "form", "unknown"}),
    "renders": frozenset({"server", "script", "unknown"}),
    "robots": frozenset({"allows", "disallows", "unreadable"}),
    "terms": frozenset({"allows", "silent", "forbids", "unread"}),
}
_PERMISSION_FIELDS: Final[frozenset[str]] = frozenset({"granted_on", "note"})
_OWNER_DECISION_FIELDS: Final[frozenset[str]] = frozenset({"decided_on", "note"})
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class PackValidationError(ValueError):
    """A pack that cannot be trusted is refused whole, listing every problem it has."""


# --------------------------------------------------------------------------- values


@dataclass(frozen=True, slots=True)
class RecordType:
    """One document kind this geography keeps, with the tier its records carry (SPEC §5)."""

    id: str
    tier: SourceTier
    from_year: int | None = None
    to_year: int | None = None
    expected_fields: tuple[str, ...] = ()
    authority: str | None = None


@dataclass(frozen=True, slots=True)
class Naming:
    """How names are built here — order, patronymics, and the recast risk of an emigration."""

    surname_order: tuple[str, ...] = ()
    patronymics: bool = False
    castilianisation_risk: bool = False


@dataclass(frozen=True, slots=True)
class PlaceAuthority:
    """Where place identities come from, and whether the chain is mandatory."""

    primary: str = "wikidata"
    jurisdiction_chain_required: bool = True


@dataclass(frozen=True, slots=True)
class Pack:
    """One loaded, validated `pack.yaml` as frozen engine-consumable values."""

    id: str
    languages: tuple[str, ...]
    record_types: tuple[RecordType, ...]
    naming: Naming
    name_variant_rules: tuple[str, ...]
    paleography_hints: tuple[str, ...]
    place_authority: PlaceAuthority
    corridors: tuple[str, ...]
    providers_free: tuple[str, ...]
    hypocorisms: tuple[tuple[str, ...], ...] = ()
    months: Mapping[int, tuple[str, ...]] = MappingProxyType({})
    place_keywords: Mapping[str, str] = MappingProxyType({})
    place_abbreviations: Mapping[str, str] = MappingProxyType({})
    catalog: tuple[CatalogEntry, ...] = ()
    open_registers: tuple[Mapping[str, object], ...] = ()
    schema_version: int = SUPPORTED_SCHEMA_VERSION

    def month_vocabulary(self, base: MonthVocabulary) -> MonthVocabulary:
        """The base vocabulary plus this pack's month spellings; the base is never mutated."""
        if not self.months:
            return base
        return base.extended_with(self.months)

    def place_vocabulary(self, base: PlaceLevelVocabulary) -> PlaceLevelVocabulary:
        """The base tier vocabulary extended by this pack's words and abbreviations."""
        if not self.place_keywords and not self.place_abbreviations:
            return base
        return PlaceLevelVocabulary(
            keywords=MappingProxyType({**base.keywords, **self.place_keywords}),
            abbreviations=MappingProxyType({**base.abbreviations, **self.place_abbreviations}),
        )


# --------------------------------------------------------------------------- loading


def load_pack(path: str | Path) -> Pack:
    """Read ``pack.yaml`` (or the directory holding it) and validate every field of it.

    Raises:
        PackValidationError: the file is missing, unreadable, or holds anything this schema
            does not define — one message, one line per problem.
    """
    target = Path(path)
    if target.is_dir():
        target = target / "pack.yaml"
    if not target.is_file():
        raise PackValidationError(f"{path}: no pack.yaml found")
    try:
        raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PackValidationError(f"{target}: cannot be read as YAML: {exc}") from exc

    problems: list[str] = []
    if not isinstance(raw, dict):
        raise PackValidationError(
            f"{target.name}: a pack is a mapping of fields, not {type(raw).__name__}"
        )

    unknown = sorted(set(raw) - _TOP_FIELDS)
    for key in unknown:
        problems.append(f"unknown field {key!r}; this schema defines {sorted(_TOP_FIELDS)}")

    version = raw.get("schema_version", SUPPORTED_SCHEMA_VERSION)
    if version != SUPPORTED_SCHEMA_VERSION:
        problems.append(
            f"schema_version {version!r}: this build understands {SUPPORTED_SCHEMA_VERSION} only"
        )

    pack_id = _text(raw.get("id"), "id", problems)
    if pack_id is not None and not _PACK_ID.match(pack_id):
        problems.append(
            f"id {pack_id!r}: a pack id is 'xx', 'xx-XX', or one dotted region suffix "
            "(ar, es-ES.galicia) — it namespaces every place and record id the pack defines"
        )

    languages = _string_list(raw.get("languages"), "languages", problems, required=True)
    for language in languages:
        if not _LANGUAGE.match(language):
            problems.append(f"languages entry {language!r}: use two lowercase letters (gl, es)")

    record_types = _record_types(raw.get("record_types"), problems)
    naming = _naming(raw.get("naming"), problems)
    rules = _variant_rules(raw.get("name_variant_rules"), problems)
    hints = _string_list(raw.get("paleography_hints"), "paleography_hints", problems)
    place_authority = _place_authority(raw.get("place_authority"), problems)
    corridors = _corridors(raw.get("corridors"), problems)
    providers = _string_list(raw.get("providers_free"), "providers_free", problems)
    hypocorisms = _hypocorisms(raw.get("hypocorisms"), problems)
    months = _months(raw.get("months"), problems)
    keywords, abbreviations = _place_levels(raw.get("place_levels"), problems)
    catalog = _catalog(raw.get("catalog"), problems)
    open_registers = _open_registers(raw.get("open_registers"), problems)

    if problems:
        located = "\n".join(f"  - {problem}" for problem in problems)
        raise PackValidationError(f"{target} is not a valid pack:\n{located}")

    assert pack_id is not None  # validated above: required text
    return Pack(
        id=pack_id,
        languages=languages,
        record_types=record_types,
        naming=naming,
        name_variant_rules=rules,
        paleography_hints=hints,
        place_authority=place_authority,
        corridors=corridors,
        providers_free=providers,
        hypocorisms=hypocorisms,
        months=months,
        place_keywords=keywords,
        place_abbreviations=abbreviations,
        catalog=catalog,
        open_registers=open_registers,
    )


# --------------------------------------------------------------------------- field readers
#
# Every reader reports into `problems` and returns a safe value, so one load lists every
# mistake in the file instead of stopping at the first.


def _text(value: object, field: str, problems: list[str]) -> str | None:
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{field}: required text is missing")
        return None
    return value.strip()


def _known(
    value: object, field: str, allowed: frozenset[str], problems: list[str]
) -> dict[str, object]:
    if not isinstance(value, dict):
        problems.append(f"{field}: expected a mapping")
        return {}
    for key in sorted(set(value) - allowed):
        problems.append(f"{field}: unknown sub-field {key!r}; allowed {sorted(allowed)}")
    return dict(value)


def _string_list(
    value: object, field: str, problems: list[str], *, required: bool = False
) -> tuple[str, ...]:
    if value is None:
        if required:
            problems.append(f"{field}: required, and empty")
        return ()
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        problems.append(f"{field}: expected a list of non-empty strings, got {value!r}")
        return ()
    if required and not value:
        problems.append(f"{field}: required, and empty")
    items = tuple(str(item).strip() for item in value)
    duplicates = sorted({item for item in items if items.count(item) > 1})
    if duplicates:
        problems.append(f"{field}: duplicate entries {duplicates}")
    return items


def _flag(value: object, field: str, problems: list[str]) -> bool:
    if value is None:
        return False
    if not isinstance(value, bool):
        problems.append(f"{field}: expected true or false, got {value!r}")
        return False
    return value


def _record_types(value: object, problems: list[str]) -> tuple[RecordType, ...]:
    if not isinstance(value, list) or not value:
        problems.append("record_types: required, non-empty list of record kinds")
        return ()
    seen: set[str] = set()
    result: list[RecordType] = []
    for entry in value:
        fields = _known(entry, "record_types[]", _RECORD_FIELDS, problems)
        kind_id = fields.get("id")
        if not isinstance(kind_id, str) or not kind_id.strip():
            problems.append(f"record_types[]: each record kind needs an id, got {entry!r}")
            continue
        kind_id = kind_id.strip()
        if kind_id in seen:
            problems.append(f"record_types: duplicate record id {kind_id!r}")
            continue
        seen.add(kind_id)

        tier_value = fields.get("tier")
        tier: SourceTier | None = None
        if (
            isinstance(tier_value, int)
            and not isinstance(tier_value, bool)
            and 1 <= tier_value <= 5
        ):
            tier = SourceTier(tier_value)
        else:
            problems.append(
                f"record_types {kind_id!r}: tier must be an integer 1-5, got {tier_value!r}"
            )

        from_year = _year(fields.get("from_year"), kind_id, "from_year", problems)
        to_year = _year(fields.get("to_year"), kind_id, "to_year", problems)
        if from_year is not None and to_year is not None and from_year > to_year:
            problems.append(
                f"record_types {kind_id!r}: from_year {from_year} is after to_year {to_year}"
            )

        expected = fields.get("expected_fields")
        if expected is None:
            expected_fields: tuple[str, ...] = ()
        elif not isinstance(expected, list) or not all(
            isinstance(f, str) and f.strip() for f in expected
        ):
            problems.append(f"record_types {kind_id!r}: expected_fields must be a list of names")
            expected_fields = ()
        else:
            expected_fields = tuple(str(f).strip() for f in expected)

        authority = fields.get("authority")
        if authority is not None and (not isinstance(authority, str) or not authority.strip()):
            problems.append(f"record_types {kind_id!r}: authority, when given, must be text")
            authority = None

        if tier is not None:
            result.append(
                RecordType(
                    id=kind_id,
                    tier=tier,
                    from_year=from_year,
                    to_year=to_year,
                    expected_fields=expected_fields,
                    authority=None if authority is None else str(authority).strip(),
                )
            )
    return tuple(result)


def _year(value: object, kind_id: str, field: str, problems: list[str]) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        problems.append(
            f"record_types {kind_id!r}: {field} must be a year (integer), got {value!r}"
        )
        return None
    return value


def _naming(value: object, problems: list[str]) -> Naming:
    if value is None:
        return Naming()
    fields = _known(value, "naming", _NAMING_FIELDS, problems)
    order_value = fields.get("surname_order")
    if order_value is None:
        order: tuple[str, ...] = ()
    elif not isinstance(order_value, list) or not all(
        isinstance(part, str) and part.strip() for part in order_value
    ):
        problems.append("naming: surname_order must be a list of position names")
        order = ()
    else:
        order = tuple(str(part).strip() for part in order_value)
    return Naming(
        surname_order=order,
        patronymics=_flag(fields.get("patronymics"), "naming.patronymics", problems),
        castilianisation_risk=_flag(
            fields.get("castilianisation_risk"), "naming.castilianisation_risk", problems
        ),
    )


def _variant_rules(value: object, problems: list[str]) -> tuple[str, ...]:
    rules = _string_list(value, "name_variant_rules", problems)
    for rule in rules:
        if not _RULE_ID.match(rule):
            problems.append(
                f"name_variant_rules entry {rule!r}: ids are lowercase with underscores"
            )
    available = set(variant_rule_ids())
    missing = sorted({rule for rule in rules if rule not in available})
    if missing:
        problems.append(
            f"name_variant_rules {missing}: no registered rule provides them — an unimplemented "
            f"id fails validation rather than being skipped (available: {sorted(available)})"
        )
    return rules


def _place_authority(value: object, problems: list[str]) -> PlaceAuthority:
    if value is None:
        return PlaceAuthority()
    fields = _known(value, "place_authority", _PLACE_AUTHORITY_FIELDS, problems)
    primary = fields.get("primary", "wikidata")
    if not isinstance(primary, str) or primary not in _PLACE_AUTHORITY_PRIMARY:
        problems.append(
            f"place_authority.primary {primary!r}: one of {sorted(_PLACE_AUTHORITY_PRIMARY)}"
        )
        primary = "wikidata"
    chain = fields.get("jurisdiction_chain_required")
    required = (
        True
        if chain is None
        else _flag(chain, "place_authority.jurisdiction_chain_required", problems)
    )
    return PlaceAuthority(primary=primary, jurisdiction_chain_required=required)


def _corridors(value: object, problems: list[str]) -> tuple[str, ...]:
    entries = _string_list(value, "corridors", problems)
    result: list[str] = []
    for entry in entries:
        match = _CORRIDOR.match(entry)
        if match is None:
            problems.append(
                f"corridors entry {entry!r}: write it as 'origin.id -> target.id' with one arrow"
            )
            continue
        origin, target = match.group(1), match.group(2)
        for endpoint in (origin, target):
            if not _PACK_ID.match(endpoint):
                problems.append(f"corridors entry {entry!r}: {endpoint!r} is not a pack id shape")
        result.append(f"{origin} -> {target}")
    return tuple(result)


def _hypocorisms(value: object, problems: list[str]) -> tuple[tuple[str, ...], ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        problems.append(f"hypocorisms: expected a list of equivalence groups, got {value!r}")
        return ()
    groups: list[tuple[str, ...]] = []
    seen: dict[str, int] = {}
    for index, group in enumerate(value, start=1):
        members = _string_list(group, f"hypocorisms group {index}", problems)
        if not members:
            continue
        if len(members) < 2:
            problems.append(
                f"hypocorisms group {index} {list(members)}: one name is not an equivalence; "
                "a group names names that stand for each other"
            )
            continue
        for member in members:
            folded = canonical_token(member)
            if not folded:
                problems.append(f"hypocorisms group {index}: {member!r} folds to nothing")
                continue
            if folded in seen:
                problems.append(
                    f"hypocorisms: {member!r} appears in groups {seen[folded]} and {index}; "
                    "overlapping groups assert transitivity the engine does not apply"
                )
            else:
                seen[folded] = index
        groups.append(members)
    return tuple(groups)


def _months(value: object, problems: list[str]) -> Mapping[int, tuple[str, ...]]:
    if value is None:
        return MappingProxyType({})
    if not isinstance(value, dict):
        problems.append(f"months: expected a mapping of month number to spellings, got {value!r}")
        return MappingProxyType({})
    months: dict[int, tuple[str, ...]] = {}
    for key, spellings in value.items():
        if isinstance(key, bool) or not isinstance(key, int) or not 1 <= key <= 12:
            problems.append(f"months: key {key!r} must be a month number 1-12")
            continue
        if (
            not isinstance(spellings, list)
            or not spellings
            or not all(
                isinstance(spelling, str) and canonical_token(spelling) for spelling in spellings
            )
        ):
            problems.append(
                f"months {key}: expected a non-empty list of spellings that fold to something"
            )
            continue
        months[key] = tuple(str(spelling) for spelling in spellings)
    return MappingProxyType(months)


def _place_levels(
    value: object, problems: list[str]
) -> tuple[Mapping[str, str], Mapping[str, str]]:
    if value is None:
        return MappingProxyType({}), MappingProxyType({})
    fields = _known(value, "place_levels", _PLACE_LEVELS_FIELDS, problems)
    keywords = _level_map(fields.get("keywords"), "place_levels.keywords", problems)
    abbreviations = _level_map(fields.get("abbreviations"), "place_levels.abbreviations", problems)
    return keywords, abbreviations


def _level_map(value: object, field: str, problems: list[str]) -> Mapping[str, str]:
    if value is None:
        return MappingProxyType({})
    if not isinstance(value, dict) or not all(
        isinstance(word, str) and word.strip() and isinstance(level, str) and level.strip()
        for word, level in value.items()
    ):
        problems.append(f"{field}: expected a mapping of word to level name")
        return MappingProxyType({})
    return MappingProxyType({canonical_token(word): level.strip() for word, level in value.items()})


def _catalog(value: object, problems: list[str]) -> tuple[CatalogEntry, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        problems.append(f"catalog: expected a list of entries, got {value!r}")
        return ()
    entries: list[CatalogEntry] = []
    for index, item in enumerate(value, start=1):
        fields = _known(item, f"catalog entry {index}", _CATALOG_FIELDS, problems)
        label = fields.get("label")
        level = fields.get("level")
        if not isinstance(label, str) or not label.strip():
            problems.append(
                f"catalog entry {index}: a label is required — an entry has to name a place"
            )
            continue
        if not isinstance(level, str) or not level.strip():
            problems.append(f"catalog entry {index}: a level is required")
            continue

        raw_authority = fields.get("authority_id")
        authority_id: str | None = None
        if raw_authority is not None:
            authority_id = normalize_qid(str(raw_authority))
            if authority_id is None:
                problems.append(
                    f"catalog entry {index!r}: authority_id {raw_authority!r} is not a qid; "
                    "authority ids arrive from Wikidata (M3), a pack never invents one"
                )
                continue

        parents = _parents(fields.get("parents"), index, problems)

        entries.append(
            CatalogEntry(
                label=label.strip(),
                level=level.strip(),
                authority_id=authority_id,
                parents=parents,
            )
        )
    return tuple(entries)


def _parents(value: object, index: int, problems: list[str]) -> tuple[JurisdictionAssertion, ...]:
    """The chain links of one catalog entry, each an assertion the pack actually states."""
    if value is None:
        return ()
    if not isinstance(value, list):
        problems.append(f"catalog entry {index}: parents must be a list of assertions")
        return ()
    parents: list[JurisdictionAssertion] = []
    for parent_index, parent in enumerate(value, start=1):
        label_word = f"catalog entry {index} parents[{parent_index}]"
        parent_fields = _known(parent, label_word, _PARENT_FIELDS, problems)
        parent_label = parent_fields.get("parent_label")
        parent_level = parent_fields.get("level")
        if not isinstance(parent_label, str) or not parent_label.strip():
            problems.append(
                f"{label_word}: parent_label is required — a chain link has to name the parent"
            )
            continue
        if not isinstance(parent_level, str) or not parent_level.strip():
            problems.append(f"{label_word}: level is required")
            continue
        parent_authority = parent_fields.get("parent_authority_id")
        normalised_parent_authority = None
        if parent_authority is not None:
            normalised_parent_authority = normalize_qid(str(parent_authority))
            if normalised_parent_authority is None:
                problems.append(
                    f"{label_word}: parent_authority_id {parent_authority!r} is not a qid"
                )
                continue
        parents.append(
            JurisdictionAssertion(
                parent_label=parent_label.strip(),
                level=parent_level.strip(),
                parent_authority_id=normalised_parent_authority,
                from_year=_catalog_year(parent_fields.get("from_year"), index, problems),
                to_year=_catalog_year(parent_fields.get("to_year"), index, problems),
            )
        )
    return tuple(parents)


def _catalog_year(value: object, index: int, problems: list[str]) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        problems.append(f"catalog entry {index}: years must be integers, got {value!r}")
        return None
    return value


def _open_registers(value: object, problems: list[str]) -> tuple[Mapping[str, object], ...]:
    """Read every open register, validating the optional access profile it carries.

    The profile is facts only. A pack that declares the method itself is refused as an
    unknown field: one edited word must never turn a forbidden site into an automated one.
    """
    if value is None:
        return ()
    if not isinstance(value, list):
        problems.append(f"open_registers: expected a list, got {type(value).__name__}")
        return ()
    registers: list[Mapping[str, object]] = []
    for index, raw in enumerate(value):
        where = f"open_registers[{index}]"
        if not isinstance(raw, dict):
            problems.append(f"{where}: expected a mapping")
            continue
        source_id = raw.get("id")
        if isinstance(source_id, str) and source_id.strip():
            where = f"open_registers[{index}] ({source_id.strip()})"
        else:
            problems.append(f"{where}: every source needs an id")
        for key in sorted(set(raw) - _OPEN_REGISTER_FIELDS):
            problems.append(
                f"{where}: unknown field {key!r}; allowed {sorted(_OPEN_REGISTER_FIELDS)}"
            )
        access = raw.get("access")
        if access is not None:
            _access_profile(access, where, problems)
        registers.append(MappingProxyType(dict(raw)))
    return tuple(registers)


def _access_profile(value: object, where: str, problems: list[str]) -> None:
    """Validate one source's access profile: known fields, known values, dated."""
    if not isinstance(value, dict):
        problems.append(f"{where}.access: expected a mapping")
        return
    for key in sorted(set(value) - _ACCESS_FIELDS):
        hint = (
            " -- a pack records what was observed; the method is derived from it"
            if key in {"method", "mode"}
            else ""
        )
        problems.append(
            f"{where}.access: unknown field {key!r}; allowed {sorted(_ACCESS_FIELDS)}{hint}"
        )
    checked_on = value.get("checked_on")
    if not isinstance(checked_on, str) or not _ISO_DATE.match(checked_on):
        problems.append(f"{where}.access.checked_on: required as YYYY-MM-DD, got {checked_on!r}")
    for field_name, allowed in _ACCESS_VALUES.items():
        if field_name not in value:
            continue
        given = value[field_name]
        if given not in allowed:
            problems.append(
                f"{where}.access.{field_name}: {given!r} is not one of {sorted(allowed)}"
            )
    for field_name in ("terms_url", "notes"):
        if field_name in value and not isinstance(value[field_name], str):
            problems.append(f"{where}.access.{field_name}: expected text")
    for field_name, allowed in (
        ("permission", _PERMISSION_FIELDS),
        ("owner_decision", _OWNER_DECISION_FIELDS),
    ):
        if field_name not in value:
            continue
        holder = _known(value[field_name], f"{where}.access.{field_name}", allowed, problems)
        dated = "granted_on" if field_name == "permission" else "decided_on"
        given_date = holder.get(dated)
        if not isinstance(given_date, str) or not _ISO_DATE.match(given_date):
            problems.append(f"{where}.access.{field_name}.{dated}: required as YYYY-MM-DD")
        if "note" in holder and not isinstance(holder["note"], str):
            problems.append(f"{where}.access.{field_name}.note: expected text")

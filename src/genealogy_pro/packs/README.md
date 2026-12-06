# packs

## Overview
`genealogy_pro.packs` loads and validates genealogy country/region packs (YAML) and resolves built-in pack IDs/paths. Packs provide record types, naming/place rules, month vocabularies, place catalogs, and other locale-specific metadata.

## Interface
- `PackNotFoundError(FileNotFoundError)`: unknown/missing pack id. [`registry.py:PackNotFoundError`]
- `packs_dir`, `pack_ids`, `pack_path`, `load_pack_by_id`: registry helpers for discovering/loading built-in packs. [`registry.py:packs_dir`, `registry.py:pack_ids`, `registry.py:pack_path`, `registry.py:load_pack_by_id`]
- `PackValidationError(ValueError)`: schema/validation failure for a pack definition. [`loader.py:PackValidationError`]
- Pack data models: `RecordType`, `Naming`, `PlaceAuthority`, `Pack`. [`loader.py:RecordType`, `loader.py:Pack`]
- `load_pack(path) -> Pack`: reads and validates a pack YAML file into a `Pack`. [`loader.py:load_pack`]
- Internal validators/normalizers (IDs, record types, years, naming, place authority, corridors, hypocorisms, months, place levels/catalog). [`loader.py:_record_types`, `loader.py:_place_authority`, `loader.py:_catalog`]

## Invariants
- Pack IDs and rule IDs must match the loader's validation patterns; invalid packs raise `PackValidationError`. [`loader.py:_PACK_ID`, `loader.py:_RULE_ID`, `loader.py:load_pack`]
- Built-in pack resolution is constrained to the packs directory and known IDs. [`registry.py:pack_path`, `registry.py:load_pack_by_id`]
- Loader returns structured immutable-style pack data (`Pack`/dataclass models) used by normalization/provider logic. [`loader.py:Pack`, `loader.py:load_pack`]

## Side Effects
- Reads pack YAML files from disk. [`loader.py:load_pack`, `registry.py:load_pack_by_id`]
- Uses an in-process cache for loaded packs (`_cached_pack`). [`registry.py:_cached_pack`]

## Verification
- Run: `pytest`

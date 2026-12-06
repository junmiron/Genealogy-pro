# normalization

## Overview
`genealogy_pro.normalization` parses and compares genealogical names, dates, and places. It provides deterministic parsing/formatting helpers, phonetic/similarity name comparison with configurable variant rules, date parsing across calendars/month vocabularies, and place parsing/resolution against catalog entries.

## Interface
- Names: `NameForm`, `PersonalName`, `parse_name`, `jaro`, `jaro_winkler`, `phonetic_key`, variant rule registry (`VariantRule`, `register_variant_rule`, `unregister_variant_rule`, `variant_rule_ids`, `rule_for`, `apply_rules`), `NameComparison`, `compare_names`. [`names.py:NameForm`, `names.py:PersonalName`, `names.py:parse_name`, `names.py:compare_names`]
- Dates: `MonthVocabulary`, `DEFAULT_MONTH_VOCABULARY`, `parse_date`, `format_date` and calendar/date parsing helpers. [`dates.py:MonthVocabulary`, `dates.py:parse_date`, `dates.py:format_date`]
- Places: `PlaceLevelVocabulary`, `DEFAULT_PLACE_LEVELS`, `PlaceComponent`, `ParsedPlace`, `parse_place_string`, `CatalogEntry`, `PlaceResolver` protocol, `CatalogPlaceResolver`. [`places.py:PlaceLevelVocabulary`, `places.py:parse_place_string`, `places.py:CatalogPlaceResolver`]

## Invariants
- Parsing functions are pure/deterministic for the same input and vocabularies/rules. [`names.py:parse_name`, `dates.py:parse_date`, `places.py:parse_place_string`]
- Name comparison combines token/phonetic/rule-based equivalence and returns structured `NameComparison` scores/explanations. [`names.py:compare_names`, `names.py:NameComparison`]
- Date parsing supports month vocabularies/calendars and returns structured genealogical date objects; formatting round-trips supported forms. [`dates.py:parse_date`, `dates.py:format_date`]
- Place parsing splits place strings into components/levels and resolver matches against catalog entries with explicit no-match/ambiguity handling. [`places.py:parse_place_string`, `places.py:CatalogPlaceResolver`]

## Side Effects
- No database/network/file side effects in normalization functions (in-memory parsing/comparison only).

## Verification
- Run: `pytest`

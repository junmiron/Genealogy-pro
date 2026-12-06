# privacy

## Overview
`genealogy_pro.privacy` derives living/deceased judgments and applies redaction to person/document data. It combines stored living state and life-event signals to decide visibility, then masks fields that must not be exposed for living people.

## Interface
- `PersonSnapshot`, `LifeStatement`, `LivingJudgement`: models for living-status inputs/decisions. [`living.py:PersonSnapshot`, `living.py:LifeStatement`, `living.py:LivingJudgement`]
- `statements_from_rows(...)`: converts DB rows into life statements. [`living.py:statements_from_rows`]
- `judgement_from_record(person_id, label, stored: TriState) -> LivingJudgement`: judgment based on stored record state. [`living.py:judgement_from_record`]
- `derive_living(...) -> LivingJudgement`: derives living status from snapshot/statements/rules. [`living.py:derive_living`]
- `render_living_report(judgements, headline) -> str`: renders a human-readable report. [`living.py:render_living_report`]
- `Redaction` (frozen dataclass): redaction result for a person record. [`redact.py:Redaction`]
- `redact_person(record: PersonRecord, judgement: LivingJudgement) -> Redaction`: redacts person fields according to judgement. [`redact.py:redact_person`]
- `redact_document(...)`: applies redaction to document/report structures containing person data. [`redact.py:redact_document`]

## Invariants
- Living/deceased decisions are explicit `LivingJudgement` values, not ad-hoc booleans. [`living.py:LivingJudgement`, `living.py:derive_living`]
- Redaction withholds configured person fields when judgement requires it and reports withheld field names. [`redact.py:_withheld_fields`, `redact.py:redact_person`]
- Redaction is based on stored/derived judgement inputs, not UI state. [`redact.py:redact_person`, `living.py:derive_living`]

## Side Effects
- Pure in-memory transformations/report rendering; no DB/network/file writes.

## Verification
- Run: `pytest`

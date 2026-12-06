# parse

## Overview
`genealogy_pro.gedcom.parse` defines GEDCOM parse models and record structures used by the tokenizer/importer pipeline.

## Interface
- `model.py`: parsed GEDCOM node/model types. [`model.py:*`]
- `records.py`: record-level typed representations/helpers. [`records.py:*`]
- `__init__.py`: package exports.

## Invariants
- Parse models represent GEDCOM structure before/for domain mapping; they do not perform DB writes.

## Side Effects
- None (data structures/parsing helpers only).

## Verification
- Run: `pytest`

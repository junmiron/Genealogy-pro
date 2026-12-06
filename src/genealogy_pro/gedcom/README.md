# gedcom

## Overview
`genealogy_pro.gedcom` parses, maps, imports, and exports GEDCOM data. It includes tokenization/parsing models, GEDCOM-to-domain mapping, importer, gap/repair reporting, and serialization/writing.

## Interface
- Parse/model: `tokenizer.py`, `parse/*` (`model.py`, `records.py`) for GEDCOM line/token/record structures. [`tokenizer.py:*`, `parse/model.py:*`, `parse/records.py:*`]
- Mapping/import: `mapping.py`, `importer.py`, `gaps.py`, `repair.py`, `report.py`. [`mapping.py:*`, `importer.py:*`, `gaps.py:*`]
- Serialize/export: `serialize/*` (`document.py`, `writer.py`) and `escape.py`. [`serialize/document.py:*`, `serialize/writer.py:*`, `escape.py:*`]

## Invariants
- GEDCOM import maps external records into domain entities/claims with provenance-aware storage operations. [`importer.py:*`, `mapping.py:*`]
- Parsing/serialization preserve GEDCOM structure/escaping rules via tokenizer/escape helpers. [`tokenizer.py:*`, `escape.py:*`]
- Gaps/repairs are reported explicitly rather than silently dropped. [`gaps.py:*`, `repair.py:*`, `report.py:*`]

## Side Effects
- Reads GEDCOM files/strings; import writes mapped records into the database. [`importer.py:*`]
- Export/serialization writes GEDCOM text/files. [`serialize/writer.py:*`]

## Verification
- Run: `pytest`

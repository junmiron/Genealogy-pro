# serialize

## Overview
`genealogy_pro.gedcom.serialize` builds and writes GEDCOM output documents from internal data.

## Interface
- `document.py`: GEDCOM document/line structure assembly. [`document.py:*`]
- `writer.py`: serialization/writing helpers. [`writer.py:*`]
- `__init__.py`: package exports.

## Invariants
- Serialization emits GEDCOM-formatted output through explicit document/writer helpers.

## Side Effects
- Writes GEDCOM text to streams/files when writer APIs are invoked.

## Verification
- Run: `pytest`

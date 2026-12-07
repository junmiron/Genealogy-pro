"""Parser stage of the GEDCOM pipeline: tokenizer output to a pure intermediate model.

Modules are imported by path -- `parse.model`, `parse.records` -- so a caller depends on the piece
it needs (openspec/config.yaml). The model is deliberately free of domain entities: it is what
the domain
mapping (slice 5) and the serializer (Task 1.6) both read from, and it must never lose a line.
"""

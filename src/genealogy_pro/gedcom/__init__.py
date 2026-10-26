"""GEDCOM 5.5.1 import pipeline: tokenizer, parser, repair report and importer.

The MyHeritage export profile (docs/myheritage-export-profile.md) is the build target; every other
export must survive through the same path. Each record keeps its complete verbatim line list so the
serializer can write it back byte-stably (docs/gedcom-domain-mapping.md, section 10).
"""

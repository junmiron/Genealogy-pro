"""Serializer stage of the GEDCOM pipeline: a parse back to bytes (mapping doc, section 10).

Modules are imported by path -- `serialize.document` -- matching `parse.records`, so a caller
depends on the piece it needs. The serializer reads only the intermediate model: it never consults
the database, so an export cannot quietly carry a field the import never saw.
"""

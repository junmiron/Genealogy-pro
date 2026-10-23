"""Versioned SQL migrations. Files are named `NNNN_name.sql` and applied in version order.

A migration that has run anywhere is immutable: the runner records its checksum and refuses to
continue if the file changes afterwards. Corrections are new files, never edits.
"""

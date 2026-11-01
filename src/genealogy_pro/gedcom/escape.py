"""GEDCOM's special-character table, in both directions (mapping doc §3, Task 1.16).

5.5.1 has no quoting: four sequences stand in for characters a line cannot hold. The writer
escapes them and the importer reads them back, so the table lives in one place. An export that
escapes and an import that does not decode turn a quoted extract's newline into the literal text
`_X_` — a witness whose text has quietly changed shape.

`&` itself has no escape in the standard table, so a value holding the two-character sequence `&#`
is read as `@`. That is the format's own ambiguity, not a choice made here; it is named in the loss
report when an export would hit it.
"""

from __future__ import annotations

from typing import Final

#: (character, sequence) pairs. Order matters on both ways round: the writer escapes the plain
#: characters before a decoded value can be read as a sequence, and the reader decodes the
#: two-character sequences before the underscore ones, so nothing decoded here is mistaken for an
#: escape.
TABLE: Final[tuple[tuple[str, str], ...]] = (
    ("\r", "_R_"),
    ("\n", "_X_"),
    ("@", "&#"),
    ("/", "&/"),
)

#: The sequences themselves, so a line can be split without cutting one in half.
ESCAPE_SEQUENCES: Final[frozenset[str]] = frozenset(sequence for _, sequence in TABLE)


def escape_value(text: str) -> str:
    """Write one value so no line can break where GEDCOM does not allow it."""
    for character, sequence in TABLE:
        text = text.replace(character, sequence)
    return text


def unescape_value(text: str) -> str:
    """Read one value back the way it was written."""
    for character, sequence in reversed(TABLE):
        text = text.replace(sequence, character)
    return text

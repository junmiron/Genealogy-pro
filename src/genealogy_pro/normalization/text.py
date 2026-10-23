"""Text folding shared by the normalisers (SPEC.md §10).

Folding is for *matching* only. Raw text from a record is never replaced by its folded form — an
accent or a letter like ``ł`` is evidence about origin, and Task 0.4 must be able to show it.
"""

from __future__ import annotations

import unicodedata


def fold_accents(text: str) -> str:
    """Strip diacritics so ``Muñoz`` matches ``Munoz`` and ``września`` matches ``wrzesnia``.

    Deliberately lossy and deliberately separate from comparison scoring: folding decides candidate
    equality cheaply, while the score that reaches a researcher keeps the distinction (Task 0.4).
    """
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return unicodedata.normalize("NFC", stripped)


def canonical_token(text: str) -> str:
    """Lower-cased, accent-free form used as a lookup key for month and qualifier vocabulary."""
    return fold_accents(text).casefold().strip()

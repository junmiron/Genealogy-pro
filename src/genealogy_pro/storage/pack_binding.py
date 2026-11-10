"""Which region pack a database is working under (SPEC §7, Task 1.8 wiring).

A pack is declarative data: record kinds, month spellings, tier keywords, name rules.
:mod:`genealogy_pro.packs.loader` validates one, and the vocabulary objects in
:mod:`genealogy_pro.normalization` are built so a pack can extend them. What was missing is the
hand-off — nothing at runtime chose a pack, so a new geography still meant editing the shipped
defaults. This module is that hand-off.

Two decisions are deliberate:

* **A pack is a property of the database, not of a record.** The active pack id lives in the
  existing ``meta`` key/value table under ``active_pack``. No migration is needed, and no research
  row is involved: ``meta`` is import bookkeeping (SPEC §4), so setting a pack writes no
  :class:`ProvenanceEvent` and cannot look like a research decision.
* **Nothing is guessed.** If no pack is set, the shipped defaults apply. A tool that silently
  picked a region from a surname would read a Galician "parroquia" as an Argentine "partido"
  without anyone deciding it — the same refusal-to-infer that keeps lineage out of transcription
  (SPEC §4 rule 3).

The binding lives in storage because it reads and writes rows; the pack itself stays in
:mod:`genealogy_pro.packs`, which imports nothing below domain and normalization.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Final

from genealogy_pro.normalization.dates import DEFAULT_MONTH_VOCABULARY, MonthVocabulary
from genealogy_pro.packs.loader import Pack
from genealogy_pro.packs.registry import (
    PackNotFoundError,
    load_pack_by_id,
    pack_ids,
    packs_dir,
)
from genealogy_pro.storage.repositories import MetaRepository

#: The `meta` key holding the pack id this database reads its region vocabulary from.
ACTIVE_PACK_KEY: Final = "active_pack"


def set_active_pack(
    conn: sqlite3.Connection, pack_id: str, *, root: Path | None = None, at: datetime | None = None
) -> Pack:
    """Bind a pack to this database, refusing a pack that will not load.

    Raises:
        PackNotFoundError: no pack answers that id.
        PackValidationError: the pack exists but is invalid — it is never partially applied.
    """
    pack = load_pack_by_id(pack_id, root)
    MetaRepository(conn).set(ACTIVE_PACK_KEY, pack.id, at=at)
    conn.commit()
    return pack


def clear_active_pack(conn: sqlite3.Connection, *, at: datetime | None = None) -> None:
    """Fall back to the shipped defaults: the key is removed, not set to a magic value."""
    conn.execute("DELETE FROM meta WHERE key = ?", (ACTIVE_PACK_KEY,))
    conn.commit()
    del at  # `meta` rows are bookkeeping; nothing is stamped when a setting is cleared.


def active_pack(conn: sqlite3.Connection, *, root: Path | None = None) -> Pack | None:
    """The pack this database chose, or ``None`` when nobody chose one.

    Raises:
        PackNotFoundError: a pack was set and later removed from disk. Refusing is the honest
            answer; falling back to defaults would quietly change how dates read.

    The pack file is read once per (id, directory) per process: scoring reads the vocabulary for
    every claim it touches, and re-opening the same YAML 100,000 times would turn a fast import
    into a disk-bound one. A pack edited on disk is picked up by the next run.
    """
    pack_id = MetaRepository(conn).get(ACTIVE_PACK_KEY)
    if pack_id is None:
        return None
    try:
        return load_pack_by_id(pack_id, root)
    except PackNotFoundError as exc:
        available = ", ".join(pack_ids(root)) or "none"
        raise PackNotFoundError(
            f"this database names {pack_id!r}, but no pack answers it under {packs_dir(root)}; "
            f"available: {available}"
        ) from exc


def month_vocabulary(conn: sqlite3.Connection, *, root: Path | None = None) -> MonthVocabulary:
    """Month spellings the shipped default plus this database's pack accept."""
    pack = active_pack(conn, root=root)
    if pack is None:
        return DEFAULT_MONTH_VOCABULARY
    return pack.month_vocabulary(DEFAULT_MONTH_VOCABULARY)


__all__ = [
    "ACTIVE_PACK_KEY",
    "active_pack",
    "clear_active_pack",
    "month_vocabulary",
    "set_active_pack",
]

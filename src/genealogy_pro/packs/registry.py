"""Finding and loading a pack by id (SPEC §7, Task 1.8).

This module answers "which packs exist, and what does this id name". It deliberately touches no
database: the packs layer is a leaf that feeds on domain and normalization only, and the boundary
test in `tests/unit/packs/test_pack_loader.py` enforces that. Deciding *which pack a given database
is working under* is a storage question -- see :mod:`genealogy_pro.storage.pack_binding`.

Packs are read from ``packs/`` beside the repository, or from ``GPRO_PACKS_DIR`` when a deployment
keeps them elsewhere.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Final

from genealogy_pro.packs.loader import Pack, PackValidationError, load_pack

#: `packs/` beside the repository; `GPRO_PACKS_DIR` overrides it for a packaged install.
DEFAULT_PACKS_DIR: Final = Path(__file__).resolve().parents[3] / "packs"

#: A pack id is what the pack itself declares — "es-ES.galicia", "ar" — and the packs directory
#: spells the same thing with path separators: packs/es-ES/galicia/pack.yaml.
_ID_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


class PackNotFoundError(FileNotFoundError):
    """A pack id that no pack on disk answers, listing the ids that do."""


def packs_dir(root: Path | None = None) -> Path:
    """The directory packs are read from, resolved once per call and never mutated."""
    if root is not None:
        return Path(root)
    override = os.environ.get("GPRO_PACKS_DIR")
    return Path(override) if override else DEFAULT_PACKS_DIR


def pack_ids(root: Path | None = None) -> tuple[str, ...]:
    """Every pack id on disk, sorted.

    An id is what the pack declares (`id:` in pack.yaml); a pack that fails validation still
    appears, under the id its directory spells, so `pack list` can report it as broken rather than
    pretend it is not there.
    """
    base = packs_dir(root)
    if not base.is_dir():
        return ()
    found: list[str] = []
    for path in base.rglob("pack.yaml"):
        try:
            found.append(load_pack(path).id)
        except PackValidationError:
            found.append(".".join(path.parent.relative_to(base).parts))
    return tuple(sorted(found))


def pack_path(pack_id: str, root: Path | None = None) -> Path:
    """The ``pack.yaml`` a pack id names, wherever the id's separators are dots or slashes."""
    segments = re.split(r"[./]", pack_id)
    if not pack_id or any(not _ID_SEGMENT.match(segment) for segment in segments):
        available = ", ".join(pack_ids(root)) or "none"
        raise PackNotFoundError(
            f"{pack_id!r} is not a pack id (ids look like 'es-ES.galicia'); available: {available}"
        )
    return packs_dir(root) / Path(*segments) / "pack.yaml"


def load_pack_by_id(pack_id: str, root: Path | None = None) -> Pack:
    """Load one pack by id, reading the file at most once per (id, directory) per process.

    Scoring reads a pack's month vocabulary for every claim it touches; re-opening the same YAML
    100,000 times would turn a fast import into a disk-bound one. A pack edited on disk is picked
    up by the next run.

    Raises:
        PackNotFoundError: the id is malformed or no such pack exists.
        PackValidationError: the pack exists but fails validation -- a broken pack is refused whole,
            never partially applied (SPEC §7).
    """
    path = pack_path(pack_id, root)
    if not path.is_file():
        available = ", ".join(pack_ids(root)) or "none"
        raise PackNotFoundError(
            f"no pack {pack_id!r} under {packs_dir(root)}; available: {available}"
        )
    return _cached_pack(pack_id, str(packs_dir(root)))


@lru_cache(maxsize=8)
def _cached_pack(pack_id: str, root: str) -> Pack:
    return load_pack(pack_path(pack_id, Path(root)))


__all__ = [
    "DEFAULT_PACKS_DIR",
    "PackNotFoundError",
    "load_pack_by_id",
    "pack_ids",
    "packs_dir",
]

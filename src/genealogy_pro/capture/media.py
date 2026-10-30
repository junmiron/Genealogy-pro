"""The media library under ``data/media/`` (Task 1.7; ADR-014, ADR-015).

A file is stored by content address, so the same scan added twice is one object no matter
what each copy is named. Capture never fetches anything: a URL is provenance the researcher
supplies about bytes they already saved, because silently downloading during a data-entry
command would make the library depend on a network the specification puts outside it.
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

from genealogy_pro.domain.entities import MediaObject
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.repositories import MediaLinkRepository, MediaRepository, RepositoryError

DEFAULT_LIBRARY: Final[str] = "data/media"

#: The vocabulary the GEDCOM mapping already used; anything else says so honestly rather
#: than guessing a type a viewer would trust.
MIME_BY_SUFFIX: Final[dict[str, str]] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".pdf": "application/pdf",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}

FALLBACK_MIME: Final[str] = "application/octet-stream"

_EMPTY_SHA256: Final[str] = hashlib.sha256(b"").hexdigest()
_CHUNK: Final[int] = 1 << 20


class CaptureError(RuntimeError):
    """The researcher asked for something capture cannot honestly do."""


@dataclass(frozen=True, slots=True)
class AddedMedia:
    """What one capture call did: which object the bytes belong to, and whether anything is new."""

    media_id: str
    path: Path
    sha256: str
    mime_type: str
    created: bool
    """True when this capture introduced the media object; False when the library already had it."""

    link_id: str | None
    """The link created by this call, or None when nothing was linked (or it already existed)."""


@dataclass(frozen=True, slots=True)
class CaptureOptions:
    """What the researcher says about the file while adding it — where it came from, whose it is.

    One object because these statements travel together: "saved from this URL, this person's
    photograph, in this role". Split across five keyword arguments, a future option would push
    the call past the argument discipline the rest of the codebase keeps.
    """

    url: str | None = None
    mime: str | None = None
    person_id: str | None = None
    claim_id: str | None = None
    role: str = "depicts"


def guess_mime(name: str) -> str:
    suffix = Path(name).suffix.lower()
    return MIME_BY_SUFFIX.get(suffix, FALLBACK_MIME)


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_suffix(name: str) -> str:
    """Keep a short alphabetic extension so the stored name stays a readable hint, not a path."""
    suffix = Path(name).suffix.lower()
    return suffix if 1 < len(suffix) <= 6 and suffix[1:].isascii() and suffix[1:].isalnum() else ""


def add_file(
    conn: sqlite3.Connection,
    source: str | Path,
    library: str | Path,
    options: CaptureOptions | None = None,
    *,
    at: datetime | None = None,
) -> AddedMedia:
    """Store ``source`` in ``library`` by content address and record it, linking on the way in.

    Re-adding the same bytes never invents a second object: the hash decides identity, and a
    URL row from an earlier import receives its bytes in place (ADR-014) instead of being
    duplicated next to a copy nobody asked for.
    """
    src = Path(source)
    if not src.is_file():
        raise CaptureError(
            f"no file at {src} — capture stores bytes you already have; "
            "fetching a URL is a separate, deliberate act"
        )
    sha256 = _sha256_of(src)
    if sha256 == _EMPTY_SHA256:
        raise CaptureError(
            f"{src.name} holds no bytes; a document that says nothing proves nothing"
        )

    target = Path(library) / sha256[:2] / f"{sha256}{_safe_suffix(src.name)}"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.with_name(target.name + ".part")
        shutil.copyfile(src, staging)
        staging.replace(target)  # a half-written file never appears under the real name

    opts = options or CaptureOptions()
    media_repo = MediaRepository(conn)
    link_repo = MediaLinkRepository(conn)
    link = opts.person_id is not None or opts.claim_id is not None
    mime_type = opts.mime if opts.mime is not None else guess_mime(src.name)

    # Rows land together or not at all: a refused link leaves no orphan media object behind,
    # even though the bytes themselves are already safe in the library (files are not
    # transactional; research rows are).
    # The person who saved this file from a record page already knows it is the photograph the
    # record shows: the link is written without a confirmation prompt.
    if conn.in_transaction:
        raise RepositoryError(
            "capture needs its own transaction: finish or roll back the open one first"
        )
    conn.execute("BEGIN IMMEDIATE")
    try:
        existing = media_repo.find_by_sha256(sha256)
        media_id = existing
        created = False

        if existing is None and opts.url is not None:
            media_id = media_repo.find_by_url(opts.url)
            if media_id is not None:
                media_repo.attach_local(media_id, path=str(target), sha256=sha256, at=at)

        if media_id is None:
            media_id = new_id(IdPrefix.MEDIA)
            media_repo.create(
                MediaObject(
                    id=media_id,
                    mime_type=mime_type,
                    path=str(target),
                    url=opts.url,
                    sha256=sha256,
                ),
                reason="captured into the media library",
                at=at,
            )
            created = True

        link_id: str | None = None
        if link:
            link_id = link_repo.ensure(
                media_id, person_id=opts.person_id, claim_id=opts.claim_id, role=opts.role, at=at
            )
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")

    return AddedMedia(
        media_id=media_id,
        path=target,
        sha256=sha256,
        mime_type=mime_type,
        created=created,
        link_id=link_id,
    )

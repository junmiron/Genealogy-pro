"""Immutable identifiers: UUIDv7 with a three-letter entity prefix (SPEC §4).

"Never use names as identifiers" is inherited from the v3 design and kept on purpose. Two things
matter to a researcher years from now: ids sort by creation time, and an id copied out of a log line
already says what kind of thing it points at (``PER-``, ``SRC-``, ``CLM-``...).

Python 3.12 has no :func:`uuid.uuid7` (that arrives in 3.14), so RFC 9562 v7 is built here: a 48-bit
millisecond timestamp, a 12-bit sub-second counter for strict monotonicity, then random bits.
"""

from __future__ import annotations

import os
import re
import threading
import time
import uuid
from enum import StrEnum
from typing import Final

_CANONICAL: Final[re.Pattern[str]] = re.compile(
    r"^(?P<prefix>[A-Z]{3})-(?P<hex>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)

_TIMESTAMP_BITS: Final[int] = 48
_SEQ_BITS: Final[int] = 12


class IdPrefix(StrEnum):
    """One three-letter prefix per entity kind. Never reused, never renamed once written to disk."""

    PERSON = "PER"
    SOURCE = "SRC"
    EVIDENCE = "EVI"
    CLAIM = "CLM"
    EVENT = "EVT"
    PLACE = "PLC"
    PLACE_CANDIDATE = "PCD"
    MIGRATION = "MIG"
    NAME_VARIANT = "NAM"
    ASSOCIATE = "ASC"
    HYPOTHESIS = "HYP"
    CONTRADICTION = "CON"
    PROPOSAL = "PRS"
    PROVIDER = "PRD"
    MEDIA = "MED"
    MEDIA_LINK = "MLK"
    TRANSCRIPT = "TRS"
    CANDIDATE = "CND"
    PROVENANCE_EVENT = "PVE"
    RESEARCH_QUESTION = "RQS"
    RESEARCH_TASK = "RTK"
    RESEARCH_RUN = "RUN"
    RESEARCH_ITEM = "RIT"
    RESEARCH_LOG = "RLG"
    REPORT = "REP"


class InvalidIdError(ValueError):
    """Raised when a string is not a well-formed ``XXX-<uuid>`` identifier."""


_lock = threading.Lock()
_last_ms: int = -1
_seq: int = 0


def _next_timestamp_and_seq(timestamp_ms: int | None) -> tuple[int, int]:
    """Return a strictly increasing ``(timestamp_ms, seq)`` pair.

    The counter keeps ids minted inside one millisecond in mint order, which is what makes
    "sorted(ids) == insertion order" hold across a batch of thousands. A clock that repeats
    or steps backwards is clamped forward rather than producing an out-of-order id.
    """
    global _last_ms, _seq  # noqa: PLW0603 - module-level monotonic state by design

    with _lock:
        now_ms = int(time.time() * 1000) if timestamp_ms is None else timestamp_ms

        if now_ms <= _last_ms:
            now_ms = _last_ms
            _seq += 1
            if _seq >= 1 << _SEQ_BITS:
                # Counter exhausted inside one millisecond: advance the clock by a millisecond.
                now_ms += 1
                _last_ms = now_ms
                _seq = 0
        else:
            _last_ms = now_ms
            _seq = int.from_bytes(os.urandom(2), "big") & ((1 << _SEQ_BITS) - 1)

        return now_ms, _seq


def uuid7(timestamp_ms: int | None = None) -> uuid.UUID:
    """Generate an RFC 9562 version 7 UUID, ordered by ``timestamp_ms`` then by generation order."""
    now_ms, seq = _next_timestamp_and_seq(timestamp_ms)

    random_tail = int.from_bytes(os.urandom(8), "big") & ((1 << 62) - 1)
    value = (now_ms & ((1 << _TIMESTAMP_BITS) - 1)) << 80
    value |= 7 << 76  # version 7
    value |= (seq & ((1 << _SEQ_BITS) - 1)) << 64  # rand_a field carries the counter
    value |= random_tail
    value = (value & ~(0b11 << 62)) | (0b10 << 62)  # RFC 4122 variant

    return uuid.UUID(int=value)


def new_id(prefix: IdPrefix) -> str:
    """Mint a prefixed identifier such as ``PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7``."""
    return f"{prefix.value}-{uuid7()}"


def parse_id(value: str) -> tuple[IdPrefix, uuid.UUID]:
    """Split ``value`` into its prefix and UUID.

    Raises:
        InvalidIdError: wrong shape, lowercase or unknown prefix, non-canonical hex, bad UUID bits.
    """
    match = _CANONICAL.match(value)
    if match is None:
        raise InvalidIdError(f"not a valid identifier: {value!r}")

    try:
        prefix = IdPrefix(match.group("prefix"))
    except ValueError as exc:  # three uppercase letters that are not a known entity kind
        raise InvalidIdError(f"unknown id prefix {match.group('prefix')!r} in {value!r}") from exc

    #: The regex above fixes the shape of the hex, so this cannot fail; the guard is kept for
    #: the caller's sake rather than for a case that exists.
    return prefix, uuid.UUID(hex=match.group("hex"))


def is_valid_id(value: str) -> bool:
    """Cheap guard for user-entered or imported identifiers."""
    try:
        parse_id(value)
    except InvalidIdError:
        return False
    return True


def prefix_of(value: str) -> IdPrefix:
    """The entity kind an identifier points at, without caring about the UUID itself."""
    return parse_id(value)[0]

"""Canonical encodings shared by storage modules (Task 0.7).

Why these three things get their own module instead of being inlined where each is first needed:
the provenance log hashes payloads, repositories write the same values into columns, and Task 0.9's
backup checksums compare them again. If any of the three formatted a timestamp or ordered JSON keys
differently, a restore would look like it had changed data — so there is exactly one implementation.

**Timestamps are aware UTC or nothing.** A naive datetime is refused rather than assumed local: an
assumed offset silently moves "when was this record retrieved?" by hours.

**JSON is key-sorted and compact.** Python preserves insertion order, so hashing the default
`json.dumps` output would give one entity two different hashes depending on how its fields were
assembled — which would make every hash-chain verification meaningless.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Sequence
from datetime import UTC, datetime


def to_db_datetime(value: datetime) -> str:
    """Render an aware datetime as UTC ISO-8601 text for a TEXT column.

    Raises:
        ValueError: naive input. Assuming a local zone would date a record at the wrong moment, and
            retrieval timestamps are provenance rather than presentation.
    """
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"timestamps must be timezone-aware; got naive {value!r}")
    return value.astimezone(UTC).isoformat()


def from_db_datetime(text: str) -> datetime:
    """Read back what :func:`to_db_datetime` wrote.

    Raises:
        ValueError: the stored text carries no UTC offset, so its moment is unknown.
    """
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"stored timestamp {text!r} is not ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"stored timestamp {text!r} has no offset; refusing to assume one")
    return parsed.astimezone(UTC)


#: What `json.dumps` may emit, declared so the encoder below is not typed as returning anything.
type JsonValue = bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"] | None


def _json_default(value: object) -> JsonValue:
    """Encode the two things JSON does not know: datetimes and domain value objects.

    Dataclasses are expanded field by field, which is what lets a `Place` carrying its jurisdiction
    chain round-trip through a provenance payload without a bespoke encoder per entity type.
    """
    if isinstance(value, datetime):
        return to_db_datetime(value)
    if dataclasses.is_dataclass(value):
        instance = value  # narrowed by is_dataclass above
        fields = {f.name: getattr(instance, f.name) for f in dataclasses.fields(instance)}
        return {"__type__": type(instance).__name__, **fields}
    raise TypeError(f"not storable in a canonical payload: {type(value).__name__}")


def canonical_json(value: object) -> str:
    """Deterministic JSON: sorted keys, no spaces, accents preserved as written."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_json_default,
    )


def to_json_tuple(values: Sequence[str]) -> str:
    """Store a tuple in a `*_json` column. Empty is `[]`, never NULL."""
    return canonical_json(list(values))


def json_tuple(text: str) -> tuple[str, ...]:
    """Read a `*_json` column back as a tuple of strings.

    Raises:
        ValueError: unreadable or non-list text. Returning an empty tuple instead would drop the
            transcript segments or chain components that were supposed to be there.
    """
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _not_a_list(text) from exc
    if not isinstance(parsed, list):
        raise _not_a_list(text)
    return tuple(str(item) for item in parsed)


def _not_a_list(text: str) -> ValueError:
    """One message for both ways the column can be wrong.

    `ValueError` rather than `TypeError`: the text is a string of the right Python type holding the
    wrong shape, and callers catching malformed JSON already catch `ValueError` (`JSONDecodeError`
    subclasses it), so one exception family stays true for this column.
    """
    return ValueError(f"expected a JSON list, got {text[:40]!r}")

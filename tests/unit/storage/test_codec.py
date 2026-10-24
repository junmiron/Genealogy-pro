"""Canonical encodings shared by the provenance log and the repositories (Task 0.7).

Two properties matter more than convenience here:

**A stored timestamp is exactly what was written.** Every value is aware UTC, ISO-8601, and a naive
datetime is refused rather than assumed to be local — an assumed offset would silently shift a
retrieval date by hours, and "when did we copy this record?" is provenance.

**A payload hash has to be reproducible.** Python dicts preserve insertion order, so hashing the
default `json.dumps` output would give two different hashes for one entity depending on how its
fields were assembled. Keys are sorted and separators fixed, which is also what makes a backup's
checksum meaningful in Task 0.9.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone

import pytest

from genealogy_pro.domain.entities import Person, utcnow
from genealogy_pro.domain.enums import ClaimStatus, SourceTier
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.codec import (
    canonical_json,
    from_db_datetime,
    json_tuple,
    to_db_datetime,
    to_json_tuple,
)

# ------------------------------------------------------------------ timestamps


def test_aware_utc_round_trips_exactly() -> None:
    now = utcnow()
    assert from_db_datetime(to_db_datetime(now)) == now


def test_naive_datetimes_are_refused_not_assumed_local() -> None:
    """An assumed offset would move a retrieval date by hours, and that is provenance."""
    with pytest.raises(ValueError, match="aware"):
        to_db_datetime(utcnow().replace(tzinfo=None))


def test_values_from_other_offsets_are_stored_as_utc() -> None:
    east = timezone(timedelta(hours=2))
    moment = datetime(2026, 10, 24, 12, 0, tzinfo=east)

    stored = to_db_datetime(moment)

    assert stored.endswith("+00:00")
    assert from_db_datetime(stored) == moment  # same instant, different reckoning
    assert datetime(2026, 10, 24, 10, 0, tzinfo=UTC) == from_db_datetime(stored)


def test_text_that_is_not_a_timestamp_raises_naming_the_value() -> None:
    """A hand-edited column must fail loudly; guessing a date is how false ancestry gets written."""
    with pytest.raises(ValueError, match="not ISO-8601"):
        from_db_datetime("ayer por la tarde")


def test_stored_text_without_an_offset_is_refused() -> None:
    """Old rows could predate the aware-UTC rule; assuming a zone would move them silently."""
    with pytest.raises(ValueError, match="no offset"):
        from_db_datetime("2026-10-24T12:00:00")


# ------------------------------------------------------------------ canonical JSON


def test_key_order_does_not_change_the_canonical_form() -> None:
    assert canonical_json({"b": 1, "a": 2}) == canonical_json({"a": 2, "b": 1})


def test_canonical_json_is_compact_and_stable() -> None:
    assert canonical_json({"z": [1, 2], "a": None}) == '{"a":null,"z":[1,2]}'


def test_enums_serialise_as_their_values_not_their_names() -> None:
    """Stored text must match what the domain vocabulary says, not Python's repr."""
    assert canonical_json({"tier": SourceTier.PRIMARY}) == '{"tier":1}'
    assert canonical_json({"status": ClaimStatus.PROVEN}) == '{"status":"PROVEN"}'


def test_datetimes_inside_payloads_use_the_same_format_as_columns() -> None:
    moment = utcnow()
    assert to_db_datetime(moment) in canonical_json({"at": moment})


def test_value_objects_are_expanded_with_a_type_marker() -> None:
    """Provenance payloads hold entities; the marker says what type it was, no bespoke encoder."""
    subject = Person(id=new_id(IdPrefix.PERSON), normalized_name="Xoan Muñoz")

    payload = canonical_json(subject)

    assert '"__type__":"Person"' in payload
    assert "Muñoz" in payload
    assert "\\u" not in payload  # accents stored as written, never escaped
    assert json.loads(payload)["id"] == subject.id


def test_a_set_is_refused_rather_than_serialised_arbitrarily() -> None:
    """Set iteration order is not stable across runs, so it would break reproducibility."""
    with pytest.raises(TypeError, match="not storable"):
        canonical_json({"tags": {"b", "a"}})


# ------------------------------------------------------------------ tuple columns


def test_tuple_columns_round_trip() -> None:
    segments = ("TRS-018fa", "TRS-018fb")
    assert json_tuple(to_json_tuple(segments)) == segments


def test_empty_tuple_is_an_empty_list_not_null() -> None:
    """`[]` means "no segments"; NULL would mean the column was never written."""
    assert to_json_tuple(()) == "[]"
    assert json_tuple("[]") == ()


def test_malformed_tuple_text_raises_rather_than_returning_nothing() -> None:
    """Silently reading garbage as an empty tuple would lose transcript links."""
    with pytest.raises(ValueError, match="expected a JSON list"):
        json_tuple('{"not": "a list"}')


def test_truncated_json_in_a_tuple_column_raises() -> None:
    """A write cut short leaves half a document; both shapes report the same way."""
    with pytest.raises(ValueError, match="expected a JSON list"):
        json_tuple('["trs-001", "trs-00')


def test_a_scalar_in_a_tuple_column_raises() -> None:
    for text in ("null", "42", '"trs-001"'):
        with pytest.raises(ValueError, match="expected a JSON list"):
            json_tuple(text)

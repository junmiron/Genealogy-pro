"""Task 0.2 — identifiers are immutable, time-sortable and self-describing (SPEC.md §4).

"Never use names as identifiers" is inherited from the v3 design and kept verbatim in intent: every
entity carries a prefixed UUIDv7, so ids sort by creation time and an id copied out of a log
line already says what kind of thing it points at.
"""

import re
import uuid

import pytest

from genealogy_pro.domain.ids import (
    IdPrefix,
    InvalidIdError,
    is_valid_id,
    new_id,
    parse_id,
    prefix_of,
    uuid7,
)

CANONICAL = re.compile(r"^[A-Z]{3}-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def test_new_id_is_prefixed_and_canonical() -> None:
    value = new_id(IdPrefix.PERSON)

    assert CANONICAL.match(value), value
    assert value.startswith("PER-")


def test_prefix_round_trips_through_parse() -> None:
    for prefix in IdPrefix:
        parsed_prefix, parsed_uuid = parse_id(new_id(prefix))

        assert parsed_prefix is prefix
        assert isinstance(parsed_uuid, uuid.UUID)


def test_ids_generated_now_are_time_sortable() -> None:
    generated = [new_id(IdPrefix.PERSON) for _ in range(500)]

    assert sorted(generated) == generated, "ids must sort by creation time"


def test_an_explicit_timestamp_controls_ordering() -> None:
    older = uuid7(timestamp_ms=1_600_000_000_000)
    newer = uuid7(timestamp_ms=1_700_000_000_000)

    assert str(older) < str(newer)


def test_version_and_variant_bits_are_rfc_9562_compliant() -> None:
    value = uuid7()

    assert value.version == 7
    assert value.variant == uuid.RFC_4122


def test_ids_are_unique_across_a_large_batch() -> None:
    generated = {new_id(IdPrefix.EVIDENCE) for _ in range(20_000)}

    assert len(generated) == 20_000


@pytest.mark.parametrize(
    "garbage",
    [
        "",
        "PER-018f",
        "per-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",  # lowercase prefix
        "XXX-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",  # unknown prefix
        "018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7",  # no prefix
        "PER_018f3e2a7c4d7e9fa0b1c2d3e4f5a6b7",  # wrong separator style
    ],
)
def test_malformed_ids_are_rejected(garbage: str) -> None:
    assert is_valid_id(garbage) is False
    with pytest.raises(InvalidIdError):
        parse_id(garbage)


def test_every_prefix_is_three_uppercase_letters_and_unique() -> None:
    values = [prefix.value for prefix in IdPrefix]

    assert len(values) == len(set(values)), "two entity kinds share a prefix"
    assert all(re.fullmatch(r"[A-Z]{3}", value) for value in values)


def test_a_well_formed_id_is_valid_and_names_its_entity_kind() -> None:
    """The positive half of the guard: `is_valid_id` must not be only a rejection test.

    Scoring and the review queue ask "what kind of thing is this identifier" far more often than
    they ask whether it is malformed; a `prefix_of` that raised on real ids would break both.
    """
    evidence = new_id(IdPrefix.EVIDENCE)
    claim = new_id(IdPrefix.CLAIM)

    assert is_valid_id(evidence)
    assert prefix_of(claim) is IdPrefix.CLAIM
    assert prefix_of(evidence) is IdPrefix.EVIDENCE

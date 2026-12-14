"""Arrival extraction: a value is only kept when its own row says it (SPEC §6 rule 2).

The arrival-specific failure this file pins is the borrowed value: a model that pairs one
passenger's origin with another passenger's name. Checking against the whole transcript would
accept that, because both strings are in it -- so the row quote is the unit, and only the fields a
heading states once may come from the heading.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from genealogy_pro.ai.arrivals import (
    _PROMPT,
    ARRIVAL_PROMPT_HASH,
    HEADING_FIELDS,
    ModelArrivalRow,
    extract_arrivals,
)
from genealogy_pro.ai.extraction import (
    EXTRACTION_PROMPT_HASH,
    CitationPackage,
    FabricatedCitationError,
)
from genealogy_pro.ai.lmstudio import AiProtocolError, ChatClient, budget_from_context

TRANSCRIPT = (
    "Arribo de Inmigrantes\n"
    "arribos de inmigrantes a la Argentina\n"
    "Apellido\tNombre\tEdad\tLugar de Nacimiento\tFecha de Arribo\tBarco\tPuerto\n"
    "FERREIRO\tMANUEL\t19\tPONTEVEDRA\t1950/05/28\tCONTE GRANDE\tGENOVA\n"
    "SEOANE\tRAMON\t42\tOURENSE\t1950/06/01\tCONTE GRANDE\tGENOVA\n"
)


class FakeTransport:
    def __init__(self, content: Any, finish_reason: str = "stop") -> None:
        self.content = content
        self.finish_reason = finish_reason
        self.payloads: list[dict[str, Any]] = []

    def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
        self.payloads.append(payload)
        return {
            "id": "e1",
            "model": "m",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": self.content},
                    "finish_reason": self.finish_reason,
                }
            ],
        }


def rows_of(payload: dict[str, Any]) -> str:
    return json.dumps({"rows": [payload]})


def extract(
    payload: dict[str, Any] | str, finish_reason: str = "stop"
) -> tuple[ModelArrivalRow, ...]:
    transport = FakeTransport(
        payload if isinstance(payload, str) else rows_of(payload), finish_reason
    )
    return extract_arrivals(
        ChatClient(transport, "http://stub"),  # type: ignore[arg-type]
        model="m",
        transcript=TRANSCRIPT,
        package=CitationPackage.from_text(TRANSCRIPT),
        budget=budget_from_context(8192),
    )


ROW = {
    "name": "MANUEL FERREIRO",
    "age": "19",
    "birth_place": "PONTEVEDRA",
    "ship": "CONTE GRANDE",
    "arrival_date": "1950/05/28",
    "departure_port": "GENOVA",
    "quote": "FERREIRO\tMANUEL\t19\tPONTEVEDRA\t1950/05/28\tCONTE GRANDE\tGENOVA",
}


def test_a_faithful_row_survives_validation() -> None:
    rows = extract(ROW)
    assert len(rows) == 1
    assert rows[0].name == "MANUEL FERREIRO"
    assert rows[0].ship == "CONTE GRANDE"


def test_a_two_digit_age_is_kept() -> None:
    rows = extract(ROW)
    assert rows[0].age == "19"


def test_a_value_borrowed_from_another_passenger_is_refused() -> None:
    borrowed = dict(ROW, origin="OURENSE")  # Ourense is in the next row, not this one
    with pytest.raises(FabricatedCitationError, match="origin"):
        extract(borrowed)


def test_a_heading_value_is_allowed_for_a_heading_field() -> None:
    row = dict(ROW, destination="Argentina", heading_quote="arribos de inmigrantes a la Argentina")
    rows = extract(row)
    assert rows[0].destination == "Argentina"
    assert HEADING_FIELDS.issuperset({"destination"})


def test_a_heading_field_value_is_still_refused_when_no_heading_carries_it() -> None:
    with pytest.raises(FabricatedCitationError, match="destination"):
        extract(dict(ROW, destination="Argentina"))


def test_an_empty_destination_is_a_valid_answer() -> None:
    row = {k: v for k, v in ROW.items() if k != "destination"}
    rows = extract(row)
    assert rows[0].destination is None


def test_a_truncated_answer_queues_nothing() -> None:
    with pytest.raises(AiProtocolError, match="ran out of room"):
        extract(ROW, finish_reason="length")


def test_the_arrival_prompt_is_its_own_and_the_generic_hash_is_untouched() -> None:
    assert hashlib.sha256(_PROMPT.encode("utf-8")).hexdigest() == ARRIVAL_PROMPT_HASH
    assert ARRIVAL_PROMPT_HASH != EXTRACTION_PROMPT_HASH


def test_extraction_runs_at_temperature_zero() -> None:
    transport = FakeTransport(rows_of(ROW))
    extract_arrivals(
        ChatClient(transport, "http://stub"),  # type: ignore[arg-type]
        model="m",
        transcript=TRANSCRIPT,
        package=CitationPackage.from_text(TRANSCRIPT),
        budget=budget_from_context(8192),
    )
    assert transport.payloads[0]["temperature"] == 0

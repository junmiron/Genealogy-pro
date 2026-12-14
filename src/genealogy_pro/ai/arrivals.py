"""Reading an arrival page with a model -- one passenger row at a time, every value checked.

SPEC §6 rule 2 is the same promise here as in ``extraction.py``, with one arrival-specific twist:
the row is the unit of grounding. A model that writes one passenger's origin beside another
passenger's name would pass a check against the whole transcript, because both strings are in it.
So a value has to appear in its own row's quote -- except the fields a page heading states once
(departure port, ship, arrival date, destination), which may come from a heading quoted from the
same transcript.

The prompt is this module's own, hashed as its own provenance trail. Adding a field group to the
generic extraction prompt would have changed the request bytes of every recorded exchange CI
replays, and tied manifest rows to a flat per-page structure.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Final

from .extraction import CitationPackage, FabricatedCitationError
from .lmstudio import AiProtocolError, ChatClient, TokenBudget

_PROMPT: Final[str] = (
    "You extract passenger rows from an arrival record transcript for a citation-checked "
    "genealogy pipeline.\n"
    "Read the page row by row: every row is one passenger, and a value belongs to the row it "
    "sits in. Never move a name, age, origin or ship from one row to another.\n"
    "Each row carries a 'quote': the exact line of the transcript it was read from. A "
    "'heading_quote' is the page sentence that states where the ship arrived, if the page has "
    "one.\n"
    "Fields: name (required), age, origin, birth_place, departure_port, ship, arrival_date, "
    "destination. Leave a field empty when the page does not state it -- never infer it from the "
    "archive or the region pack.\n"
    'Answer with JSON only: {"rows": [{"name": ..., "age": ..., "origin": ..., "birth_place": '
    '..., "departure_port": ..., "ship": ..., "arrival_date": ..., "destination": ..., '
    '"quote": ..., "heading_quote": ...}]}. '
    'An empty answer is a valid answer: {"rows": []}.\n'
)

#: Which prompt produced a suggestion, hashed so a proposal can be traced back to it (SPEC §12's
#: reproducibility trail). Derived from the prompt itself, like the generic extraction hash.
ARRIVAL_PROMPT_HASH: Final[str] = hashlib.sha256(_PROMPT.encode("utf-8")).hexdigest()

#: The fields one row may carry, in the order a reader expects them.
ROW_FIELDS: Final[tuple[str, ...]] = (
    "name",
    "age",
    "origin",
    "birth_place",
    "departure_port",
    "ship",
    "arrival_date",
    "destination",
)

#: Fields a heading may state once for every row below it. Everything else must be in the row.
HEADING_FIELDS: Final[frozenset[str]] = frozenset(
    {"departure_port", "ship", "arrival_date", "destination"}
)

_A_WHOLE_AGE: Final[re.Pattern[str]] = re.compile(r"\d{1,3}")


def _normalise(text: str) -> str:
    """Casefold, strip combining marks, collapse whitespace -- absence still fails."""
    spaced = " ".join(text.split()).casefold()
    decomposed = unicodedata.normalize("NFD", spaced)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


@dataclass(frozen=True, slots=True)
class ModelArrivalRow:
    """One passenger row a model read, with the text each value was checked against."""

    name: str
    quote: str
    age: str | None = None
    origin: str | None = None
    birth_place: str | None = None
    departure_port: str | None = None
    ship: str | None = None
    arrival_date: str | None = None
    destination: str | None = None
    heading_quote: str | None = None


def _optional(raw: dict[str, Any], key: str, index: int) -> str | None:
    value = raw.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise AiProtocolError(f"rows[{index}].{key}: must be a string, got {type(value).__name__}")
    return value.strip() or None


def _require_in(value: str, corpus: str, *, field_name: str, index: int) -> None:
    if _normalise(value) not in _normalise(corpus):
        raise FabricatedCitationError(
            f"rows[{index}].{field_name}: {value!r} is absent from the text that row rests on -- "
            "a value borrowed from another passenger is still invented (SPEC 6 rule 2)"
        )


def _require_name(name: str, quote: str, *, index: int) -> None:
    """Every part of the name must sit in the row -- a table may order surname first.

    The name as one string would fail a table that writes ``FERREIRO  MANUEL`` while the
    proposal reads ``MANUEL FERREIRO``; checking part by part still refuses a surname taken from
    a different passenger, because that part is in another row.
    """
    corpus = _normalise(quote)
    parts = _normalise(name).split()
    missing = [part for part in parts if part not in corpus]
    if missing:
        raise FabricatedCitationError(
            f"rows[{index}].name: {missing[0]!r} from {name!r} is absent from the row -- a name "
            "assembled from another passenger is still invented (SPEC 6 rule 2)"
        )


def extract_arrivals(
    client: ChatClient,
    *,
    model: str,
    transcript: str,
    package: CitationPackage,
    budget: TokenBudget,
) -> tuple[ModelArrivalRow, ...]:
    """Temperature-0 arrival extraction, validated row by row, and only then returned."""
    messages = [
        {
            "role": "user",
            "content": f"{_PROMPT}\nTRANSCRIPT:\n{transcript}\nCITATION: {package.text}",
        }
    ]
    answer = client.chat(messages, model=model, budget=budget, temperature=0.0)
    if answer.finish_reason == "length":
        raise AiProtocolError(
            f"the model ran out of room at the {budget.response_reserve}-token ceiling while "
            "reading this arrival page; nothing was queued -- transcribe the page in smaller "
            "sections"
        )
    try:
        parsed = json.loads(
            answer.content.strip().removeprefix("```json").removesuffix("```").strip()
        )
    except ValueError as error:
        raise AiProtocolError(f"arrival answer was not JSON: {error}") from error
    if not isinstance(parsed, dict) or not isinstance(parsed.get("rows"), list):
        raise AiProtocolError("arrival JSON carried no 'rows' list")

    rows: list[ModelArrivalRow] = []
    for index, raw in enumerate(parsed["rows"]):
        if not isinstance(raw, dict):
            raise AiProtocolError(f"rows[{index}]: entries must be objects")
        rows.append(_row_from(raw, index=index, transcript=transcript))
    return tuple(rows)


def _row_from(raw: dict[str, Any], *, index: int, transcript: str) -> ModelArrivalRow:
    """One row, checked against the text it claims to rest on."""
    unknown = set(raw) - set(ROW_FIELDS) - {"quote", "heading_quote"}
    if unknown:
        raise AiProtocolError(f"rows[{index}] returned unknown field(s) {sorted(unknown)}")

    quote = raw.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        raise AiProtocolError(f"rows[{index}]: every row needs a non-empty 'quote'")
    if _normalise(quote) not in _normalise(transcript):
        raise FabricatedCitationError(
            f"rows[{index}].quote does not appear in the transcript -- a row resting on a "
            "forged quote is still a forgery"
        )

    heading = _optional(raw, "heading_quote", index)
    if heading is not None and _normalise(heading) not in _normalise(transcript):
        raise FabricatedCitationError(
            f"rows[{index}].heading_quote does not appear in the transcript"
        )

    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise AiProtocolError(f"rows[{index}].name: every passenger row needs a name")
    _require_name(name, quote, index=index)

    age = _optional(raw, "age", index)
    if age is not None:
        #: An age is one or two digits, so the generic three-character minimum would refuse
        #: every child; the check here is that it is a whole number inside the row.
        if _A_WHOLE_AGE.fullmatch(age) is None:
            raise AiProtocolError(f"rows[{index}].age: {age!r} is not a whole number of years")
        _require_in(age, quote, field_name="age", index=index)

    values: dict[str, str | None] = {}
    for key in ROW_FIELDS:
        if key in {"name", "age"}:
            continue
        value = _optional(raw, key, index)
        if value is not None:
            corpus = (
                f"{quote}\n{heading}" if key in HEADING_FIELDS and heading is not None else quote
            )
            _require_in(value, corpus, field_name=key, index=index)
        values[key] = value

    return ModelArrivalRow(name=name.strip(), quote=quote, age=age, heading_quote=heading, **values)

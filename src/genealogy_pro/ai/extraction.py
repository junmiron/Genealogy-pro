"""Turning a transcript into candidate facts — without letting the model add facts.

SPEC §6 rule 2, in one sentence: generated text may only reference identifiers the input
package supplied. The validator here is the product, not the prompt: the prompt *asks*
for faithfulness, the validator *enforces* it, and it rejects the whole extraction rather
than filtering invented fields — a silently-truncated hallucination would arrive at the
review queue wearing the costume of sound data.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from typing import Any, Final

from .lmstudio import AiError, AiProtocolError, ChatClient, TokenBudget

_MIN_SUBSTANTIVE_LENGTH: Final[int] = 3
"""One- and two-character values are never evidence: 'de' exists everywhere and cites nothing."""

_PROMPT: Final[str] = (
    "You extract genealogical entities from a transcript for a citation-checked pipeline.\n"
    "Rules: never invent names, places, dates or relationships — every value you output "
    "must appear verbatim (modulo case and accents) in the TRANSCRIPT; never complete a "
    "name from your own knowledge of the period. Each entity carries a 'quote': the exact "
    "stretch of the transcript it rests on. The CITATION line says where the document is "
    "kept; it is not what the document says, so a value that appears only there — an "
    "access date, an archive's name — is not evidence from this page and must not be "
    "proposed.\n"
    'Answer with JSON only: {"fields": {"persons": [{"name": ..., "quote": ...}], '
    '"places": [{"name": ..., "quote": ...}], "dates": [{"value": ..., "quote": ...}], '
    '"relationships": [{"type": "parent", "from": ..., "to": ..., "quote": ...}], '
    '"witnesses": [{"name": ..., "quote": ...}], "occupations": [{"name": ..., "quote": ...}]}}. '
    "An entity class you find nothing of gets an empty list; an empty answer is a valid answer.\n"
)

#: Which prompt produced a suggestion, hashed so a proposal can be traced back to it (SPEC §12's
#: reproducibility trail). Derived from the prompt string itself: hardcoding a literal here would
#: let the prompt change while old proposals still claimed the hash that produced them.
EXTRACTION_PROMPT_HASH: Final[str] = hashlib.sha256(_PROMPT.encode("utf-8")).hexdigest()


class FabricatedCitationError(AiError):
    """The extraction referenced something its package does not contain. SPEC §6 rule 2."""


def _normalise(text: str) -> str:
    """Casefold, strip combining marks, collapse runs of whitespace — absence still fails."""
    spaced = " ".join(text.split()).casefold()
    decomposed = unicodedata.normalize("NFD", spaced)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


@dataclass(frozen=True, slots=True)
class CitationPackage:
    """Everything the extraction is allowed to know about the source."""

    text: str
    identifiers: frozenset[str] = frozenset()

    @classmethod
    def from_text(cls, text: str, *, identifiers: tuple[str, ...] = ()) -> CitationPackage:
        return cls(text=text, identifiers=frozenset(identifiers))

    def contains(self, value: str) -> bool:
        wanted = _normalise(value)
        return wanted in _normalise(self.text) or wanted in {
            _normalise(i) for i in self.identifiers
        }


@dataclass(frozen=True, slots=True)
class ExtractionField:
    """One candidate value plus the quote it claims to rest on."""

    field: str
    value: str
    quote: str


@dataclass(frozen=True, slots=True)
class ExtractedPerson:
    name: str
    quote: str


@dataclass(frozen=True, slots=True)
class ExtractedPlace:
    name: str
    quote: str


@dataclass(frozen=True, slots=True)
class ExtractedDate:
    value: str
    quote: str


@dataclass(frozen=True, slots=True)
class ExtractedRelationship:
    kind: str
    parent: str
    child: str
    quote: str


@dataclass(frozen=True, slots=True)
class ExtractedRecord:
    persons: tuple[ExtractedPerson, ...]
    places: tuple[ExtractedPlace, ...]
    dates: tuple[ExtractedDate, ...]
    relationships: tuple[ExtractedRelationship, ...]
    witnesses: tuple[ExtractedPerson, ...]
    occupations: tuple[ExtractedPerson, ...]


def validate_field(
    entry: ExtractionField, *, package: CitationPackage, source_text: str
) -> ExtractionField:
    """Return the field if it is clean; raise naming the exact offending token.

    Three checks, in order of severity: shape (an empty value is not a near-miss), then
    the value against the package (a token the package never supplied is a fabricated
    citation), then the quote against the transcript (a real name wearing a forged
    sentence is still a forgery).
    """
    if not entry.value.strip():
        raise AiProtocolError(f"{entry.field}: a value of {entry.value!r} is not a value")
    if len(_normalise(entry.value)) < _MIN_SUBSTANTIVE_LENGTH:
        raise FabricatedCitationError(
            f"{entry.field}: {entry.value!r} is too short to cite anything — trivial tokens "
            "are refused even when they appear in the source"
        )
    if not package.contains(entry.value):
        raise FabricatedCitationError(
            f"{entry.field}: {entry.value!r} is absent from the citation package — "
            "the model invented it (SPEC 6 rule 2)"
        )
    if not entry.quote.strip() or _normalise(entry.quote) not in _normalise(source_text):
        raise FabricatedCitationError(
            f"{entry.field}: the quote for {entry.value!r} does not appear in the transcript — "
            "a real value resting on a forged quote is still a forgery"
        )
    return entry


def _entry_value(raw: dict[str, Any], key: str, field_name: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str):
        raise AiProtocolError(f"{field_name}: '{key}' must be a string, got {type(value).__name__}")
    return value


def _quote_of(raw: dict[str, Any], field_name: str) -> str:
    quote = raw.get("quote")
    if not isinstance(quote, str):
        raise AiProtocolError(f"{field_name}: every entry needs a string 'quote'")
    return quote


def _simple_list(
    fields: dict[str, Any],
    name: str,
    *,
    package: CitationPackage,
    source_text: str,
    kind: type,
) -> tuple[Any, ...]:
    raw_list = fields.get(name, [])
    if not isinstance(raw_list, list):
        raise AiProtocolError(f"{name}: expected a list, got {type(raw_list).__name__}")
    results: list[Any] = []
    for raw in raw_list:
        if not isinstance(raw, dict):
            raise AiProtocolError(f"{name}: entries must be objects")
        value = _entry_value(raw, "name", name)
        quote = _quote_of(raw, name)
        validate_field(
            ExtractionField(name, value, quote), package=package, source_text=source_text
        )
        results.append(kind(name=value, quote=quote))
    return tuple(results)


@dataclass(frozen=True, slots=True)
class _ExtractionRun:
    """What every attempt shares: the model, the page it read, and the budget."""

    model: str
    transcript: str
    package: CitationPackage
    budget: TokenBudget


#: Appended for one corrective retry after the citation guard refuses an answer. The guard is
#: unchanged: the retry only gives the model a chance to quote what the page actually states.
_RETRY_FEEDBACK: Final[str] = (
    "Your previous answer was refused: {reason}\n"
    "Correct it. Every value must be one contiguous span copied verbatim from the TRANSCRIPT, "
    "including its line breaks; never join words from different lines and never merge separate "
    "mentions. If a value cannot be quoted as one span, leave it out. Answer with the same JSON "
    "shape only.\n"
)


def _extract_once(
    client: ChatClient,
    messages: list[dict[str, str]],
    run: _ExtractionRun,
) -> ExtractedRecord:
    """One request, validated whole: a refused field refuses the answer."""
    answer = client.chat(messages, model=run.model, budget=run.budget, temperature=0.0)
    if answer.finish_reason == "length":
        # A cut-off extraction is not a partial record: half a JSON object is not a set of
        # fields, and the fields that happened to parse before the cut would look like the
        # whole page (SPEC 6 rule 2, SPEC 12: no silent degradation).
        raise AiProtocolError(
            f"the model ran out of room at the {run.budget.response_reserve}-token ceiling while "
            "extracting this page; nothing was queued — transcribe the page in smaller sections"
        )
    try:
        parsed = json.loads(
            answer.content.strip().removeprefix("```json").removesuffix("```").strip()
        )
    except ValueError as error:
        raise AiProtocolError(f"extraction answer was not JSON: {error}") from error
    if not isinstance(parsed, dict) or not isinstance(parsed.get("fields"), dict):
        raise AiProtocolError("extraction JSON carried no 'fields' object")
    fields: dict[str, Any] = parsed["fields"]
    for key in fields:
        if key not in {"persons", "places", "dates", "relationships", "witnesses", "occupations"}:
            raise AiProtocolError(f"extraction returned unknown field group {key!r}")

    persons = _simple_list(
        fields, "persons", package=run.package, source_text=run.transcript, kind=ExtractedPerson
    )
    places = _simple_list(
        fields, "places", package=run.package, source_text=run.transcript, kind=ExtractedPlace
    )
    witnesses = _simple_list(
        fields, "witnesses", package=run.package, source_text=run.transcript, kind=ExtractedPerson
    )
    occupations = _simple_list(
        fields, "occupations", package=run.package, source_text=run.transcript, kind=ExtractedPerson
    )

    raw_dates = fields.get("dates", [])
    if not isinstance(raw_dates, list):
        raise AiProtocolError("dates: expected a list")
    dates: list[ExtractedDate] = []
    for raw in raw_dates:
        if not isinstance(raw, dict):
            raise AiProtocolError("dates: entries must be objects")
        value = _entry_value(raw, "value", "dates")
        quote = _quote_of(raw, "dates")
        validate_field(
            ExtractionField("dates", value, quote), package=run.package, source_text=run.transcript
        )
        dates.append(ExtractedDate(value=value, quote=quote))

    raw_rels = fields.get("relationships", [])
    if not isinstance(raw_rels, list):
        raise AiProtocolError("relationships: expected a list")
    relationships: list[ExtractedRelationship] = []
    for raw in raw_rels:
        if not isinstance(raw, dict):
            raise AiProtocolError("relationships: entries must be objects")
        kind = _entry_value(raw, "type", "relationships")
        parent = _entry_value(raw, "from", "relationships")
        child = _entry_value(raw, "to", "relationships")
        quote = _quote_of(raw, "relationships")
        validate_field(
            ExtractionField("relationships", parent, quote),
            package=run.package,
            source_text=run.transcript,
        )
        validate_field(
            ExtractionField("relationships", child, quote),
            package=run.package,
            source_text=run.transcript,
        )
        relationships.append(
            ExtractedRelationship(kind=kind, parent=parent, child=child, quote=quote)
        )

    return ExtractedRecord(
        persons=persons,
        places=places,
        dates=tuple(dates),
        relationships=tuple(relationships),
        witnesses=witnesses,
        occupations=occupations,
    )


def extract_record(
    client: ChatClient,
    *,
    model: str,
    transcript: str,
    package: CitationPackage,
    budget: TokenBudget,
) -> ExtractedRecord:
    """Temperature-0 extraction (SPEC §6 rule 5), validator, one corrective retry, then a record.

    The citation is supplied so the model knows what it is looking at, and the package is
    checked for values, but a quote has to come from the transcript: a proposal is evidence
    about this page, and a sentence lifted from the archive's own description is not that.
    A fabricated citation is the one refusal the model can correct: the retry names the
    refused values, and the same guard judges the second answer.
    """
    messages = [
        {
            "role": "user",
            "content": f"{_PROMPT}\nTRANSCRIPT:\n{transcript}\nCITATION: {package.text}",
        }
    ]
    run = _ExtractionRun(model=model, transcript=transcript, package=package, budget=budget)
    try:
        return _extract_once(client, messages, run)
    except FabricatedCitationError as first:
        retry = [*messages, {"role": "user", "content": _RETRY_FEEDBACK.format(reason=first)}]
        try:
            return _extract_once(client, retry, run)
        except FabricatedCitationError as second:
            raise FabricatedCitationError(
                f"{second} (refused again after one retry; the first refusal was: {first})"
            ) from second

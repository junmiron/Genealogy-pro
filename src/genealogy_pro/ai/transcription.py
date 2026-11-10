"""Transcribing what a picture says — and only what it says.

Three promises, each enforced rather than advised: transcription requires a vision model
(a text model guessing at pixels would produce confident nonsense about an ancestor); the
wire timeout never crosses 300 seconds; a cancelled run throws its answer away. The output
is per-segment confidence in SPEC §5's bands, because a page half-legible is not "87%
transcribed" — the legible third and the smear are different facts.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import threading
from dataclasses import dataclass
from typing import Any, Final

from .lmstudio import (
    DEFAULT_CONTEXT_TOKENS,
    AiError,
    AiProtocolError,
    AiRequestError,
    ChatClient,
    ChatResult,
    TokenBudget,
    budget_from_context,
)

#: SPEC §6 rule 3: transcription gets long timeouts — and a ceiling, so a wedged model
#: cannot hold the single slot forever.
TRANSCRIPTION_CAP_SECONDS: Final[float] = 300.0

#: The start line is the only variable in the prompt, so it is substituted with `replace`
#: rather than `format`: the JSON shape in the text is full of braces that `format` would try
#: to interpret as fields.
_PROMPT: Final[str] = (
    "You are transcribing a historical genealogical record image for a family researcher.\n"
    "Transcribe faithfully. Never invent, complete, or guess words, names or dates; an "
    "illegible stretch is transcribed as '...' inside its segment, not repaired.\n"
    'Answer with JSON only, of the shape {"segments": [{"text": "...", "confidence": 0.0}]}. '
    "One segment per physical line or clause you can distinguish. Confidence is your own "
    "honest certainty for that segment alone, 0.0 to 1.0 — say low when unsure; a low "
    "number is a kindness to the researcher, a high lie is not. "
)

_START_LINE: Final[str] = "Start at segment "

#: The prompt the corridor sends is hashed for provenance (SPEC 6 rule 2), so the hash is of the
#: fixed instruction text, not of the line number tacked on for a continuation pass.
_PROMPT_HASH: Final[str] = hashlib.sha256(_PROMPT.encode("utf-8")).hexdigest()


def _prompt(start_segment: int) -> str:
    return f"{_PROMPT}{_START_LINE}{start_segment} and stop cleanly at the end of a segment."


class TranscriptionCancelled(AiError):
    """The researcher hit cancel. The answer, if one arrived, is gone."""


@dataclass(frozen=True, slots=True)
class ImagePage:
    """The bytes of one page and what they claim to be — capture reads the file, we don't."""

    image: bytes
    mime: str

    def as_data_url(self) -> str:
        return f"data:{self.mime};base64,{base64.b64encode(self.image).decode('ascii')}"


#: SPEC §6 rule 4 sizes a call from the loaded model's context. A transcription *is* the answer,
#: so its reserve is a quarter of the window rather than the 1024 tokens a chat reply needs —
#: capped so one dense page cannot eat a 128k window and starve the next request. A page that
#: still overruns the cap is read in passes, and the pass ceiling stops a model that never stops
#: from holding the single slot (SPEC §6 rule 3) forever.
MAX_TRANSCRIPTION_TOKENS: Final[int] = 8192
MAX_TRANSCRIPTION_PASSES: Final[int] = 8

Json = Any


def transcription_budget(context_length: int | None) -> TokenBudget:
    """The response room a page of handwriting needs, sized to the model that is loaded."""
    reserve = min((context_length or DEFAULT_CONTEXT_TOKENS) // 4, MAX_TRANSCRIPTION_TOKENS)
    return budget_from_context(context_length, response_reserve=reserve)


@dataclass(frozen=True, slots=True)
class TranscriptionSettings:
    """Call-site controls: the cap is enforced inside, so a settings object cannot breach it.

    `start_segment` is where this pass begins numbering, which is what lets a cut-off page be
    continued instead of re-read; `max_passes` bounds how many times the page may be attempted.
    """

    timeout: float = TRANSCRIPTION_CAP_SECONDS
    cancel: threading.Event | None = None
    start_segment: int = 1
    max_passes: int = MAX_TRANSCRIPTION_PASSES


@dataclass(frozen=True, slots=True)
class Segment:
    text: str
    confidence: float


@dataclass(frozen=True, slots=True)
class TranscriptionAnswer:
    segments: tuple[Segment, ...]
    model: str
    prompt_hash: str
    raw: str
    truncated: bool = False

    @property
    def lowest_confidence(self) -> float:
        return min(segment.confidence for segment in self.segments)


def review_band(confidence: float) -> str:
    """SPEC §5 transcription-review bands, verbatim — the table is the policy, not a mood."""
    if not 0.0 <= confidence <= 1.0:
        raise ValueError(f"confidence {confidence!r} is outside 0..1 — validate before banding")
    if confidence >= 0.95:
        return "trusted"
    if confidence >= 0.80:
        return "review_recommended"
    if confidence >= 0.70:
        return "manual_review_required"
    return "uncertain"


def _strip_fences(content: str) -> str:
    stripped = content.strip()
    if stripped.startswith("```"):
        body = stripped.removeprefix("```json").removeprefix("```")
        return body.removesuffix("```").strip()
    return stripped


def _complete_objects(content: str) -> list[Json]:
    """Every object in the answer that the model managed to close.

    A response cut at the token ceiling ends inside its last segment. `raw_decode` walks the
    text the way a JSON parser would — it stops at the first brace that is genuinely balanced
    — so the segments already written survive and the half-written one is dropped rather than
    guessed at. This is what makes a multi-pass page possible: pass two starts where pass one
    stopped, not at the top of the image.
    """
    decoder = json.JSONDecoder()
    objects: list[Json] = []
    position = 0
    while True:
        brace = content.find("{", position)
        if brace < 0:
            return objects
        try:
            # The scan starts at a brace, so a value that decodes here is an object: the model's
            # segments, or a nested object inside them. Anything else cannot start with `{`.
            parsed, end = decoder.raw_decode(content, brace)
        except ValueError:
            position = brace + 1
            continue
        objects.append(parsed)
        position = end


def _segment_from(entry: Json, index: int) -> Segment:
    text = entry.get("text") if isinstance(entry, dict) else None
    confidence = entry.get("confidence") if isinstance(entry, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise AiProtocolError(f"segment {index} has no text")
    if not isinstance(confidence, (int, float)) or not 0.0 <= float(confidence) <= 1.0:
        raise AiProtocolError(f"segment {index} confidence {confidence!r} is outside 0..1")
    return Segment(text=text.strip(), confidence=float(confidence))


def _parse_segments(content: str) -> tuple[Segment, ...]:
    """The segments in the answer, whether or not the answer is a single clean JSON document.

    `raw_decode` reads the first complete JSON value and stops, which is what a real model does:
    it emits the object and then adds a sentence of commentary. A cut-off answer has no complete
    outer object at all, so the salvage path takes the segment objects that were closed and drops
    the one the ceiling interrupted.
    """
    stripped = _strip_fences(content)
    try:
        parsed, _ = json.JSONDecoder().raw_decode(stripped)
    except ValueError as error:
        segments = [
            entry
            for entry in _complete_objects(stripped)
            if isinstance(entry, dict) and "text" in entry
        ]
        if not segments:
            raise AiProtocolError(
                f"transcription answer was not JSON: {content[:120]!r}"
            ) from error
        return tuple(_segment_from(entry, index) for index, entry in enumerate(segments, start=1))
    raw_segments = parsed.get("segments") if isinstance(parsed, dict) else None
    if not isinstance(raw_segments, list) or not raw_segments:
        raise AiProtocolError("transcription JSON carried no non-empty 'segments' list")
    return tuple(_segment_from(entry, index) for index, entry in enumerate(raw_segments, start=1))


def transcribe_image(
    client: ChatClient,
    *,
    model: str | None,
    page: ImagePage,
    budget: TokenBudget,
    settings: TranscriptionSettings | None = None,
) -> TranscriptionAnswer:
    """One image in, per-segment transcription out. Refusals are named; nothing degrades quietly.

    ``model`` comes from ``Preflight.vision_model`` — passing None is the caller reporting
    what preflight saw, and the refusal says the gap out loud instead of substituting a
    text-only model, which SPEC §12 forbids for good reason.
    """
    settings = settings if settings is not None else TranscriptionSettings()
    if model is None:
        raise AiRequestError(
            "no vision-capable model is loaded in the model server — image transcription "
            "stays off rather than guessing at pixels with a text-only model; load a VLM and "
            "re-run preflight"
        )
    cancel = settings.cancel
    if not page.image:
        raise AiRequestError("transcription needs image bytes; an empty file is not a page")
    if cancel is not None and cancel.is_set():
        raise TranscriptionCancelled("cancelled before the request was sent")

    data_url = page.as_data_url()
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": _prompt(settings.start_segment)},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        }
    ]
    result: ChatResult = client.chat(
        messages,
        model=model,
        budget=budget,
        temperature=0.0,
        timeout=min(settings.timeout, TRANSCRIPTION_CAP_SECONDS),
    )
    if cancel is not None and cancel.is_set():
        raise TranscriptionCancelled(
            "cancelled while the model was thinking; the answer is discarded"
        )

    return TranscriptionAnswer(
        segments=_parse_segments(result.content),
        model=result.model,
        prompt_hash=_PROMPT_HASH,
        raw=result.content,
        truncated=result.finish_reason == "length",
    )


def transcribe_page(
    client: ChatClient,
    *,
    model: str | None,
    page: ImagePage,
    budget: TokenBudget,
    settings: TranscriptionSettings | None = None,
) -> TranscriptionAnswer:
    """Read a whole page even when one call cannot hold it.

    The model is asked to start at the next segment number, so a cut-off answer continues where
    it stopped rather than re-reading the page from the top and contradicting itself. The answer
    is still refused, never silently shortened, if the page needs more passes than the cap.
    """
    settings = settings if settings is not None else TranscriptionSettings()
    collected: list[Segment] = []
    seen: set[tuple[str, float]] = set()
    raw: list[str] = []
    for _ in range(settings.max_passes):
        answer = transcribe_image(
            client,
            model=model,
            page=page,
            budget=budget,
            settings=dataclasses.replace(settings, start_segment=len(collected) + 1),
        )
        raw.append(answer.raw)
        new: list[Segment] = []
        for segment in answer.segments:
            # Dedupe inside a pass as well as between passes. A small vision model stuck in a
            # repetition loop emits the same line dozens of times before the ceiling cuts it;
            # keeping those would turn one uncertain line into 88 "witnesses" of the same text
            # and inflate nothing but the segment count (SPEC 5: confidence is per leg).
            key = (segment.text, segment.confidence)
            if key in seen:
                continue
            seen.add(key)
            new.append(segment)
        if not new:
            # A pass that adds nothing is the model re-reading the page from the top. Keeping
            # it looping burns the single slot (SPEC 6 rule 3) and pretending it produced more
            # text would be a silent degradation (SPEC 12), so the corridor stops and says so.
            raise AiRequestError(
                f"pass {len(raw)} repeated the segments already read; the page stops at "
                f"segment {len(collected)} and is not written half-transcribed"
            )
        collected.extend(new)
        seen.update((segment.text, segment.confidence) for segment in new)
        # No separate between-passes cancel check: every pass goes through transcribe_image,
        # which refuses before sending and discards after an answer lands. A guard here would
        # be unreachable code pretending to add safety (SPEC 12: no silent degradation, and
        # no dead code claiming to prevent one).
        if not answer.truncated:
            return TranscriptionAnswer(
                segments=tuple(collected),
                model=answer.model,
                prompt_hash=_PROMPT_HASH,
                raw="\n".join(raw),
                truncated=False,
            )
    raise AiRequestError(
        f"the page needed more than {settings.max_passes} passes at the "
        f"{budget.response_reserve}-token ceiling; it is not written to the record "
        "half-read — split the image or use a model with a higher response ceiling"
    )

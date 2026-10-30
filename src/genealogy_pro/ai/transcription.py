"""Transcribing what a picture says — and only what it says.

Three promises, each enforced rather than advised: transcription requires a vision model
(a text model guessing at pixels would produce confident nonsense about an ancestor); the
wire timeout never crosses 300 seconds; a cancelled run throws its answer away. The output
is per-segment confidence in SPEC §5's bands, because a page half-legible is not "87%
transcribed" — the legible third and the smear are different facts.
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
from dataclasses import dataclass
from typing import Final

from .lmstudio import (
    AiError,
    AiProtocolError,
    AiRequestError,
    ChatResult,
    LmStudioClient,
    TokenBudget,
)

#: SPEC §6 rule 3: transcription gets long timeouts — and a ceiling, so a wedged model
#: cannot hold the single slot forever.
TRANSCRIPTION_CAP_SECONDS: Final[float] = 300.0

_PROMPT: Final[str] = (
    "You are transcribing a historical genealogical record image for a family researcher.\n"
    "Transcribe faithfully. Never invent, complete, or guess words, names or dates; an "
    "illegible stretch is transcribed as '...' inside its segment, not repaired.\n"
    'Answer with JSON only, of the shape {"segments": [{"text": "...", "confidence": 0.0}]}. '
    "One segment per physical line or clause you can distinguish. Confidence is your own "
    "honest certainty for that segment alone, 0.0 to 1.0 — say low when unsure; a low "
    "number is a kindness to the researcher, a high lie is not."
)


class TranscriptionCancelled(AiError):
    """The researcher hit cancel. The answer, if one arrived, is gone."""


@dataclass(frozen=True, slots=True)
class ImagePage:
    """The bytes of one page and what they claim to be — capture reads the file, we don't."""

    image: bytes
    mime: str

    def as_data_url(self) -> str:
        return f"data:{self.mime};base64,{base64.b64encode(self.image).decode('ascii')}"


@dataclass(frozen=True, slots=True)
class TranscriptionSettings:
    """Call-site controls: the cap is enforced inside, so a settings object cannot breach it."""

    timeout: float = TRANSCRIPTION_CAP_SECONDS
    cancel: threading.Event | None = None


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


def _parse_segments(content: str) -> tuple[Segment, ...]:
    try:
        parsed = json.loads(_strip_fences(content))
    except ValueError as error:
        raise AiProtocolError(f"transcription answer was not JSON: {error}") from error
    raw_segments = parsed.get("segments") if isinstance(parsed, dict) else None
    if not isinstance(raw_segments, list) or not raw_segments:
        raise AiProtocolError("transcription JSON carried no non-empty 'segments' list")
    segments: list[Segment] = []
    for index, entry in enumerate(raw_segments, start=1):
        text = entry.get("text") if isinstance(entry, dict) else None
        confidence = entry.get("confidence") if isinstance(entry, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise AiProtocolError(f"segment {index} has no text")
        if not isinstance(confidence, (int, float)) or not 0.0 <= float(confidence) <= 1.0:
            raise AiProtocolError(f"segment {index} confidence {confidence!r} is outside 0..1")
        segments.append(Segment(text=text.strip(), confidence=float(confidence)))
    return tuple(segments)


def transcribe_image(
    client: LmStudioClient,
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
            "no vision-capable model is loaded in LM Studio (no mmproj) — image transcription "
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
                {"type": "text", "text": _PROMPT},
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
        prompt_hash=hashlib.sha256(_PROMPT.encode("utf-8")).hexdigest(),
        raw=result.content,
    )

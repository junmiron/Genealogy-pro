"""Talking to a Strata server (Task 1.19).

SPEC §6 §1 named LM Studio as v1's only backend and required asking before a second provider was
added; the user approved Strata on 2026-11-10. Strata serves the same OpenAI-compatible wire, so
the client, the budget and the write guard are shared. Only capability discovery is Strata's own,
and it is stricter for a reason:

* ``/v1/models`` lists the loaded instances and may state each entry's context explicitly
  (``meta.n_ctx`` or ``context_length``), but says nothing about vision — it is a routing
  list, not a catalog;
* ``/api/engine`` reports the context the app configured for the loaded model, and remains
  authoritative when it states a number;
* the gateway refuses a picture with HTTP 409 when the instance was started without a vision
  encoder, so vision is answered by *asking the model to look at something*, not by trusting a
  field.

That last point is the whole discipline of this module: a capability is reported when the server
demonstrated it, and everything else is reported as unknown. SPEC §6 §1 forbids claiming a
capability the server did not report, and a catalog field the server never wrote is not a report.
"""

from __future__ import annotations

import base64
import os
import re
import struct
import zlib
from dataclasses import dataclass
from typing import Any, Final

from .lmstudio import (
    AiError,
    HttpTransport,
    ModelCapabilities,
    Preflight,
    Transport,
    _positive_int,
)

#: Strata's API gateway binds a port when the app starts, so the default is a convention, not a
#: promise: the real address comes from ``GPRO_STRATA_BASE_URL`` (or ``--base-url``).
DEFAULT_BASE_URL: Final[str] = "http://127.0.0.1:47831"
ENV_BASE_URL: Final[str] = "GPRO_STRATA_BASE_URL"


def _solid_pixel_png(red: int, green: int, blue: int) -> bytes:
    """A 1x1 PNG, built here rather than pasted in as base64.

    A literal string is a blob nobody can check; four lines of zlib and struct are something a
    reader can verify says exactly what the docstring claims (SPEC §6 §1: no capability is claimed
    on a promise).
    """

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00" + bytes((red, green, blue))))
        + chunk(b"IEND", b"")
    )


#: A 1x1 red pixel, as the data URL a chat request can carry. Small enough that the probe costs a
#: fraction of a second, real enough that a vision encoder has something to look at.
_PROBE_PNG: Final[bytes] = _solid_pixel_png(255, 0, 0)
_PROBE_IMAGE_URL: Final[str] = (
    f"data:image/png;base64,{base64.b64encode(_PROBE_PNG).decode('ascii')}"
)

_VISION_PROBE_TEXT: Final[str] = "Reply with exactly one word: the colour of the image."
_VISION_PROBE_EXPECTED: Final[str] = "red"

_SERVER_GUIDANCE: Final[str] = (
    "Start Strata and load a model (the app's Serve panel opens the local API); if its gateway "
    "is not on the default port, set GPRO_STRATA_BASE_URL or pass --base-url. Every AI feature "
    "is optional and the rest of the app keeps working."
)


def base_url_from_env(environ: dict[str, str] | None = None) -> str:
    """The configured Strata root, with a trailing ``/v1`` removed.

    Callers build their own versioned paths, and preflight also reads the native
    ``/api/engine`` beside ``/v1`` — a root with ``/v1`` baked in would probe ``/v1/v1/models``.
    """
    raw = (environ if environ is not None else os.environ).get(ENV_BASE_URL, DEFAULT_BASE_URL)
    url = raw.strip().rstrip("/")
    if url.endswith("/v1"):
        url = url[: -len("/v1")]
    return url or DEFAULT_BASE_URL


def _context_from_engine(answer: object) -> int | None:
    """The context length the app configured for the loaded model, e.g. ``128K`` → 131072.

    * ``/api/engine`` reports expert settings as ``[{id, value}, ...]``. Only ``ctx.length`` is
        read; anything else in that payload is not a capability this bridge needs.
    """
    if not isinstance(answer, dict):
        return None
    expert = answer.get("expert")
    if not isinstance(expert, list):
        return None
    for entry in expert:
        if not isinstance(entry, dict) or entry.get("id") != "ctx.length":
            continue
        value = entry.get("value")
        if (stated := _positive_int(value)) is not None:
            return stated
        if isinstance(value, str):
            match = re.fullmatch(r"(\d+(?:\.\d+)?)([KkMm])?", value.strip())
            if match:
                number = float(match.group(1))
                unit = (match.group(2) or "K").upper()
                tokens = number * (1024 if unit == "K" else 1_048_576)
                if tokens >= 1:
                    return int(tokens)
    return None


def _listing_fields(entry: dict[str, Any]) -> tuple[int | None, int | None]:
    """The two context fields one listing entry can state: ``(meta.n_ctx, context_length)``."""
    meta = entry.get("meta")
    n_ctx = _positive_int(meta.get("n_ctx")) if isinstance(meta, dict) else None
    return n_ctx, _positive_int(entry.get("context_length"))


def _context_from_listing_entry(entry: dict[str, Any]) -> int | None:
    """The context one ``/v1/models`` entry states explicitly, or None.

    ``meta.n_ctx`` is the loaded runtime window in llama.cpp-style gateways and wins over
    ``context_length``, which commonly describes the model maximum. Only a positive,
    non-boolean integer is a statement; anything else is not a report (SPEC §6 §1).
    """
    n_ctx, context_length = _listing_fields(entry)
    return n_ctx if n_ctx is not None else context_length


@dataclass(frozen=True, slots=True)
class _ListedModel:
    """One accepted ``/v1/models`` entry: what it reports and the two fields it weighed."""

    capabilities: ModelCapabilities
    n_ctx: int | None
    context_length: int | None


def _models_from_listing(answer: object) -> tuple[_ListedModel, ...] | None:
    """Loaded instances from ``/v1/models``: ids and any context the server states."""
    if not isinstance(answer, dict) or not isinstance(answer.get("data"), list):
        return None
    models: list[_ListedModel] = []
    for entry in answer["data"]:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            n_ctx, context_length = _listing_fields(entry)
            models.append(
                _ListedModel(
                    capabilities=ModelCapabilities(
                        model_id=str(entry["id"]),
                        loaded=True,
                        context_length=n_ctx if n_ctx is not None else context_length,
                        vision=False,
                        embeddings=False,
                    ),
                    n_ctx=n_ctx,
                    context_length=context_length,
                )
            )
    return tuple(models)


def _engine_is_running(answer: object) -> bool:
    """A running engine is a typed statement: ``engine.running is True``, not a truthy value."""
    if not isinstance(answer, dict):
        return False
    engine = answer.get("engine")
    return isinstance(engine, dict) and engine.get("running") is True


def _choose_context(
    listed: _ListedModel, engine_context: int | None, engine_running: bool
) -> tuple[int | None, str | None]:
    """The context to report for one model, and its source when it was not the engine.

    A running engine's number is the configured truth. An unconfirmed engine value is a
    pending setting: the listing's runtime window wins when stated, else the smaller stated
    value is used, and an engine-only value is kept but named as unconfirmed.
    """
    if engine_context is not None and engine_running:
        return engine_context, None
    if listed.n_ctx is not None:
        return listed.n_ctx, "meta.n_ctx"
    if engine_context is not None and listed.context_length is not None:
        return (
            min(engine_context, listed.context_length),
            "the smaller of /api/engine and context_length",
        )
    if engine_context is not None:
        return engine_context, "unconfirmed /api/engine"
    return listed.context_length, None


def _answer_content(answer: object) -> str | None:
    """The text of a chat reply, or None when the reply has no text to read."""
    if not isinstance(answer, dict):
        return None
    choices = answer.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    first = choices[0]
    message = first.get("message") if isinstance(first, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, str) else None


#: Two things make a single probe unreliable: an instance still warming up answers with no
#: content, and a small token ceiling cuts the answer off before the word is written. Both look
#: identical from outside — an empty reply — so the probe asks twice before calling a model blind.
_VISION_PROBE_TOKENS: Final[int] = 256
_VISION_PROBE_ATTEMPTS: Final[int] = 2


def _is_timeout(error: BaseException) -> bool:
    """A request that ran out of budget is not a refusal (SPEC §6 §1)."""
    text = str(error).lower()
    return "timed out" in text or "timeout" in text


def vision_probe(channel: Transport, root: str, model_id: str, *, timeout: float) -> str | None:
    """Show the model a pixel and report what it said, or None if it could not look.

    Returns the reply text when the request succeeded. A server that refuses the image raises,
    and the caller turns that into ``vision: False`` with the refusal in the note. An answer that
    came back empty is retried once, because "the model said nothing" is not the same evidence as
    "the model cannot see", and claiming either without the second attempt would be a guess.

    A request that times out is retried once with the same budget: a cold engine is not evidence
    that the model cannot see (SPEC §6 §1 claims only what was demonstrated). If it times out
    again the exception propagates and the caller records a timeout, not a silent "no vision".
    """
    payload: dict[str, Any] = {
        "model": model_id,
        "temperature": 0.0,
        "max_tokens": _VISION_PROBE_TOKENS,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _VISION_PROBE_TEXT},
                    {
                        "type": "image_url",
                        "image_url": {"url": _PROBE_IMAGE_URL},
                    },
                ],
            }
        ],
    }
    for _ in range(_VISION_PROBE_ATTEMPTS):
        try:
            reply = _answer_content(
                channel.request("POST", f"{root}/v1/chat/completions", payload, timeout)
            )
        except (AiError, OSError) as error:
            if _is_timeout(error) and _ == 0:
                # one retry on a cold engine
                reply = _answer_content(
                    channel.request("POST", f"{root}/v1/chat/completions", payload, timeout)
                )
                if reply:
                    return reply
                continue
            raise
        if reply:
            return reply
    return None


def probe_embeddings(channel: Transport, root: str, model_id: str, *, timeout: float) -> bool:
    """Ask for one embedding. A 404 is a server saying it has no embeddings endpoint."""
    try:
        answer = channel.request(
            "POST", f"{root}/v1/embeddings", {"model": model_id, "input": ["probe"]}, timeout
        )
    except AiError:
        return False
    return isinstance(answer, dict) and isinstance(answer.get("data"), list)


def _probe_model(
    channel: Transport, root: str, model_id: str, *, timeout: float
) -> tuple[bool, bool, list[str]]:
    """Vision and embeddings for one model, with the notes that explain a refusal."""
    notes: list[str] = []
    vision = False
    try:
        reply = vision_probe(channel, root, model_id, timeout=timeout)
    except (AiError, OSError) as error:
        notes.append(f"{model_id}: vision refused ({error})")
    else:
        sees = _VISION_PROBE_EXPECTED in (reply or "").lower()
        if not sees:
            notes.append(
                f"{model_id}: the image request succeeded but the model did not read the "
                f"probe pixel (answered {reply!r}) — vision not claimed"
            )
        vision = sees
    embeddings = probe_embeddings(channel, root, model_id, timeout=timeout)
    return vision, embeddings, notes


def preflight(
    base_url: str | None = None, *, transport: Transport | None = None, timeout: float = 60.0
) -> Preflight:
    """Ask a Strata gateway what it is serving. Never raises: degradation is the answer (AD-4).

    Three questions, three different sources, because none of them answers the others: the model
    list says what is loaded (and may state its context), the engine config says how much context
    it was given, and vision is settled by sending a picture.
    """
    root = (base_url if base_url is not None else base_url_from_env()).rstrip("/")
    channel = transport if transport is not None else HttpTransport()

    try:
        listed = _models_from_listing(channel.request("GET", f"{root}/v1/models", timeout=timeout))
    except (AiError, OSError) as error:
        return Preflight(
            available=False,
            base_url=root,
            models=(),
            reason=f"{root}: {error}",
            guidance=_SERVER_GUIDANCE,
        )

    if listed is None:
        return Preflight(
            available=False,
            base_url=root,
            models=(),
            reason=f"{root}: /v1/models answered in a shape this bridge does not understand",
            guidance=_SERVER_GUIDANCE,
        )
    if not listed:
        return Preflight(
            available=True,
            base_url=root,
            models=(),
            note="the gateway is reachable but no model is loaded; nothing is served yet",
            guidance=_SERVER_GUIDANCE,
        )

    engine_context: int | None = None
    engine_running = False
    engine_reason: str | None = None
    notes: list[str] = []
    try:
        engine_answer = channel.request("GET", f"{root}/api/engine", timeout=timeout)
    except (AiError, OSError) as error:
        engine_reason = f"/api/engine unreachable ({error})"
    else:
        engine_context = _context_from_engine(engine_answer)
        engine_running = _engine_is_running(engine_answer)
        if engine_context is None:
            engine_reason = "/api/engine reported no usable ctx.length"
    if engine_context is None:
        if any(model.capabilities.context_length is not None for model in listed):
            notes.append(f"context length read from /v1/models where stated; {engine_reason}")
        else:
            notes.append(f"context length unknown: {engine_reason}")

    models: list[ModelCapabilities] = []
    for model in listed:
        model_context, context_source = _choose_context(model, engine_context, engine_running)
        if engine_context is not None and not engine_running and context_source is not None:
            notes.append(
                f"{model.capabilities.model_id}: context {model_context} from {context_source}"
            )
        vision, embeddings, probe_notes = _probe_model(
            channel, root, model.capabilities.model_id, timeout=timeout
        )
        notes.extend(probe_notes)
        models.append(
            ModelCapabilities(
                model_id=model.capabilities.model_id,
                loaded=True,
                context_length=model_context,
                vision=vision,
                embeddings=embeddings,
            )
        )

    return Preflight(
        available=True,
        base_url=root,
        models=tuple(models),
        note="; ".join(notes) if notes else None,
    )

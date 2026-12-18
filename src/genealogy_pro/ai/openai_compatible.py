"""Any OpenAI-compatible local model server (SPEC §6 §1's provider-neutral client).

LM Studio and Strata each add their own discovery on top of the same wire; this backend adds none.
It reads the model listing, takes the context an entry states (``meta.n_ctx`` or
``context_length``), demonstrates vision with the probe image and probes embeddings. It never asks
for a vendor-specific endpoint, so a plain llama.cpp, vLLM or gateway server is usable by name.
"""

from __future__ import annotations

import os
from typing import Final

from .lmstudio import AiError, HttpTransport, ModelCapabilities, Preflight, Transport
from .strata import _models_from_listing, _probe_model

#: A local server, not a hosted API: nothing here reads a credential.
DEFAULT_BASE_URL: Final[str] = "http://127.0.0.1:8080"
ENV_BASE_URL: Final[str] = "GPRO_OPENAI_BASE_URL"

_GUIDANCE: Final[str] = (
    "Start the local OpenAI-compatible server and load a model; if it is not on the default "
    "port, set GPRO_OPENAI_BASE_URL or pass --base-url. Every AI feature is optional and the "
    "rest of the app keeps working."
)


def base_url_from_env(environ: dict[str, str] | None = None) -> str:
    """The configured server root, with a trailing ``/v1`` removed."""
    raw = (environ if environ is not None else os.environ).get(ENV_BASE_URL, DEFAULT_BASE_URL)
    url = raw.strip().rstrip("/")
    if url.endswith("/v1"):
        url = url[: -len("/v1")]
    return url or DEFAULT_BASE_URL


def preflight(
    base_url: str | None = None, *, transport: Transport | None = None, timeout: float = 60.0
) -> Preflight:
    """Ask a generic server what it is serving. Never raises: degradation is the answer (AD-4)."""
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
            guidance=_GUIDANCE,
        )
    if listed is None:
        return Preflight(
            available=False,
            base_url=root,
            models=(),
            reason=f"{root}: /v1/models answered in a shape this bridge does not understand",
            guidance=_GUIDANCE,
        )
    if not listed:
        return Preflight(
            available=True,
            base_url=root,
            models=(),
            note="the server is reachable but no model is loaded; nothing is served yet",
            guidance=_GUIDANCE,
        )

    notes: list[str] = []
    models: list[ModelCapabilities] = []
    for entry in listed:
        model_id = entry.capabilities.model_id
        vision, embeddings, probe_notes = _probe_model(channel, root, model_id, timeout=timeout)
        notes.extend(probe_notes)
        models.append(
            ModelCapabilities(
                model_id=model_id,
                loaded=True,
                context_length=entry.capabilities.context_length,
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

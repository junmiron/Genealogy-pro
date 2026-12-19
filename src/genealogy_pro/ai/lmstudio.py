"""The LM Studio probe, and the transport every local-model bridge shares.

Task 1.19 added Strata (`strata.py`), so this module owns two things: the LM Studio capability
probe, and the provider-neutral parts a second server reuses — the transport, the fixture
recorder, the token budget and the single-slot chat client.

The contract (SPEC §6, AD-4): connect to an already-running local server — never spawn a
process, never load a model, never name one. What the server reports is what the app
believes: the loaded model, the context it was loaded with, whether vision answers. When
the server is off, that is a named, guidance-carrying state, not an exception and not a
lie about capabilities.

Every request goes through a ``Transport``, so tests can replay recorded bytes instead of
holding a GPU hostage (``FixtureTransport``); ``RecordingTransport`` produces those bytes
once a live server exists. One slot, one request, per SPEC §6 rule 3.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

type Json = dict[str, Any]

DEFAULT_BASE_URL: Final[str] = "http://localhost:1234"
ENV_BASE_URL: Final[str] = "GPRO_LMSTUDIO_BASE_URL"

#: SPEC §6 rule 4: retrieval must be designed for this, not for 128k.
DEFAULT_CONTEXT_TOKENS: Final[int] = 8192
DEFAULT_RESPONSE_RESERVE: Final[int] = 1024
_MIN_PROMPT_TOKENS: Final[int] = 256

_SERVER_GUIDANCE: Final[str] = (
    "Start the LM Studio local server (lms server start, or the app's Developer tab) and "
    "load a model; every AI feature is optional and the rest of the app keeps working."
)


class AiError(RuntimeError):
    """Base for anything this bridge refuses to pretend about."""


class AiRequestError(AiError):
    """The server was reached but would not (or could not) answer, or a fixture is missing."""


class AiProtocolError(AiError):
    """An answer arrived in a shape the contract does not describe."""


def base_url_from_env(environ: dict[str, str] | None = None) -> str:
    """The configured server root, without a trailing ``/v1`` or slash.

    Callers append their own versioned paths, and LM Studio's native catalog lives beside
    ``/v1``, not under it — keeping the root clean is what lets preflight read both.
    """
    raw = (environ if environ is not None else os.environ).get(ENV_BASE_URL, DEFAULT_BASE_URL)
    url = raw.strip().rstrip("/")
    if url.endswith("/v1"):
        url = url[: -len("/v1")]
    return url or DEFAULT_BASE_URL


# ------------------------------------------------------------------ transports


class Transport(Protocol):
    """One JSON request in, one JSON answer out. The seam every AI test drives through."""

    def request(
        self, method: str, url: str, payload: Json | None = None, timeout: float = 30.0
    ) -> object: ...


class HttpTransport:
    """urllib against the local server. No third-party HTTP, so no new dependency to audit."""

    def __init__(self, headers: dict[str, str] | None = None) -> None:
        #: Extra request headers (e.g. Authorization for a cloud or managed local backend).
        self._headers = dict(headers or {})

    def request(
        self, method: str, url: str, payload: Json | None = None, timeout: float = 30.0
    ) -> object:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(url, data=body, method=method)
        request.add_header("accept", "application/json")
        if body is not None:
            request.add_header("content-type", "application/json")
        for name, value in self._headers.items():
            request.add_header(name, value)
        try:
            with urlopen(request, timeout=timeout) as response:
                raw = response.read()
        except HTTPError as error:
            raise AiRequestError(f"{method} {url}: HTTP {error.code}") from error
        except (URLError, OSError) as error:
            raise AiRequestError(f"{method} {url}: {getattr(error, 'reason', error)}") from error
        try:
            parsed: object = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as error:
            raise AiProtocolError(f"{method} {url}: response was not JSON") from error
        return parsed


def _canonical(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _fixture_key(method: str, url: str, payload: object) -> str:
    """Key on method + path + body, never the host: a recording outlives the port it got."""
    path = urlsplit(url).path
    seed = f"{method}\n{path}\n{_canonical(payload)}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:20]


class RecordingTransport:
    """Pass requests through and save each answer, keyed by the request that produced it."""

    def __init__(self, inner: Transport, directory: Path) -> None:
        self._inner = inner
        self._directory = directory
        self._directory.mkdir(parents=True, exist_ok=True)

    def request(
        self, method: str, url: str, payload: Json | None = None, timeout: float = 30.0
    ) -> object:
        answer = self._inner.request(method, url, payload, timeout)
        key = _fixture_key(method, url, payload)
        manifest = self._read_manifest()
        manifest["entries"][key] = {"method": method, "path": urlsplit(url).path}
        (self._directory / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        (self._directory / f"{key}.json").write_text(json.dumps(answer), encoding="utf-8")
        return answer

    def _read_manifest(self) -> Json:
        path = self._directory / "manifest.json"
        if path.exists():
            loaded: Json = json.loads(path.read_text(encoding="utf-8"))
            return loaded
        return {"entries": {}}


class FixtureTransport:
    """Replay recorded bytes with no server and no network — determinism means twice the same.

    An unrecorded request is an error, never an invented answer: a silent fallback to a
    made-up response would make every fixture test a fiction.
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def request(
        self, method: str, url: str, payload: Json | None = None, _timeout: float = 30.0
    ) -> object:
        key = _fixture_key(method, url, payload)
        path = self._directory / f"{key}.json"
        if not path.is_file():
            raise AiRequestError(
                f"no recorded fixture for {method} {urlsplit(url).path} (key {key})"
            )
        recorded: object = json.loads(path.read_text(encoding="utf-8"))
        return recorded


# ------------------------------------------------------------------ preflight


@dataclass(frozen=True, slots=True)
class ModelCapabilities:
    """What the server reported about one model — no more, and never a guess."""

    model_id: str
    loaded: bool
    context_length: int | None
    vision: bool
    embeddings: bool


@dataclass(frozen=True, slots=True)
class Preflight:
    """The AI situation at the moment of asking: available, and if not, why and what to do."""

    available: bool
    base_url: str
    models: tuple[ModelCapabilities, ...]
    reason: str | None = None
    guidance: str | None = None
    note: str | None = None

    def selected_models(self) -> tuple[ModelCapabilities, ...]:
        return tuple(model for model in self.models if model.loaded)

    @property
    def chat_model(self) -> str | None:
        for model in self.selected_models():
            if not model.embeddings:
                return model.model_id
        return None

    @property
    def vision_model(self) -> ModelCapabilities | None:
        for model in self.selected_models():
            if model.vision:
                return model
        return None

    @property
    def embeddings_model(self) -> ModelCapabilities | None:
        for model in self.selected_models():
            if model.embeddings:
                return model
        return None


def _positive_int(value: object) -> int | None:
    """A stated number: positive, integer, and not a boolean wearing int's clothes."""
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def _from_native(entry: object) -> ModelCapabilities | None:
    if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
        return None
    context = _positive_int(entry.get("loaded_context_length")) or _positive_int(
        entry.get("max_context_length")
    )
    return ModelCapabilities(
        model_id=str(entry["id"]),
        loaded=str(entry.get("state", "")).lower() == "loaded",
        context_length=context,
        vision=bool(entry.get("mmproj")),
        embeddings=str(entry.get("type", "")).lower() == "embeddings",
    )


def _from_listing(answer: object) -> tuple[ModelCapabilities, ...] | None:
    if not isinstance(answer, dict) or not isinstance(answer.get("data"), list):
        return None
    models: list[ModelCapabilities] = []
    for entry in answer["data"]:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            # LM Studio's OpenAI listing shows loaded models only; capabilities stay unknown.
            models.append(
                ModelCapabilities(
                    model_id=str(entry["id"]),
                    loaded=True,
                    context_length=None,
                    vision=False,
                    embeddings=False,
                )
            )
    return tuple(models)


def preflight(
    base_url: str | None = None, *, transport: Transport | None = None, timeout: float = 60.0
) -> Preflight:
    """Ask the server what it actually is. Never raises: degradation is the answer (AD-4).

    The native ``/api/v0/models`` catalog comes first because it reports what is *loaded*,
    the loaded context length, and vision — the OpenAI-compatible endpoint reports none of
    that, so a fallback there carries an honest note and claims no capabilities it cannot see.
    """
    root = base_url if base_url is not None else base_url_from_env()
    root = root.rstrip("/")
    channel = transport if transport is not None else HttpTransport()

    native_error: str | None = None
    try:
        answer = channel.request("GET", f"{root}/api/v0/models", timeout=timeout)
        if isinstance(answer, list):
            models = tuple(
                capability for entry in answer if (capability := _from_native(entry)) is not None
            )
            if models:
                return Preflight(available=True, base_url=root, models=models)
            native_error = "the native catalog listed no usable model entries"
    except (AiError, OSError) as error:
        native_error = str(error)

    try:
        listed = _from_listing(channel.request("GET", f"{root}/v1/models", timeout=timeout))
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
            reason=f"{root}: neither catalog answered in a known shape ({native_error})",
            guidance=_SERVER_GUIDANCE,
        )
    return Preflight(
        available=True,
        base_url=root,
        models=listed,
        note=(
            "capabilities unknown: the native catalog was unreachable, so vision and context "
            f"length are not claimed ({native_error})"
        ),
    )


# ------------------------------------------------------------------ budgeting


@dataclass(frozen=True, slots=True)
class TokenBudget:
    """What the prompt may occupy. The reserve stands aside; it is not spare prompt."""

    context_total: int
    response_reserve: int
    prompt_tokens: int


def budget_from_context(
    context_length: int | None, *, response_reserve: int = DEFAULT_RESPONSE_RESERVE
) -> TokenBudget:
    """Context minus reserve (SPEC §6 rule 4). Too small to be useful is refused, not squeezed."""
    total = DEFAULT_CONTEXT_TOKENS if context_length is None else context_length
    prompt = total - response_reserve
    if prompt < _MIN_PROMPT_TOKENS:
        raise AiRequestError(
            f"a {total}-token context leaves {prompt} tokens after a "
            f"{response_reserve}-token reserve; that cannot carry evidence and an answer "
            "— load a larger model instead of truncating the family"
        )
    return TokenBudget(context_total=total, response_reserve=response_reserve, prompt_tokens=prompt)


# ------------------------------------------------------------------ client


@dataclass(frozen=True, slots=True)
class ChatResult:
    """One completion, with the reason the model stopped.

    `finish_reason` is not decoration: `"length"` means the answer was cut at the token ceiling
    (SPEC §6 rule 2), and a caller that cannot tell that apart from a normal stop will treat a
    half-transcribed page as a whole one.
    """

    content: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None


class ChatClient:
    """Chat and embeddings against one loaded model, one request in flight (SPEC §6 rule 3).

    The model id always comes from a caller who read it off a preflight — naming a model
    here would decide for the user which model answers about their family.
    """

    def __init__(self, transport: Transport, base_url: str | None = None) -> None:
        self._transport = transport
        self._base_url = (base_url if base_url is not None else base_url_from_env()).rstrip("/")
        self.slot = threading.Lock()

    def chat(
        self,
        messages: list[Json],
        *,
        model: str,
        budget: TokenBudget,
        temperature: float = 0.0,
        timeout: float = 120.0,
    ) -> ChatResult:
        if not messages:
            raise AiRequestError("chat needs at least one message")
        payload: Json = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": budget.response_reserve,
        }
        with self.slot:
            answer = self._transport.request(
                "POST", f"{self._base_url}/v1/chat/completions", payload, timeout
            )
        if (
            not isinstance(answer, dict)
            or not isinstance(answer.get("choices"), list)
            or not answer["choices"]
        ):
            raise AiProtocolError(
                "chat completion carried no choices — an empty answer is not a transcription"
            )
        choice = answer["choices"][0]
        message = choice.get("message") if isinstance(choice, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise AiProtocolError("chat completion's first choice has no message content")
        raw_usage = answer.get("usage")
        usage: Json = raw_usage if isinstance(raw_usage, dict) else {}
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        reason = choice.get("finish_reason") if isinstance(choice, dict) else None
        return ChatResult(
            content=content,
            model=str(answer.get("model", model)),
            prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
            completion_tokens=completion_tokens if isinstance(completion_tokens, int) else None,
            finish_reason=reason if isinstance(reason, str) else None,
        )

    def embed(
        self, texts: list[str], *, model: str, timeout: float = 120.0
    ) -> tuple[tuple[float, ...], ...]:
        if not texts:
            return ()
        with self.slot:
            answer = self._transport.request(
                "POST", f"{self._base_url}/v1/embeddings", {"model": model, "input": texts}, timeout
            )
        if not isinstance(answer, dict) or not isinstance(answer.get("data"), list):
            raise AiProtocolError("embeddings response carried no data list")
        vectors: list[tuple[float, ...]] = []
        for entry in answer["data"]:
            raw = entry.get("embedding") if isinstance(entry, dict) else None
            if not isinstance(raw, list) or not all(
                isinstance(number, (int, float)) for number in raw
            ):
                raise AiProtocolError("an embedding entry was not a list of numbers")
            vectors.append(tuple(float(number) for number in raw))
        if len(vectors) != len(texts):
            raise AiProtocolError(f"asked for {len(texts)} embeddings, got {len(vectors)}")
        return tuple(vectors)

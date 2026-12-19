"""Which local model server the app is allowed to talk to (Task 1.19, SPEC §6 rule 1).

SPEC §6 §1 said "LM Studio (local server, OpenAI-compatible API) ... no other provider supported
in v1" and made adding one a question to ask, not a decision to make. The user asked for Strata on
2026-11-10, so this module is where a second backend enters: one table of backends, each with its
address, its environment variable and the probe that reports what it can do.

The registry exists so no other module has to branch on a provider name. A command resolves a
backend once, calls ``probe``, and gets the same ``Preflight`` shape it got before. Adding a third
server means adding a row here and a probe next to it — nothing in the extraction, transcription or
review corridor changes, which is exactly what SPEC §6 §1 meant by "the client interface stays
provider-neutral".
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Final

from genealogy_pro.ai import cloud, lmstudio, openai_compatible, strata
from genealogy_pro.ai.lmstudio import AiRequestError, Preflight, Transport
from genealogy_pro.ai.local_runtime import supervisor

#: The backend used when nobody says otherwise. Strata is the default because it is the
#: model we are working with and every fixture in tests/fixtures/llm was recorded from it.
DEFAULT_BACKEND: Final[str] = "strata"
ENV_BACKEND: Final[str] = "GPRO_AI_BACKEND"


@dataclass(frozen=True, slots=True)
class Backend:
    """One local model server: where it is, how it is configured, how it is asked about itself."""

    name: str
    env_var: str
    default_base_url: str
    #: `probe(root, transport=..., timeout=...) -> Preflight`. Every backend answers the same
    # question with the same report; only the discovery differs.
    probe: Callable[..., Preflight]
    #: Optional settings-backed address resolver (used by cloud and managed local rows).
    base_url_resolver: Callable[[Mapping[str, str] | None], str] | None = None

    def base_url(self, environ: Mapping[str, str] | None = None) -> str:
        """The configured address, or the default if nothing was configured."""
        source = environ if environ is not None else os.environ
        if self.base_url_resolver is not None:
            return self.base_url_resolver(source)
        return self._env_base_url(source)

    def _env_base_url(self, environ: Mapping[str, str]) -> str:
        raw = environ.get(self.env_var)
        if not raw:
            return self.default_base_url
        url = raw.strip().rstrip("/")
        return url[: -len("/v1")] if url.endswith("/v1") else url


BACKENDS: Final[dict[str, Backend]] = {
    "lmstudio": Backend(
        name="lmstudio",
        env_var=lmstudio.ENV_BASE_URL,
        default_base_url=lmstudio.DEFAULT_BASE_URL,
        probe=lmstudio.preflight,
    ),
    "strata": Backend(
        name="strata",
        env_var=strata.ENV_BASE_URL,
        default_base_url=strata.DEFAULT_BASE_URL,
        probe=strata.preflight,
    ),
    "openai": Backend(
        name="openai",
        env_var=openai_compatible.ENV_BASE_URL,
        default_base_url=openai_compatible.DEFAULT_BASE_URL,
        probe=openai_compatible.preflight,
    ),
    "cloud": Backend(
        name="cloud",
        env_var=cloud.ENV_BASE_URL,
        default_base_url=cloud.DEFAULT_BASE_URL,
        probe=cloud.preflight,
        base_url_resolver=cloud.base_url_from_sources,
    ),
    "local": Backend(
        name="local",
        env_var="GPRO_LOCAL_BASE_URL",
        default_base_url="",
        probe=supervisor.local_preflight,
        base_url_resolver=supervisor.local_base_url,
    ),
}


def resolve_backend(name: str | None) -> Backend:
    """Look up a backend by name. An unknown name is a typo, and a typo is reported as one."""
    key = (name or DEFAULT_BACKEND).strip().lower()
    try:
        return BACKENDS[key]
    except KeyError:
        known = ", ".join(sorted(BACKENDS))
        raise AiRequestError(f"unknown AI backend {name!r}; choose one of: {known}") from None


def backend_from_env(environ: Mapping[str, str] | None = None) -> Backend:
    """The backend the environment names, defaulting to LM Studio (SPEC §6 rule 1)."""
    return resolve_backend((environ if environ is not None else os.environ).get(ENV_BACKEND))


def preflight_for(
    name: str | None,
    base_url: str | None = None,
    *,
    transport: Transport | None = None,
    timeout: float = 60.0,
    environ: Mapping[str, str] | None = None,
) -> Preflight:
    """Probe one backend. ``base_url`` wins over the environment, which wins over the default."""
    backend = resolve_backend(name)
    return backend.probe(
        base_url if base_url is not None else backend.base_url(environ),
        transport=transport,
        timeout=timeout,
    )

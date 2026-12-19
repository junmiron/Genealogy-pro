"""The ``cloud`` backend: a user-configured OpenAI-compatible provider.

The address, model and key come from per-user desktop settings (or the ``GPRO_CLOUD_*``
environment overrides used by tests and the CLI). The key is sent only as a bearer header to the
configured host, is required, and non-loopback addresses must use HTTPS. No error, report or log
line ever includes it.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Final
from urllib.parse import urlsplit

from . import openai_compatible
from .lmstudio import HttpTransport, Preflight, Transport

DEFAULT_BASE_URL: Final[str] = ""
ENV_BASE_URL: Final[str] = "GPRO_CLOUD_BASE_URL"
ENV_MODEL: Final[str] = "GPRO_CLOUD_MODEL"
ENV_API_KEY: Final[str] = "GPRO_CLOUD_API_KEY"

_LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})
#: The app layer registers this reader so ``ai/`` never imports ``app/`` (no layer cycle).
SettingsReader = Callable[[Mapping[str, str]], tuple[str, str, str]]
_settings_reader: SettingsReader | None = None


def set_settings_reader(reader: SettingsReader | None) -> None:
    global _settings_reader  # noqa: PLW0603 - one process-wide settings bridge, set once
    _settings_reader = reader


_GUIDANCE: Final[str] = (
    "Open AI setup in Settings and check the base URL, model and API key. Every deterministic "
    "surface keeps working without the cloud provider."
)


@dataclass(frozen=True, slots=True)
class CloudConfig:
    """Cloud provider settings; the key is hidden from repr."""

    base_url: str = ""
    model: str = ""
    api_key: str = field(default="", repr=False)


def normalize_root(url: str) -> str:
    """Strip whitespace, a trailing slash and a trailing ``/v1`` from a base URL."""
    root = url.strip().rstrip("/")
    if root.endswith("/v1"):
        root = root[: -len("/v1")]
    return root


def is_loopback(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    return host in _LOOPBACK_HOSTS


def load_config(environ: Mapping[str, str] | None = None) -> CloudConfig:
    """Read the cloud provider from the environment first, then per-user settings."""
    env = environ if environ is not None else os.environ
    settings_base = ""
    settings_model = ""
    settings_key = ""
    reader = _settings_reader
    if reader is not None:
        try:
            base, model, key = reader(env)
            settings_base, settings_model, settings_key = base or "", model or "", key or ""
        except Exception:
            # Settings are optional for the CLI and a broken settings file is already recovered
            # by the store; an import or read failure leaves env configuration alone.
            pass
    return CloudConfig(
        base_url=normalize_root(env.get(ENV_BASE_URL, settings_base)),
        model=(env.get(ENV_MODEL, settings_model) or "").strip(),
        api_key=(env.get(ENV_API_KEY, settings_key) or "").strip(),
    )


def base_url_from_sources(environ: Mapping[str, str] | None = None) -> str:
    """Registry address resolver: the configured cloud root, or empty when unconfigured."""
    return load_config(environ).base_url


def validate_config(config: CloudConfig) -> str | None:  # noqa: PLR0911 - refusal checks
    """Return a plain-language refusal, or ``None`` when the config is usable."""
    if not config.base_url:
        return "cloud AI is not configured: set a provider base URL in Settings"
    try:
        parts = urlsplit(config.base_url)
    except ValueError:
        return "cloud AI base URL is not a valid URL"
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return "cloud AI base URL must use HTTPS (https://...)"
    if parts.scheme != "https" and not is_loopback(config.base_url):
        return "cloud AI base URL must use HTTPS unless it is a loopback address"
    if not config.model:
        return "cloud AI is not configured: set a model id in Settings"
    if not config.api_key:
        return "cloud AI is not configured: enter an API key in Settings"
    return None


def preflight(
    base_url: str | None = None,
    *,
    config: CloudConfig | None = None,
    transport: Transport | None = None,
    timeout: float = 60.0,
    environ: Mapping[str, str] | None = None,
) -> Preflight:
    """Probe the configured cloud provider; never raises and never echoes the key."""
    cfg = config if config is not None else load_config(environ)
    if base_url:
        cfg = replace(cfg, base_url=normalize_root(base_url))
    refusal = validate_config(cfg)
    if refusal is not None:
        return Preflight(
            available=False,
            base_url=cfg.base_url,
            models=(),
            reason=refusal,
            guidance=_GUIDANCE,
        )
    channel = (
        transport
        if transport is not None
        else HttpTransport(headers={"Authorization": f"Bearer {cfg.api_key}"})
    )
    report = openai_compatible.preflight(cfg.base_url, transport=channel, timeout=timeout)
    if not report.available:
        return replace(report, guidance=_GUIDANCE)
    configured = tuple(model for model in report.models if model.model_id == cfg.model)
    if not configured:
        return Preflight(
            available=False,
            base_url=cfg.base_url,
            models=(),
            reason=f"{cfg.base_url}: configured model {cfg.model!r} is not listed",
            guidance=_GUIDANCE,
        )
    return replace(report, models=configured, guidance=None)

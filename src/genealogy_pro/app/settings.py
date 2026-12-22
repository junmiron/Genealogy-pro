"""Per-user desktop settings and writable locations.

The installed app never writes under ``Program Files``: settings, logs, models and the managed
engine live under the per-user local application data folder, and the library defaults to a
user-visible Documents folder. Both are overridable; existing CLI and development defaults are
untouched because nothing here changes ``DEFAULT_DB_PATH`` or the ``gpro`` commands.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Final

from genealogy_pro.app import credentials

SETTINGS_SCHEMA: Final[int] = 1
APP_DIR_NAME: Final[str] = "GenealogyPro"
LIBRARY_DIR_NAME: Final[str] = "Genealogy Pro"
ENV_DESKTOP_HOME: Final[str] = "GPRO_DESKTOP_HOME"
ENV_LIBRARY_DIR: Final[str] = "GPRO_LIBRARY_DIR"
SETUP_CHOICES: Final[tuple[str, ...]] = ("local", "cloud", "skip")


def _local_app_data(environ: dict[str, str]) -> Path:
    if sys.platform == "win32":
        local = environ.get("LOCALAPPDATA")
        if local:
            return Path(local)
        profile = environ.get("USERPROFILE")
        if profile:
            return Path(profile) / "AppData" / "Local"
    home = environ.get("HOME")
    return (Path(home) if home else Path.home()) / ".local" / "share"


def _documents_dir(environ: dict[str, str]) -> Path:
    if sys.platform == "win32":
        profile = environ.get("USERPROFILE")
        if profile:
            return Path(profile) / "Documents"
    home = environ.get("HOME")
    return (Path(home) if home else Path.home()) / "Documents"


def desktop_home(environ: dict[str, str] | None = None) -> Path:
    """Where app-owned data lives: ``%LOCALAPPDATA%\\GenealogyPro`` unless overridden."""
    env = environ if environ is not None else dict(os.environ)
    override = env.get(ENV_DESKTOP_HOME)
    if override:
        return Path(override)
    return _local_app_data(env) / APP_DIR_NAME


def default_library_dir(environ: dict[str, str] | None = None) -> Path:
    """Where the database, trees, media and exports live by default."""
    env = environ if environ is not None else dict(os.environ)
    override = env.get(ENV_LIBRARY_DIR)
    if override:
        return Path(override)
    return _documents_dir(env) / LIBRARY_DIR_NAME


@dataclass(frozen=True, slots=True)
class CloudSettings:
    """Cloud provider address and model; the API key is never stored in settings."""

    base_url: str = ""
    model: str = ""


@dataclass(frozen=True, slots=True)
class LocalSettings:
    """The chosen managed model and context; empty when setup has not picked one."""

    model_id: str | None = None
    context: int | None = None


@dataclass(frozen=True, slots=True)
class Settings:
    """The desktop settings document (schema 1)."""

    setup_choice: str | None = None
    library_dir: str | None = None
    cloud: CloudSettings = field(default_factory=CloudSettings)
    local: LocalSettings = field(default_factory=LocalSettings)
    schema: int = SETTINGS_SCHEMA


def _decode(raw: object) -> Settings:
    if not isinstance(raw, dict):
        raise TypeError("settings root is not an object")
    choice = raw.get("setup_choice")
    if choice not in (*SETUP_CHOICES, None):
        choice = None
    library = raw.get("library_dir")
    cloud_value = raw.get("cloud")
    cloud_raw: dict[str, object] = cloud_value if isinstance(cloud_value, dict) else {}
    local_value = raw.get("local")
    local_raw: dict[str, object] = local_value if isinstance(local_value, dict) else {}
    cloud = CloudSettings(
        base_url=str(cloud_raw.get("base_url") or ""),
        model=str(cloud_raw.get("model") or ""),
    )
    model_id = local_raw.get("model_id")
    context = local_raw.get("context")
    local = LocalSettings(
        model_id=str(model_id) if isinstance(model_id, str) and model_id else None,
        context=context if isinstance(context, int) and not isinstance(context, bool) else None,
    )
    return Settings(
        setup_choice=choice,
        library_dir=str(library) if isinstance(library, str) and library else None,
        cloud=cloud,
        local=local,
    )


class SettingsStore:
    """Path resolution plus an atomic JSON store for the desktop app."""

    def __init__(
        self,
        home: Path | None = None,
        environ: dict[str, str] | None = None,
        *,
        protect: Callable[[str], bytes] | None = None,
        unprotect: Callable[[bytes], str | None] | None = None,
    ) -> None:
        self.environ = environ if environ is not None else dict(os.environ)
        self.home = Path(home) if home is not None else desktop_home(self.environ)
        self._protect = protect if protect is not None else credentials.protect_secret
        self._unprotect = unprotect if unprotect is not None else credentials.unprotect_secret

    @property
    def settings_path(self) -> Path:
        return self.home / "settings.json"

    @property
    def secrets_path(self) -> Path:
        return self.home / "secrets.bin"

    @property
    def logs_dir(self) -> Path:
        return self.home / "logs"

    @property
    def models_dir(self) -> Path:
        return self.home / "models"

    @property
    def runtime_dir(self) -> Path:
        return self.home / "runtime"

    @property
    def cache_dir(self) -> Path:
        return self.home / "cache"

    def ensure_dirs(self) -> None:
        for directory in (
            self.home,
            self.logs_dir,
            self.models_dir,
            self.runtime_dir,
            self.cache_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def load(self) -> Settings:
        path = self.settings_path
        if not path.is_file():
            return Settings()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return _decode(raw)
        except (OSError, ValueError, TypeError):
            # A damaged settings file must not brick the app: keep it for inspection and start
            # from defaults rather than raising on every launch.
            with contextlib.suppress(OSError):
                path.replace(path.with_suffix(".json.corrupt"))
            return Settings()

    def save(self, settings: Settings) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        document = {
            "schema": SETTINGS_SCHEMA,
            "setup_choice": settings.setup_choice,
            "library_dir": settings.library_dir,
            "cloud": {
                "base_url": settings.cloud.base_url,
                "model": settings.cloud.model,
            },
            "local": {
                "model_id": settings.local.model_id,
                "context": settings.local.context,
            },
        }
        temp = self.settings_path.with_name(self.settings_path.name + ".tmp")
        temp.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temp.replace(self.settings_path)

    def library_dir(self, settings: Settings | None = None) -> Path:
        current = settings if settings is not None else self.load()
        if current.library_dir:
            return Path(current.library_dir)
        return default_library_dir(self.environ)

    def db_path(self, settings: Settings | None = None) -> Path:
        return self.library_dir(settings) / "genealogy.db"

    def trees_dir(self, settings: Settings | None = None) -> Path:
        return self.library_dir(settings) / "trees"

    def media_dir(self, settings: Settings | None = None) -> Path:
        return self.library_dir(settings) / "media"

    def exports_dir(self, settings: Settings | None = None) -> Path:
        return self.library_dir(settings) / "exports"

    def _write_key(self, api_key: str) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        blob = self._protect(api_key)
        temp = self.secrets_path.with_name(self.secrets_path.name + ".tmp")
        temp.write_bytes(blob)
        if sys.platform != "win32":  # pragma: no cover - POSIX branch
            temp.chmod(0o600)
        temp.replace(self.secrets_path)

    def set_api_key(self, api_key: str) -> None:
        if not api_key.strip():
            self.clear_api_key()
            return
        self._write_key(api_key.strip())

    def clear_api_key(self) -> None:
        self.secrets_path.unlink(missing_ok=True)

    def get_api_key(self) -> str | None:
        try:
            blob = self.secrets_path.read_bytes()
        except OSError:
            return None
        if not blob:
            return None
        try:
            value = self._unprotect(blob)
        except Exception:
            return None
        return value if isinstance(value, str) and value else None

    def has_api_key(self) -> bool:
        return self.get_api_key() is not None

    def public_view(self, settings: Settings | None = None) -> dict[str, object]:
        current = settings if settings is not None else self.load()
        return {
            "schema": current.schema,
            "setup_choice": current.setup_choice,
            "library_dir": str(self.library_dir(current)),
            "cloud": {
                "base_url": current.cloud.base_url,
                "model": current.cloud.model,
                "has_key": self.has_api_key(),
            },
            "local": {
                "model_id": current.local.model_id,
                "context": current.local.context,
            },
        }

    def set_setup_choice(self, choice: str | None) -> Settings:
        if choice is not None and choice not in SETUP_CHOICES:
            raise ValueError(f"unknown setup choice {choice!r}; choose one of: local, cloud, skip")
        settings = replace(self.load(), setup_choice=choice)
        self.save(settings)
        return settings

    def set_library_dir(self, path: str | Path | None) -> Settings:
        value = str(Path(path)) if path is not None else None
        settings = replace(self.load(), library_dir=value)
        self.save(settings)
        return settings

    def set_cloud(self, base_url: str, model: str, api_key: str | None = None) -> Settings:
        normalized = base_url.strip().rstrip("/")
        if normalized.endswith("/v1"):
            normalized = normalized[: -len("/v1")]
        settings = replace(
            self.load(),
            cloud=CloudSettings(base_url=normalized, model=model.strip()),
        )
        self.save(settings)
        if api_key is not None:
            self.set_api_key(api_key)
        return settings

    def set_local(self, model_id: str | None, context: int | None) -> Settings:
        settings = replace(self.load(), local=LocalSettings(model_id=model_id, context=context))
        self.save(settings)
        return settings


def _cloud_settings_reader(environ: Mapping[str, str]) -> tuple[str, str, str]:
    """Supply ``ai.cloud`` with the per-user cloud settings without importing app from ai."""
    merged = {**os.environ, **dict(environ)}
    store = SettingsStore(environ=merged)
    current = store.load()
    return current.cloud.base_url, current.cloud.model, store.get_api_key() or ""


def desktop_backend_name(
    *,
    store: SettingsStore | None = None,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Active backend for the desktop app: env override, saved setup choice, else the default.

    ``gpro serve`` and the CLI keep the existing default because they do not call this; only the
    desktop entry point resolves its backend through per-user settings.
    """
    from genealogy_pro.ai.backends import (  # noqa: PLC0415 - settings/ai import cycle
        DEFAULT_BACKEND,
        ENV_BACKEND,
    )

    env = environ if environ is not None else os.environ
    override = env.get(ENV_BACKEND)
    if override and override.strip():
        return override.strip().lower()
    current = store if store is not None else SettingsStore(environ=dict(env))
    choice = current.load().setup_choice
    if choice in ("local", "cloud"):
        return choice
    return DEFAULT_BACKEND


def install_ai_bridges() -> None:
    """Register the settings-backed cloud reader with the provider-neutral AI layer."""
    from genealogy_pro.ai import cloud  # noqa: PLC0415 - settings/ai import cycle

    cloud.set_settings_reader(_cloud_settings_reader)


install_ai_bridges()

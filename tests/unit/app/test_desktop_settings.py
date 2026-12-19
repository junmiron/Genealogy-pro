"""Per-user desktop settings: writable locations, atomic store, corrupt-file recovery."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from genealogy_pro.app.settings import (
    ENV_DESKTOP_HOME,
    ENV_LIBRARY_DIR,
    SettingsStore,
    default_library_dir,
    desktop_home,
)


def _fake_protect(secret: str) -> bytes:
    return b"enc:" + secret.encode("utf-8")[::-1]


def _fake_unprotect(blob: bytes) -> str | None:
    if not blob.startswith(b"enc:"):
        return None
    return blob[4:][::-1].decode("utf-8")


def test_desktop_home_and_library_respect_env_and_never_use_program_files(tmp_path: Path) -> None:
    env = {ENV_DESKTOP_HOME: str(tmp_path / "home"), ENV_LIBRARY_DIR: str(tmp_path / "lib")}
    home = desktop_home(env)
    library = default_library_dir(env)
    assert home == tmp_path / "home"
    assert library == tmp_path / "lib"
    assert "program files" not in str(home).lower()
    assert "program files" not in str(library).lower()


def test_default_locations_follow_platform_folders(tmp_path: Path) -> None:
    env = {
        "LOCALAPPDATA": str(tmp_path / "local"),
        "USERPROFILE": str(tmp_path / "profile"),
        "HOME": str(tmp_path / "home"),
    }
    home = desktop_home(env)
    library = default_library_dir(env)
    if sys.platform == "win32":
        assert home == tmp_path / "local" / "GenealogyPro"
        assert library == tmp_path / "profile" / "Documents" / "Genealogy Pro"
    else:
        assert home == tmp_path / "home" / ".local" / "share" / "GenealogyPro"
        assert library == tmp_path / "home" / "Documents" / "Genealogy Pro"
    assert "program files" not in str(home).lower()


def test_first_launch_creates_folders_and_uses_default_library(tmp_path: Path) -> None:
    store = SettingsStore(home=tmp_path / "home", environ={"HOME": str(tmp_path / "user")})
    store.ensure_dirs()
    for folder in (
        store.home,
        store.logs_dir,
        store.models_dir,
        store.runtime_dir,
        store.cache_dir,
    ):
        assert folder.is_dir()
    settings = store.load()
    assert settings.setup_choice is None
    assert (
        store.db_path(settings)
        == tmp_path / "user" / "Documents" / "Genealogy Pro" / "genealogy.db"
    )


def test_library_change_persists(tmp_path: Path) -> None:
    store = SettingsStore(home=tmp_path / "home")
    store.set_library_dir(tmp_path / "elsewhere")
    reloaded = SettingsStore(home=tmp_path / "home")
    assert reloaded.library_dir() == tmp_path / "elsewhere"
    assert reloaded.db_path() == tmp_path / "elsewhere" / "genealogy.db"


def test_malformed_settings_file_recovers_to_defaults(tmp_path: Path) -> None:
    store = SettingsStore(home=tmp_path / "home")
    store.home.mkdir(parents=True)
    store.settings_path.write_text("{not json", encoding="utf-8")
    loaded = store.load()
    assert loaded.setup_choice is None
    assert store.settings_path.with_suffix(".json.corrupt").is_file()


def test_unknown_setup_choice_is_refused(tmp_path: Path) -> None:
    store = SettingsStore(home=tmp_path / "home")
    with pytest.raises(ValueError):
        store.set_setup_choice("cloudish")
    store.set_setup_choice("skip")
    assert store.load().setup_choice == "skip"


def test_cloud_key_is_protected_and_only_has_key_is_exposed(tmp_path: Path) -> None:
    store = SettingsStore(home=tmp_path / "home", protect=_fake_protect, unprotect=_fake_unprotect)
    store.set_cloud("https://api.example.test/v1", "model-a", "sk-very-secret")
    view = store.public_view()
    assert view["cloud"] == {
        "base_url": "https://api.example.test",
        "model": "model-a",
        "has_key": True,
    }
    assert "sk-very-secret" not in json.dumps(view)
    for path in (store.settings_path, store.secrets_path):
        assert b"sk-very-secret" not in path.read_bytes()
    assert store.get_api_key() == "sk-very-secret"
    store.clear_api_key()
    assert store.public_view()["cloud"]["has_key"] is False


def test_corrupt_secret_blob_is_reported_missing(tmp_path: Path) -> None:
    store = SettingsStore(home=tmp_path / "home", unprotect=_fake_unprotect)
    store.home.mkdir(parents=True)
    store.secrets_path.write_bytes(b"garbage")
    assert store.get_api_key() is None
    assert store.public_view()["cloud"]["has_key"] is False


def test_cli_default_db_path_is_unchanged() -> None:
    from genealogy_pro.app.cli import DEFAULT_DB_PATH  # noqa: PLC0415 - import side effect

    assert DEFAULT_DB_PATH == "data/genealogy.db"

"""`gpro serve` wires the app shell to the CLI (Task 1.12; SPEC §8).

The real server is never started here: `handle_serve` takes its runner as a parameter, so the test
asserts what the command *would* launch. That is the behaviour that matters — a workspace that
binds a port it was not asked for, or starts against a database it could not open, is the failure a
researcher would actually notice.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from genealogy_pro.app import serve_commands
from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK
from genealogy_pro.app.serve_commands import handle_serve
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


class Runner:
    """Records what the handler tried to launch instead of launching it."""

    def __init__(self) -> None:
        self.apps: list[FastAPI] = []
        self.kwargs: list[dict[str, object]] = []

    def __call__(self, app: FastAPI, **kwargs: object) -> None:
        self.apps.append(app)
        self.kwargs.append(kwargs)

    @property
    def launched(self) -> dict[str, object]:
        assert self.kwargs, "serve never reached the server"
        return dict(self.kwargs[0])


def serve_args(
    db: Path,
    *,
    web_dir: Path | None = None,
    reload: bool = False,
    port: int = 8765,
) -> argparse.Namespace:
    return argparse.Namespace(
        db=str(db),
        host="127.0.0.1",
        port=port,
        reload=reload,
        web_dir=str(web_dir if web_dir is not None else Path("web/dist")),
    )


def tables_in(db: Path) -> set[str]:
    with connect(db) as conn:
        return {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }


def test_serve_starts_on_the_address_and_port_asked_for(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "genealogy.db"
    runner = Runner()

    assert handle_serve(serve_args(db), run=runner) == EXIT_OK

    launched = runner.launched
    assert launched["host"] == "127.0.0.1"
    assert launched["port"] == 8765
    assert launched["reload"] is False
    out = capsys.readouterr().out
    assert "http://127.0.0.1:8765" in out
    assert str(db) in out


def test_serve_migrates_a_database_it_is_handed_empty(tmp_path: Path) -> None:
    db = tmp_path / "fresh.db"
    handle_serve(serve_args(db), run=Runner())

    # The app opened the file, so the queue is there: the CLI and the API cannot end up reading
    # different schemas, which is the same failure mode backup/restore guards against.
    assert "proposed_evidence" in tables_in(db)


def test_serve_says_the_ui_is_missing_rather_than_failing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "genealogy.db"
    handle_serve(serve_args(db, web_dir=tmp_path / "never-built"), run=Runner())

    err = capsys.readouterr().err.lower()
    assert "no built interface" in err
    assert "api is served alone" in err


def test_serve_mounts_a_built_spa_on_the_same_app(tmp_path: Path) -> None:
    db = tmp_path / "genealogy.db"
    init_database(db)
    web = tmp_path / "dist"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>workspace</title>", encoding="utf-8")

    runner = Runner()
    handle_serve(serve_args(db, web_dir=web), run=runner)

    client = TestClient(runner.apps[0])
    # One process, both surfaces: the API and the workspace are the same app.
    assert client.get("/api/health").status_code == 200
    assert "workspace" in client.get("/").text


def test_serve_reports_a_database_it_cannot_open(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A directory where a database file should be: the engine refuses and no port is bound.
    blocked = tmp_path / "genealogy.db"
    blocked.mkdir()
    runner = Runner()

    assert handle_serve(serve_args(blocked), run=runner) == EXIT_FAILURE
    assert runner.apps == []
    assert "serve" in capsys.readouterr().err


def test_reload_flag_is_passed_through(tmp_path: Path) -> None:
    db = tmp_path / "genealogy.db"
    runner = Runner()
    handle_serve(serve_args(db, reload=True), run=runner)
    assert runner.launched["reload"] is True


def test_ctrl_c_stops_the_workspace_without_an_error_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Closing the workspace by hand is a normal end, not a failure."""

    def runner(_app: FastAPI, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    db = tmp_path / "genealogy.db"
    assert handle_serve(serve_args(db), run=runner) == EXIT_OK
    assert "workspace stopped" in capsys.readouterr().out


def test_the_default_runner_is_uvicorn_with_the_app_and_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one line nobody tests by default is the line that actually opens the port."""
    calls: list[tuple[FastAPI, dict[str, object]]] = []

    def fake_run(app: FastAPI, **kwargs: object) -> None:
        calls.append((app, kwargs))

    monkeypatch.setattr(serve_commands.uvicorn, "run", fake_run)
    db = tmp_path / "genealogy.db"
    assert handle_serve(serve_args(db, port=9000)) == EXIT_OK

    app, kwargs = calls[0]
    assert kwargs == {"host": "127.0.0.1", "port": 9000, "reload": False}
    assert app is not None

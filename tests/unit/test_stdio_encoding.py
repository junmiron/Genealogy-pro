"""Task 0.1b — the CLI must print accented genealogical data correctly on Windows.

Windows consoles default to a legacy codepage (cp1252 here), which raises ``UnicodeEncodeError`` or
prints mojibake for exactly the characters this project lives on: Muñoz, Wójcik, Lefèvre, ñ, ç.
"""

from __future__ import annotations

import io
import sys

import pytest

from genealogy_pro.app.cli import ensure_stream_utf8, main


class ReconfigurableStream(io.StringIO):
    """A stream supporting ``reconfigure``, like CPython's real text streams."""

    def __init__(self) -> None:
        super().__init__()
        self.requested_encoding: str | None = None

    def reconfigure(self, *, encoding: str) -> None:
        self.requested_encoding = encoding


class LegacyStream(io.StringIO):
    """A stream with no ``reconfigure`` — a replaced or captured stdout."""


def test_reconfigurable_stream_is_switched_to_utf8() -> None:
    stream = ReconfigurableStream()

    assert ensure_stream_utf8(stream) is True
    assert stream.requested_encoding == "utf-8"


def test_streams_without_reconfigure_are_left_alone() -> None:
    assert ensure_stream_utf8(LegacyStream()) is False


def test_main_configures_both_console_streams_before_dispatch(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out, err = ReconfigurableStream(), ReconfigurableStream()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)

    # `ai preflight` is still a stub (Task 1.9): no real work happens, but stdio must already be
    # UTF-8 before dispatch. `db init` used to be the example here and now writes a database.
    assert main(["ai", "preflight"]) == 3

    assert (out.requested_encoding, err.requested_encoding) == ("utf-8", "utf-8")
    assert "not implemented" in err.getvalue().lower()


# An end-to-end check (subprocess on a cp1252 console printing "Muñoz") belongs with the first
# command that prints genealogical data; see the Task 1.7 acceptance criteria in todo.md.

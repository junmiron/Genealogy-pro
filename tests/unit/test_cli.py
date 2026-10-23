"""Task 0.1 — the `gpro` command-line entry point exists and dispatches predictably.

The CLI is stdlib `argparse` on purpose: M0 has no runtime dependencies (SPEC.md §3 AD-5), and every
later milestone adds a subcommand here rather than inventing a second entry point.
"""

from pathlib import Path

import pytest

from genealogy_pro import __version__
from genealogy_pro.app.cli import (
    EXIT_NOT_IMPLEMENTED,
    EXIT_USAGE_ERROR,
    build_parser,
    double_declared_commands,
    main,
    unrouted_commands,
)


def test_help_lists_the_planned_command_groups(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])

    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    for group in ("db", "ai", "gedcom", "serve"):
        assert group in out, f"`{group}` missing from `gpro --help`"


def test_version_flag_prints_the_package_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])

    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_db_init_arguments_parse_into_namespaced_flags() -> None:
    args = build_parser().parse_args(["db", "init", "--db", "/tmp/genealogy.db"])

    assert args.command == "db"
    assert args.action == "init"
    assert Path(args.db) == Path("/tmp/genealogy.db")


def test_unknown_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["teleport"])

    assert exit_info.value.code == EXIT_USAGE_ERROR


@pytest.mark.parametrize("argv", [["serve"], ["ai", "preflight"], ["gedcom", "inspect", "x.ged"]])
def test_commands_without_an_implementation_yet_say_so_clearly(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """A stub must fail loudly rather than pretend to work.

    As milestones land, each command is removed from the stub registry and this test stops
    covering it — so the list can only shrink, never silently rot.
    """
    assert main(argv) == EXIT_NOT_IMPLEMENTED

    err = capsys.readouterr().err.lower()
    assert "not implemented" in err


def test_every_promised_command_is_implemented_or_a_declared_stub() -> None:
    """The registry stays honest as milestones land.

    Every promised operation must be either implemented or an explicit stub, and never both — so a
    command can never dispatch to nothing, and a finished command cannot stay marked as a stub.
    """
    assert unrouted_commands() == set()
    assert double_declared_commands() == set()

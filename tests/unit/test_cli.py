"""Task 0.1 — the `gpro` command-line entry point exists and dispatches predictably.

The CLI is stdlib `argparse` on purpose: M0 has no runtime dependencies (SPEC.md §3 AD-5), and every
later milestone adds a subcommand here rather than inventing a second entry point.
"""

import argparse
from pathlib import Path

import pytest

from genealogy_pro import __version__
from genealogy_pro.app.cli import (
    EXIT_NOT_IMPLEMENTED,
    EXIT_OK,
    EXIT_USAGE_ERROR,
    HANDLERS,
    STUBS,
    build_parser,
    command_path,
    double_declared_commands,
    main,
    unrouted_commands,
)


def test_help_lists_the_planned_command_groups(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])

    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    for group in ("db", "ai", "capture", "gedcom", "serve"):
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


def test_no_command_is_left_a_stub_now_that_m1_is_closed() -> None:
    """Every SPEC §8 verb dispatches to a handler.

    The stub registry stays as machinery (a command can be declared before it is built), but an
    empty one is the assertion: a parser entry with no handler is a claim about the product that
    is not true, and this test is what catches that.
    """
    assert STUBS == {}
    assert unrouted_commands() == set()


def test_every_promised_command_is_implemented_or_a_declared_stub() -> None:
    """The registry stays honest as milestones land.

    Every promised operation must be either implemented or an explicit stub, and never both — so a
    command can never dispatch to nothing, and a finished command cannot stay marked as a stub.
    """
    assert unrouted_commands() == set()
    assert double_declared_commands() == set()


def test_a_command_the_parser_accepts_but_nobody_implements_exits_three(tmp_path: Path) -> None:
    """The dispatcher's two guards are the reason a stub can never look like working software.

    A parser entry without a handler must never fall through to a silent success: it either exits
    `3` naming the milestone that will build it (a declared stub) or exits `2` as a usage error
    (a command nobody ever wired). Both are loud; neither prints a tree. This is the mechanism
    SPEC §8 relies on when later milestones declare commands before building them.
    """
    person = "PER-00000000-0000-7000-8000-000000000000"
    declared = ("tree",)
    handler = HANDLERS.pop(declared)
    try:
        STUBS[declared] = "Task 2.1"
        assert main(["tree", person]) == EXIT_NOT_IMPLEMENTED

        STUBS.clear()
        with pytest.raises(SystemExit) as exit_info:
            main(["tree", person])
        assert exit_info.value.code == EXIT_USAGE_ERROR
    finally:
        HANDLERS[declared] = handler
        STUBS.clear()


def test_a_namespace_with_no_command_group_has_no_command_path() -> None:
    """`gpro` with no arguments parses to a namespace whose group is None. Treating that as a
    command would send the dispatcher looking for a handler named `None`."""

    assert command_path(argparse.Namespace()) is None
    assert command_path(argparse.Namespace(command=None)) is None


def test_gpro_with_no_arguments_prints_help_and_exits_cleanly(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A bare `gpro` is not an error: it is the researcher typing the wrong thing, and the honest
    answer is the help text, not a stack trace or a non-zero code."""
    assert main([]) == EXIT_OK

    out = capsys.readouterr().out
    assert "usage:" in out

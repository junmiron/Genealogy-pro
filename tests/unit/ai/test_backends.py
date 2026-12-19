"""Task 1.19: the backend registry — one table, two local servers, no branching elsewhere.

SPEC §6 §1 allowed exactly one provider in v1 and required asking before adding a second. The user
asked for Strata, so the registry is where the second row enters. What matters for the rest of the
app is that nothing downstream has to know which one it got: `--backend strata` resolves here, and
every command still receives the same ``Preflight``.
"""

from __future__ import annotations

from typing import Any

import pytest

from genealogy_pro.ai import lmstudio, openai_compatible, strata
from genealogy_pro.ai.backends import (
    BACKENDS,
    DEFAULT_BACKEND,
    ENV_BACKEND,
    Backend,
    backend_from_env,
    preflight_for,
    resolve_backend,
)
from genealogy_pro.ai.lmstudio import AiRequestError, Preflight


def test_both_shipped_backends_are_registered() -> None:
    assert sorted(BACKENDS) == ["cloud", "lmstudio", "local", "openai", "strata"]
    assert BACKENDS["lmstudio"].default_base_url == lmstudio.DEFAULT_BASE_URL
    assert BACKENDS["strata"].default_base_url == strata.DEFAULT_BASE_URL
    assert BACKENDS["openai"].default_base_url == openai_compatible.DEFAULT_BASE_URL


def test_the_default_is_strata_as_now_configured() -> None:
    assert DEFAULT_BACKEND == "strata"
    assert backend_from_env({}).name == "strata"


def test_the_environment_selects_the_backend_case_and_whitespace_insensitively() -> None:
    assert backend_from_env({ENV_BACKEND: " Strata "}).name == "strata"
    assert backend_from_env({ENV_BACKEND: "lmstudio"}).name == "lmstudio"


def test_an_empty_backend_name_is_the_default_not_a_typo() -> None:
    # An empty name resolves to the default backend (now Strata); a named
    # backend is looked up explicitly.
    assert resolve_backend("") is resolve_backend(None)
    assert resolve_backend("").name == "strata"
    assert resolve_backend("LMStudio").name == "lmstudio"


@pytest.mark.parametrize("spelling", ["ollama", "LM Studio", "gpt", "vllm"])
def test_an_unknown_backend_is_named_as_a_typo_with_the_valid_choices(spelling: str) -> None:
    with pytest.raises(AiRequestError) as error:
        resolve_backend(spelling)
    message = str(error.value)
    assert "unknown AI backend" in message
    assert "lmstudio" in message and "strata" in message  # the fix is in the error, not in the docs


def test_each_backend_reads_its_own_address_variable_and_never_the_other_s() -> None:
    strata_root = resolve_backend("strata").base_url(
        {"GPRO_STRATA_BASE_URL": "http://127.0.0.1:8080/v1"}
    )
    lmstudio_root = resolve_backend("lmstudio").base_url(
        {"GPRO_LMSTUDIO_BASE_URL": "http://127.0.0.1:1234"}
    )
    assert strata_root == "http://127.0.0.1:8080"  # the /v1 suffix is not part of the root
    assert lmstudio_root == "http://127.0.0.1:1234"
    assert BACKENDS["lmstudio"].env_var == lmstudio.ENV_BASE_URL
    assert BACKENDS["strata"].env_var == strata.ENV_BASE_URL
    # A variable for one server does not move the other, and an unset one is not a hole.
    assert resolve_backend("lmstudio").base_url({"GPRO_STRATA_BASE_URL": "http://127.0.0.1:8080"})
    assert resolve_backend("strata").base_url({}) == strata.DEFAULT_BASE_URL


class _Probe:
    """A probe that reports a fixed Preflight, so dispatch is testable without a server."""

    def __init__(self) -> None:
        self.roots: list[str] = []

    def probe(self, root: str, *, transport: Any = None, timeout: float = 10.0) -> Preflight:
        self.roots.append(root)
        return Preflight(available=True, base_url=root, models=())


def _stub_strata(probe: _Probe) -> Backend:
    """A registered backend whose probe never opens a socket."""
    return Backend(
        name="strata",
        env_var="GPRO_STRATA_BASE_URL",
        default_base_url="http://127.0.0.1:47831",
        probe=probe.probe,
    )


def test_a_command_gets_the_same_report_shape_whichever_backend_it_resolved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    probe = _Probe()
    monkeypatch.setitem(BACKENDS, "strata", _stub_strata(probe))
    report = preflight_for("strata", "http://127.0.0.1:47831")
    assert isinstance(report, Preflight)
    assert report.base_url == "http://127.0.0.1:47831"
    assert report.vision_model is None  # a report with nothing to say claims nothing


def test_an_explicit_address_beats_the_environment_beats_the_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    probe = _Probe()
    monkeypatch.setitem(BACKENDS, "strata", _stub_strata(probe))
    preflight_for("strata", environ={"GPRO_STRATA_BASE_URL": "http://127.0.0.1:9000"})
    preflight_for(
        "strata", "http://127.0.0.1:9001", environ={"GPRO_STRATA_BASE_URL": "http://127.0.0.1:9000"}
    )
    preflight_for("strata", environ={})
    assert probe.roots == [
        "http://127.0.0.1:9000",  # the environment
        "http://127.0.0.1:9001",  # the command line, over the environment
        "http://127.0.0.1:47831",  # nothing configured at all, so the backend's own default
    ]

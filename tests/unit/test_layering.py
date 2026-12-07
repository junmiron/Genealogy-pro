"""The layer boundaries are code, not intention (SPEC §12, openspec/config.yaml 'Cycles: none').

`evidence/` is the reasoning core: a conclusion is reproducible only if the same rows always
produce the same score. That stops being true the moment the scoring code can reach a model,
a connector or a request handler, because then a score depends on something outside the
database. A comment in openspec/config.yaml says the boundary is "enforced"; a comment is not an
enforcement. These tests are the enforcement, using only the standard library so the gate
needs no extra dependency and no network.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Final

SRC_ROOT: Final[Path] = Path(__file__).resolve().parents[2] / "src" / "genealogy_pro"

#: SPEC §12 names these explicitly: the reasoning core may not reach the model, the
#: connectors, or the shell that serves them.
FORBIDDEN_FOR_EVIDENCE = frozenset({"ai", "providers", "app", "capture", "review"})

#: M5 fan-analysis: associates are derived from existing data, not from models or connectors.
FORBIDDEN_FOR_FAN = frozenset({"ai", "providers", "app", "capture", "review"})

#: M5 migration-analysis: corridor reconstruction from existing data, not from models.
FORBIDDEN_FOR_MIGRATION = frozenset({"ai", "providers", "app", "capture", "review"})

#: M5 mcp: read-only server, no writes, no model calls.
FORBIDDEN_FOR_MCP = frozenset({"ai", "providers", "app", "capture", "review", "fan", "migration"})

#: M5 mcp: read-only server, no writes, no model calls.
FORBIDDEN_FOR_MCP = frozenset({"ai", "providers", "app", "capture", "review", "fan", "migration"})

#: The domain layer is pure value objects and invariants. Anything it imports from below
#: would make a "what is a date" answer depend on a database or a web request.
FORBIDDEN_FOR_DOMAIN = frozenset(
    {"ai", "app", "capture", "evidence", "gedcom", "normalization", "packs", "review", "storage"}
)


def _imported_modules(source: Path) -> Iterator[str]:
    """Every module a file names, including `import a.b.c` and `from a.b import c`."""
    tree = ast.parse(source.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


def _internal_layers(source: Path) -> Iterator[str]:
    """The sibling packages a file reaches into, one level below `genealogy_pro`."""
    for module in _imported_modules(source):
        parts = module.split(".")
        if parts[0] == "genealogy_pro" and len(parts) > 1:
            yield parts[1]


def _sources(package: str) -> list[Path]:
    """The package's own modules, refusing to return an empty list.

    `docs/gedcom-domain-mapping.md` records the lesson: a boundary check pointed at a
    directory that does not exist passes forever and proves nothing.
    """
    found = sorted((SRC_ROOT / package).glob("*.py"))
    assert found, f"no modules found under {SRC_ROOT / package} — the scan is checking nothing"
    return found


def test_the_evidence_engine_reaches_no_model_no_connector_no_shell() -> None:
    offenders = []
    for source in _sources("evidence"):
        for layer in _internal_layers(source):
            if layer in FORBIDDEN_FOR_EVIDENCE:
                offenders.append(f"evidence/{source.name} imports {layer}")

    assert not offenders, (
        "a score computed by evidence/ must be reproducible from the rows alone; "
        f"these imports break that: {', '.join(offenders)}"
    )


def test_the_fan_layer_reaches_no_model_no_connector_no_shell() -> None:
    offenders = []
    for source in _sources("fan"):
        for layer in _internal_layers(source):
            if layer in FORBIDDEN_FOR_FAN:
                offenders.append(f"fan/{source.name} imports {layer}")

    assert not offenders, (
        "associates derived from existing data must not reach a model or connector; "
        f"these imports break that: {', '.join(offenders)}"
    )


def test_the_migration_layer_reaches_no_model_no_connector_no_shell() -> None:
    offenders = []
    for source in _sources("migration"):
        for layer in _internal_layers(source):
            if layer in FORBIDDEN_FOR_MIGRATION:
                offenders.append(f"migration/{source.name} imports {layer}")

    assert not offenders, (
        "migration analysis from existing data must not reach a model or connector; "
        f"these imports break that: {', '.join(offenders)}"
    )


def test_the_mcp_layer_is_read_only() -> None:
    offenders = []
    for source in _sources("mcp"):
        for layer in _internal_layers(source):
            if layer in FORBIDDEN_FOR_MCP:
                offenders.append(f"mcp/{source.name} imports {layer}")

    assert not offenders, (
        "mcp server is read-only and must not reach models, connectors, or analysis; "
        f"these imports break that: {', '.join(offenders)}"
    )


def test_the_domain_layer_imports_nothing_that_can_change_its_answers() -> None:
    offenders = []
    for source in _sources("domain"):
        for layer in _internal_layers(source):
            if layer in FORBIDDEN_FOR_DOMAIN:
                offenders.append(f"domain/{source.name} imports {layer}")

    assert not offenders, f"the pure core reached outward: {', '.join(offenders)}"


def test_the_package_has_no_import_cycles() -> None:
    """openspec/config.yaml states 'Cycles: none' — a cycle makes that sentence unfalsifiable.

    A cycle between the reasoning core and the shell means a test of one quietly runs the
    other, and the boundary above stops meaning anything.
    """
    graph: dict[str, set[str]] = defaultdict(set)
    for source in SRC_ROOT.rglob("*.py"):
        if source.name == "__init__.py" or "__pycache__" in source.parts:
            continue
        layer = source.relative_to(SRC_ROOT).parts[0]
        graph[layer]  # every package is a node, even one that imports nothing
        for neighbour in _internal_layers(source):
            if neighbour != layer:
                graph[layer].add(neighbour)

    # Colours, not a visited set: a node already walked somewhere else can still be part of
    # a cycle reached from here, so only the nodes on the current path count as "back edges".
    on_path: set[str] = set()
    done: set[str] = set()

    def walk(layer: str) -> None:
        if layer in done:
            return
        on_path.add(layer)
        for neighbour in sorted(graph[layer]):
            if neighbour in on_path:
                raise AssertionError(
                    f"genealogy_pro.{layer} imports genealogy_pro.{neighbour}, "
                    "which leads back to the importer: the layers must form a tree"
                )
            walk(neighbour)
        on_path.discard(layer)
        done.add(layer)

    for layer in sorted(graph):
        walk(layer)


def test_evidence_is_only_eaten_by_the_layers_above_it() -> None:
    """Every package that imports `evidence` must be a layer that legitimately uses it.

    The list is explicit on purpose: adding a consumer of the reasoning core is a design
    decision someone should have to write down, not an import someone notices in a diff.
    """
    consumers = {
        source.relative_to(SRC_ROOT).parts[0]
        for source in SRC_ROOT.rglob("*.py")
        if source.name != "__init__.py"
        and source.parts[-2] != "evidence"
        and "evidence" in set(_internal_layers(source))
    }

    #: `reports` joins the list because a report is a rendering of the chain the core already
    # computed: it imports `evidence.chain` for the verdict and the legs, and computes no score of
    # its own (ADR-019). A report that scored independently would be a second reasoning core.
    allowed = {"app", "capture", "gedcom", "review", "reports"}
    assert consumers, "evidence/ is read by nobody, which means it is dead code"
    unexpected = sorted(consumers - allowed)
    assert not unexpected, f"unexpected consumers of the reasoning core: {unexpected}"

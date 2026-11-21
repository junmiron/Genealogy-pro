"""Unit tests for multi-tree WorkspaceCatalog."""

from pathlib import Path

import pytest

from genealogy_pro.storage.workspace import (
    DEFAULT_TREE_ID,
    DEFAULT_TREE_NAME,
    WorkspaceCatalog,
    WorkspaceError,
)


def test_workspace_initialization_creates_default_tree(tmp_path: Path) -> None:
    catalog = WorkspaceCatalog(root_dir=tmp_path / "trees")
    trees = catalog.list_trees()
    assert len(trees) == 1
    assert trees[0].id == DEFAULT_TREE_ID
    assert trees[0].name == DEFAULT_TREE_NAME
    assert trees[0].is_active is True

    active = catalog.get_active_tree()
    assert active.id == DEFAULT_TREE_ID


def test_workspace_create_and_switch_tree(tmp_path: Path) -> None:
    catalog = WorkspaceCatalog(root_dir=tmp_path / "trees")

    new_tree = catalog.create_tree(
        tree_id="miron-family",
        name="Familia Mirón",
        description="Línea de Chaco y Galicia",
        active_pack="es-ES.galicia",
    )
    assert new_tree.id == "miron-family"
    assert new_tree.name == "Familia Mirón"
    assert Path(new_tree.db_path).exists()
    assert Path(new_tree.media_dir).exists()

    trees = catalog.list_trees()
    assert len(trees) == 2

    # Switch to new tree
    switched = catalog.set_active_tree("miron-family")
    assert switched.id == "miron-family"
    assert switched.is_active is True

    active = catalog.get_active_tree()
    assert active.id == "miron-family"


def test_workspace_rejects_duplicate_or_invalid_tree_id(tmp_path: Path) -> None:
    catalog = WorkspaceCatalog(root_dir=tmp_path / "trees")
    catalog.create_tree("tree-one", "Tree One")

    with pytest.raises(WorkspaceError, match="already exists"):
        catalog.create_tree("tree-one", "Duplicate")

    with pytest.raises(WorkspaceError, match="Invalid tree ID"):
        catalog.create_tree("INVALID/SLUG!", "Bad ID")


def test_workspace_delete_tree(tmp_path: Path) -> None:
    catalog = WorkspaceCatalog(root_dir=tmp_path / "trees")
    catalog.create_tree("tree-two", "Tree Two")
    assert len(catalog.list_trees()) == 2

    deleted = catalog.delete_tree("tree-two")
    assert deleted is True
    assert len(catalog.list_trees()) == 1

    # Cannot delete last tree
    with pytest.raises(WorkspaceError, match="Cannot delete the only remaining tree"):
        catalog.delete_tree(DEFAULT_TREE_ID)

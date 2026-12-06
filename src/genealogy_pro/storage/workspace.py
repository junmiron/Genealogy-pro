"""Multi-tree workspace management for local-first genealogy.

Manages isolated SQLite tree database packages under a workspace directory.
Each family tree has its own dedicated SQLite database and media store,
preventing cross-contamination while preserving full provenance and portability.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, cast

from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

DEFAULT_WORKSPACE_DIR: Final[Path] = Path("data/trees")
DEFAULT_TREE_ID: Final[str] = "default"
DEFAULT_TREE_NAME: Final[str] = "Default Tree"
WORKSPACE_CONFIG_FILENAME: Final[str] = "workspace.json"

_SLUG_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


class WorkspaceError(RuntimeError):
    """Raised when a workspace operation fails."""


@dataclass(frozen=True, slots=True)
class TreeMetadata:
    """Metadata for one family tree workspace."""

    id: str
    name: str
    description: str
    db_path: str
    media_dir: str
    created_at: str
    updated_at: str
    active_pack: str | None = None
    person_count: int = 0
    source_count: int = 0
    is_active: bool = False

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class WorkspaceCatalog:
    """Catalog of family trees stored in the workspace."""

    def __init__(self, root_dir: Path | str = DEFAULT_WORKSPACE_DIR) -> None:
        self.root_dir = Path(root_dir)
        self.config_path = self.root_dir / WORKSPACE_CONFIG_FILENAME
        self._ensure_workspace()

    def _ensure_workspace(self) -> None:
        """Create workspace directory and baseline config if missing."""
        self.root_dir.mkdir(parents=True, exist_ok=True)
        if not self.config_path.exists():
            default_db = Path("data/genealogy.db")
            tree_db_path = (
                default_db if default_db.exists() else (self.root_dir / DEFAULT_TREE_ID / "tree.db")
            )
            tree_media_dir = self.root_dir / DEFAULT_TREE_ID / "media"

            now = datetime.now(UTC).isoformat()
            initial_config: dict[str, object] = {
                "active_tree_id": DEFAULT_TREE_ID,
                "trees": {
                    DEFAULT_TREE_ID: {
                        "id": DEFAULT_TREE_ID,
                        "name": DEFAULT_TREE_NAME,
                        "description": "Primary family tree workspace",
                        "db_path": str(tree_db_path).replace("\\", "/"),
                        "media_dir": str(tree_media_dir).replace("\\", "/"),
                        "created_at": now,
                        "updated_at": now,
                        "active_pack": None,
                    }
                },
            }
            self._save_config(initial_config)

    def _load_config(self) -> dict[str, object]:
        try:
            return cast(
                "dict[str, object]", json.loads(self.config_path.read_text(encoding="utf-8"))
            )
        except (json.JSONDecodeError, OSError) as exc:
            msg = f"Failed to read workspace config at {self.config_path}: {exc}"
            raise WorkspaceError(msg) from exc

    def _save_config(self, config: dict[str, object]) -> None:
        self.root_dir.mkdir(parents=True, exist_ok=True)
        temp_file = self.config_path.with_suffix(".tmp")
        temp_file.write_text(json.dumps(config, indent=2), encoding="utf-8")
        temp_file.replace(self.config_path)

    @staticmethod
    def _validate_tree_id(tree_id: str) -> str:
        slug = tree_id.strip().lower()
        if not _SLUG_PATTERN.match(slug):
            msg = (
                f"Invalid tree ID '{tree_id}'. "
                "Must be 2-64 lowercase alphanumeric characters, dashes, or underscores."
            )
            raise WorkspaceError(msg)
        return slug

    def list_trees(self) -> tuple[TreeMetadata, ...]:
        """List all trees with current stats and active indicator."""
        config = self._load_config()
        active_id = config.get("active_tree_id")
        trees_dict = config.get("trees", {})
        if not isinstance(trees_dict, dict):
            trees_dict = {}
            config["trees"] = trees_dict

        # Auto-discover existing tree subdirectories with tree.db
        config_changed = False
        if self.root_dir.is_dir():
            for child in self.root_dir.iterdir():
                if child.is_dir() and child.name not in trees_dict:
                    child_db = child / "tree.db"
                    if child_db.is_file():
                        now = datetime.now(UTC).isoformat()
                        trees_dict[child.name] = {
                            "id": child.name,
                            "name": child.name.replace("-", " ").title(),
                            "description": "Auto-discovered tree package",
                            "db_path": str(child_db).replace("\\", "/"),
                            "media_dir": str(child / "media").replace("\\", "/"),
                            "created_at": now,
                            "updated_at": now,
                            "active_pack": None,
                        }
                        config_changed = True
        if config_changed:
            self._save_config(config)

        result: list[TreeMetadata] = []
        for tree_id, raw_meta in trees_dict.items():
            if not isinstance(raw_meta, dict):
                continue
            db_path = Path(str(raw_meta.get("db_path", "")))
            person_count, source_count = self._inspect_tree_counts(db_path)

            meta = TreeMetadata(
                id=tree_id,
                name=str(raw_meta.get("name", tree_id)),
                description=str(raw_meta.get("description", "")),
                db_path=str(raw_meta.get("db_path", "")),
                media_dir=str(raw_meta.get("media_dir", "")),
                created_at=str(raw_meta.get("created_at", "")),
                updated_at=str(raw_meta.get("updated_at", "")),
                active_pack=raw_meta.get("active_pack"),
                person_count=person_count,
                source_count=source_count,
                is_active=(tree_id == active_id),
            )
            result.append(meta)

        return tuple(sorted(result, key=lambda t: (not t.is_active, t.name.lower())))

    def _inspect_tree_counts(self, db_path: Path) -> tuple[int, int]:
        """Safely fetch person and source counts from a tree SQLite DB."""
        if not db_path.exists():
            return 0, 0
        try:
            conn = connect(db_path, same_thread=False)
            try:
                p_row = conn.execute(
                    "SELECT COUNT(*) as count FROM person WHERE tombstoned_at IS NULL"
                ).fetchone()
                s_row = conn.execute(
                    "SELECT COUNT(*) as count FROM source WHERE tombstoned_at IS NULL"
                ).fetchone()
                return (p_row["count"] if p_row else 0), (s_row["count"] if s_row else 0)
            finally:
                conn.close()
        except sqlite3.Error:
            return 0, 0

    def get_tree(self, tree_id: str) -> TreeMetadata | None:
        """Get metadata for a specific tree."""
        slug = self._validate_tree_id(tree_id)
        for tree in self.list_trees():
            if tree.id == slug:
                return tree
        return None

    def get_active_tree(self) -> TreeMetadata:
        """Get the currently active tree."""
        config = self._load_config()
        active_id = config.get("active_tree_id", DEFAULT_TREE_ID)
        tree = self.get_tree(str(active_id))
        if tree is not None:
            return tree
        trees = self.list_trees()
        if trees:
            return trees[0]
        return self.create_tree(DEFAULT_TREE_ID, DEFAULT_TREE_NAME)

    def set_active_tree(self, tree_id: str) -> TreeMetadata:
        """Switch the active tree."""
        slug = self._validate_tree_id(tree_id)
        config = self._load_config()
        trees = config.get("trees", {})
        if not isinstance(trees, dict) or slug not in trees:
            raise WorkspaceError(f"Tree '{slug}' does not exist.")

        raw_meta = trees[slug]
        if isinstance(raw_meta, dict):
            db_p = Path(str(raw_meta.get("db_path", "")))
            if not db_p.exists():
                db_p.parent.mkdir(parents=True, exist_ok=True)
                init_database(db_p)

        config["active_tree_id"] = slug
        self._save_config(config)
        tree = self.get_tree(slug)
        if tree is None:
            raise WorkspaceError(f"Tree '{slug}' could not be loaded after activation.")
        return tree

    def create_tree(
        self,
        tree_id: str,
        name: str,
        description: str = "",
        active_pack: str | None = None,
    ) -> TreeMetadata:
        """Create a new isolated tree workspace with initialized schema."""
        slug = self._validate_tree_id(tree_id)
        config = self._load_config()
        trees = config.setdefault("trees", {})
        if not isinstance(trees, dict):
            trees = {}
            config["trees"] = trees

        if slug in trees:
            raise WorkspaceError(f"Tree with ID '{slug}' already exists.")

        tree_dir = self.root_dir / slug
        tree_dir.mkdir(parents=True, exist_ok=True)
        db_path = tree_dir / "tree.db"
        media_dir = tree_dir / "media"
        media_dir.mkdir(parents=True, exist_ok=True)

        init_database(db_path)

        now = datetime.now(UTC).isoformat()
        tree_entry = {
            "id": slug,
            "name": name.strip() or slug,
            "description": description.strip(),
            "db_path": str(db_path).replace("\\", "/"),
            "media_dir": str(media_dir).replace("\\", "/"),
            "created_at": now,
            "updated_at": now,
            "active_pack": active_pack,
        }
        trees[slug] = tree_entry

        if len(trees) == 1:
            config["active_tree_id"] = slug

        self._save_config(config)
        return self.get_tree(slug)  # type: ignore[return-value]

    def delete_tree(self, tree_id: str, *, purge_files: bool = True) -> bool:
        """Delete a tree from catalog and optionally remove its files."""
        slug = self._validate_tree_id(tree_id)
        config = self._load_config()
        trees = config.get("trees", {})
        if not isinstance(trees, dict) or slug not in trees:
            return False

        if len(trees) <= 1:
            raise WorkspaceError("Cannot delete the only remaining tree in the workspace.")

        del trees[slug]
        if config.get("active_tree_id") == slug:
            config["active_tree_id"] = next(iter(trees.keys()))

        if purge_files:
            tree_dir = self.root_dir / slug
            if tree_dir.is_dir():
                shutil.rmtree(tree_dir, ignore_errors=True)

        self._save_config(config)
        return True

"""A pack nobody loads is a folder of YAML (SPEC §7; Task 1.8 wiring, Task 1.17 checkpoint).

The loader validated packs and the vocabularies were built to be extended by one, but no shipped
path ever chose a pack. These tests pin the choosing: which packs exist, how one is bound to a
database, what binding it changes, and what happens when the binding points at a pack that is gone.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
import yaml

from genealogy_pro.domain.dates import UnparsedDate, anchor_of
from genealogy_pro.normalization.dates import (
    DEFAULT_MONTH_VOCABULARY,
    MonthVocabulary,
    parse_date,
)
from genealogy_pro.packs.loader import PackValidationError
from genealogy_pro.packs.registry import (
    PackNotFoundError,
    load_pack_by_id,
    pack_ids,
    pack_path,
    packs_dir,
)
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.pack_binding import (
    active_pack,
    clear_active_pack,
    month_vocabulary,
    set_active_pack,
)

PACKS_ROOT = Path(__file__).resolve().parents[3] / "packs"

#: A region the project does not ship, written by the test, to prove the seam is real rather than
#: a restatement of the built-in defaults. `yanvar` is not in the shipped vocabulary.
OUT_OF_SCOPE_PACK: dict[str, object] = {
    "id": "uz",
    "languages": ["uz"],
    "record_types": [{"id": "civil_birth", "tier": 1, "expected_fields": ["name", "date"]}],
    "naming": {"surname_order": ["patronymic", "family"]},
    "months": {1: ("yanvar",)},
    "place_levels": {"keywords": {"mahalla": "hamlet"}, "abbreviations": {"mh": "hamlet"}},
    "name_variant_rules": ["b_v_swap"],
}


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    database = tmp_path / "registry.db"
    init_database(database)
    return connect(database)


@pytest.fixture
def packs_root(tmp_path: Path) -> Path:
    root = tmp_path / "packs"
    root.mkdir()
    (root / "uz").mkdir()
    (root / "uz" / "pack.yaml").write_text(yaml.safe_dump(OUT_OF_SCOPE_PACK), encoding="utf-8")
    return root


def test_the_shipped_packs_are_discovered_by_the_ids_they_declare() -> None:
    ids = pack_ids(PACKS_ROOT)
    assert set(ids) >= {"ar", "es-ES.galicia"}, f"the shipped packs must be findable, got {ids}"


def test_a_pack_id_resolves_to_its_file_whatever_separator_is_used() -> None:
    assert pack_path("es-ES.galicia", PACKS_ROOT).is_file()
    assert pack_path("es-ES/galicia", PACKS_ROOT).is_file()
    assert pack_path("es-ES.galicia", PACKS_ROOT) == pack_path("es-ES/galicia", PACKS_ROOT)


def test_an_unknown_pack_is_refused_and_says_what_exists() -> None:
    with pytest.raises(PackNotFoundError) as exc:
        load_pack_by_id("nowhere", PACKS_ROOT)
    message = str(exc.value)
    assert "nowhere" in message
    assert "es-ES.galicia" in message, "a refusal must tell the researcher what is available"


def test_a_malformed_id_never_touches_the_filesystem() -> None:
    for bad in ("", "..", "es-ES/../galicia", "pack.yaml"):
        with pytest.raises(PackNotFoundError):
            load_pack_by_id(bad, PACKS_ROOT)


def test_no_pack_means_the_shipped_defaults(conn: sqlite3.Connection) -> None:
    assert active_pack(conn) is None
    assert month_vocabulary(conn) is DEFAULT_MONTH_VOCABULARY
    assert isinstance(parse_date("12 yanvar 1884"), UnparsedDate), (
        "the shipped vocabulary does not know this spelling, so the pack must be what makes it read"
    )


def test_binding_a_pack_extends_the_vocabulary_without_replacing_it(
    conn: sqlite3.Connection, packs_root: Path
) -> None:
    pack = set_active_pack(conn, "uz", root=packs_root)
    assert pack.id == "uz"
    bound = active_pack(conn, root=packs_root)
    assert bound is not None and bound.id == "uz"

    extended = month_vocabulary(conn, root=packs_root)
    assert isinstance(extended, MonthVocabulary)
    assert extended.lookup("yanvar") == 1
    assert extended.lookup("enero") == 1, "the pack adds, it does not erase the defaults"
    assert anchor_of(parse_date("12 yanvar 1884", vocabulary=extended)).year == 1884


def test_binding_a_pack_is_bookkeeping_and_not_a_research_record(
    conn: sqlite3.Connection, packs_root: Path
) -> None:
    before = conn.execute("SELECT COUNT(*) FROM provenance_log").fetchone()[0]
    set_active_pack(conn, "uz", root=packs_root)
    after = conn.execute("SELECT COUNT(*) FROM provenance_log").fetchone()[0]
    assert before == after, (
        "choosing a region is a settings change, not a mutation of evidence (SPEC §4: "
        "`meta` is bookkeeping and carries no audit entry)"
    )
    row = conn.execute("SELECT key, value FROM meta").fetchall()
    assert [(r["key"], r["value"]) for r in row] == [("active_pack", "uz")]


def test_clearing_a_pack_falls_back_to_defaults(conn: sqlite3.Connection, packs_root: Path) -> None:
    set_active_pack(conn, "uz", root=packs_root)
    clear_active_pack(conn)
    assert active_pack(conn, root=packs_root) is None
    assert month_vocabulary(conn, root=packs_root) is DEFAULT_MONTH_VOCABULARY


def test_a_pack_bound_and_then_removed_fails_loudly(
    conn: sqlite3.Connection, packs_root: Path
) -> None:
    set_active_pack(conn, "uz", root=packs_root)
    pack_file = pack_path("uz", packs_root)
    pack_file.unlink()
    with pytest.raises(PackNotFoundError) as exc:
        month_vocabulary(conn, root=packs_root)
    assert "no pack" in str(exc.value), "silently reverting to defaults would change how dates read"


def test_a_pack_that_fails_validation_is_never_applied(
    conn: sqlite3.Connection, packs_root: Path
) -> None:
    (packs_root / "broken").mkdir()
    (packs_root / "broken" / "pack.yaml").write_text(
        yaml.safe_dump({"id": "broken", "record_types": "not a list"}), encoding="utf-8"
    )
    with pytest.raises(PackValidationError):
        set_active_pack(conn, "broken", root=packs_root)
    assert active_pack(conn, root=packs_root) is None
    listed = [pack_path(pid, packs_root) for pid in pack_ids(packs_root)]
    assert pack_path("broken", packs_root) in listed, (
        "a broken pack is still listed, so the researcher can see it is there and fix it"
    )


def test_a_missing_packs_directory_lists_nothing(tmp_path: Path) -> None:
    """`pack list` on a deployment with no packs directory says so, rather than crashing."""
    assert pack_ids(tmp_path / "no-packs-here") == ()


def test_the_packs_directory_can_come_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "site-packs"
    root.mkdir()
    monkeypatch.setenv("GPRO_PACKS_DIR", str(root))
    assert packs_dir() == root
    monkeypatch.delenv("GPRO_PACKS_DIR")
    assert packs_dir() == PACKS_ROOT, (
        "the shipped packs stay the default when nothing overrides them"
    )

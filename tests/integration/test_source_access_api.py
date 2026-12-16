"""Every source reports how it may be searched -- and an unaudited source says manual.

The method is derived, never declared: a pack source with no profile and a user-added source
both read ``manual`` with the reason, and the same fields reach the search route.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.providers.custom import CustomSourceStore
from genealogy_pro.storage.engine import connect


def test_every_unprofiled_pack_source_reports_manual(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "test.db"))

    sources = client.get("/api/research/packs/sources").json()

    assert sources
    for source in sources:
        assert source["access_method"] == "manual"
        assert source["access_reason"]


def test_a_custom_source_reports_manual(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    client = TestClient(create_app(db_path))
    conn = connect(db_path)
    try:
        CustomSourceStore(conn).add_source(
            name="Archivo Provincial de Almería",
            base_url="https://almeria.example",
            search_url_template="https://almeria.example/buscar?q={surname}",
            country="ES",
            record_types=["civil"],
            tier=1,
        )
    finally:
        conn.close()

    sources = client.get("/api/research/packs/sources").json()
    custom = next(source for source in sources if source["is_custom"])
    assert custom["access_method"] == "manual"
    assert "never been audited" in custom["access_reason"]


def test_the_search_route_carries_the_method_and_reason(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "test.db"))

    hits = client.post(
        "/api/research/search-open-registers",
        json={"surname": "Miron", "given_name": "Arnoldo", "country": "AR"},
    ).json()

    assert hits
    for hit in hits:
        assert hit["access_method"] == "manual"
        assert hit["access_reason"]

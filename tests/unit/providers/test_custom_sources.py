"""Unit tests for user-defined research sources."""

from pathlib import Path

from genealogy_pro.providers.custom import CustomSourceStore
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


def test_custom_source_crud(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_database(db_path)
    conn = connect(db_path)

    store = CustomSourceStore(conn)
    assert len(store.list_sources()) == 0

    # Add custom source
    source = store.add_source(
        name="CEMLA Buscador",
        base_url="https://cemla.com/buscador/",
        search_url_template="https://cemla.com/buscador/?apellido={surname}&nombre={given_name}",
        country="AR",
        record_types=("migration", "passenger_manifest"),
        tier=1,
        description="Centro de Estudios Migratorios Latinoamericanos",
    )

    assert source.name == "CEMLA Buscador"
    assert source.country == "AR"

    # Test search URL formatting
    formatted = source.format_search_url(given_name="Arnoldo", surname="Miron")
    assert formatted == "https://cemla.com/buscador/?apellido=Miron&nombre=Arnoldo"

    # Verify listing
    sources = store.list_sources()
    assert len(sources) == 1
    assert sources[0].id == source.id

    # Delete source
    assert store.delete_source(source.id) is True
    assert len(store.list_sources()) == 0
    conn.close()

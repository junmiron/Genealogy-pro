"""Unit tests for CountryPacksCatalog and open register packs."""

from pathlib import Path

from genealogy_pro.providers.country_packs import CountryPacksCatalog
from genealogy_pro.providers.custom import CustomSourceStore
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


def test_country_packs_load_sources() -> None:
    catalog = CountryPacksCatalog()
    sources = catalog.load_pack_sources()
    assert len(sources) >= 5

    countries = {s.country for s in sources}
    assert "AR" in countries
    assert "ES" in countries
    assert "IT" in countries
    assert "PL" in countries
    assert "US" in countries

    # Check CEMLA
    cemla = next((s for s in sources if "cemla" in s.id), None)
    assert cemla is not None
    assert cemla.country == "AR"
    assert cemla.category == "immigration"
    assert "buscador" in cemla.search_url_template

    # Check search URL formatting
    url = cemla.format_search_url(surname="Miron", given_name="Arnoldo")
    assert "apellido=Miron" in url
    assert "nombre=Arnoldo" in url

    # Check Poland (Geneteka & Szukaj w Archiwach)
    geneteka = next((s for s in sources if "geneteka" in s.id), None)
    assert geneteka is not None
    assert geneteka.country == "PL"
    assert "geneteka.genealodzy.pl" in geneteka.base_url
    pl_url = geneteka.format_search_url(surname="Lubieniecki", given_name="Vladimirus")
    assert "search_lastname=Lubieniecki" in pl_url
    assert "search_name=Vladimirus" in pl_url


def test_search_sources_with_filters(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_database(db_path)
    conn = connect(db_path)

    catalog = CountryPacksCatalog()
    custom_store = CustomSourceStore(conn)
    custom_store.add_source(
        name="Archivo Provincial de Almería",
        base_url="https://almeria.es",
        search_url_template="https://almeria.es/buscar?q={surname}",
        country="ES",
        record_types=["civil"],
        tier=1,
    )

    # Search with country=ES
    hits = catalog.search_sources(
        surname="Miron", given_name="Jose", country="ES", custom_store=custom_store
    )
    assert len(hits) >= 2
    for h in hits:
        assert h["country"] == "ES"
        assert "Miron" in h["search_url"]


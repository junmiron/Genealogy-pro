"""Unit tests for CountryPacksCatalog and open register packs."""

from datetime import date
from pathlib import Path

import yaml

from genealogy_pro.providers.country_packs import (
    AUDITED_PACKS,
    CountryPacksCatalog,
    audited_packs_missing_profiles,
)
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
    # The real search is search.cemla.com (the buscador page only embeds it), and the form
    # was seen to accept these parameter names.
    assert "search.cemla.com" in cemla.search_url_template

    # Check search URL formatting
    url = cemla.format_search_url(surname="Miron", given_name="Arnoldo")
    assert "Lastname=Miron" in url
    assert "Name=Arnoldo" in url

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
        # A template that declares the placeholder is filled; one that does not (the site
        # never accepted parameters) is returned as the site's own address.
        if "{surname}" in h["search_url_template"]:
            assert "Miron" in h["search_url"]
        else:
            assert h["search_url"] == h["search_url_template"]


def test_a_recorded_profile_derives_the_method(tmp_path: Path) -> None:
    pack_dir = tmp_path / "xx"
    pack_dir.mkdir()
    (pack_dir / "pack.yaml").write_text(
        yaml.safe_dump(
            {
                "id": "xx",
                "languages": ["es"],
                "record_types": [{"id": "parish_baptism", "tier": 1}],
                "open_registers": [
                    {
                        "id": "example",
                        "name": "Example",
                        "search_url_template": "https://example.org/?q={surname}",
                        "access": {
                            "checked_on": date.today().isoformat(),
                            "link": "ok",
                            "barrier": "none",
                            "interface": "form",
                            "renders": "server",
                            "robots": "allows",
                            "terms": "allows",
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    [source] = CountryPacksCatalog(packs_dir=tmp_path).load_pack_sources()

    assert source.access_method == "http"
    assert source.access is not None and source.access["terms"] == "allows"


def test_every_audited_pack_lists_a_profile_for_each_source() -> None:
    missing = audited_packs_missing_profiles()

    assert set(missing) == set(AUDITED_PACKS), "an audited pack listed but not on disk"
    assert {pack: gaps for pack, gaps in missing.items() if gaps} == {}


def test_the_completeness_check_names_a_source_without_a_profile(tmp_path: Path) -> None:
    (tmp_path / "ar").mkdir()
    (tmp_path / "ar" / "pack.yaml").write_text(
        yaml.safe_dump(
            {
                "id": "ar",
                "languages": ["es"],
                "record_types": [{"id": "immigration_record", "tier": 1}],
                "open_registers": [
                    {"id": "bare", "search_url_template": "https://example.org/"},
                    {
                        "id": "profiled",
                        "search_url_template": "https://example.org/",
                        "access": {"checked_on": "2026-12-14"},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    missing = audited_packs_missing_profiles(packs_dir=tmp_path)

    assert missing == {"ar": ("bare",)}

"""Unit tests for offline genealogical geocoder."""

from genealogy_pro.migration.geocoder import geocode_place


def test_geocode_known_genealogical_places() -> None:
    # 1. Polish/Ukrainian partition-era place from MyHeritage sample
    pl_coord = geocode_place("Dryszczów, Podhajce, Tarnopolskie, Polonia (Ahora Brzeżany, Ukrania)")
    assert pl_coord is not None
    assert pl_coord.country_code == "PL"
    assert pl_coord.latitude == 49.27
    assert pl_coord.longitude == 25.13

    # 2. Spanish ancestral town
    es_coord = geocode_place("Albox, Almeria, España")
    assert es_coord is not None
    assert es_coord.country_code == "ES"
    assert "Albox" in es_coord.canonical_name
    assert es_coord.latitude == 37.3897

    # 3. Argentine destination settlement
    ar_coord = geocode_place("Resistencia, Chaco, Argentina")
    assert ar_coord is not None
    assert ar_coord.country_code == "AR"
    assert ar_coord.latitude == -27.4514

    # 4. Corrientes settlement
    corrientes_coord = geocode_place("Curuzu Cuatia, Corrientes, Argentina")
    assert corrientes_coord is not None
    assert corrientes_coord.country_code == "AR"
    assert "Curuzú" in corrientes_coord.canonical_name

    # 5. Emigration port
    it_coord = geocode_place("Porto di Genova, Italia")
    assert it_coord is not None
    assert it_coord.country_code == "IT"
    assert "Genova" in it_coord.canonical_name


def test_geocode_fallback_and_none() -> None:
    assert geocode_place(None) is None
    assert geocode_place("") is None
    assert geocode_place("Lugar Desconocido 12345") is None
    assert geocode_place(" , ; ") is None

    # Country fallback
    country_only = geocode_place("República de Polonia")
    assert country_only is not None
    assert country_only.country_code == "PL"


def test_geocode_matches_a_bare_town_a_split_name_and_a_bare_country() -> None:
    # A single token that is a gazetteer key resolves without any parsing.
    direct = geocode_place("Albox")
    assert direct is not None
    assert direct.country_code == "ES"
    assert direct.canonical_name.startswith("Albox")

    # The comma splits the parts, so only the whole string still holds the key.
    split = geocode_place("New, York")
    assert split is not None
    assert split.country_code == "US"

    # A bare country name reaches the country fallback.
    country = geocode_place("Spain")
    assert country is not None
    assert country.country_code == "ES"

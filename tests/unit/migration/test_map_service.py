"""Unit tests for the world map service's row helpers."""

from genealogy_pro.migration.map_service import _extract_year, _resolve_row_coords


def test_extract_year_reads_a_year_or_says_it_does_not_know() -> None:
    assert _extract_year("14 May 1884") == 1884
    assert _extract_year(None) is None
    assert _extract_year("fecha desconocida") is None


def test_resolve_row_coords_prefers_stored_coordinates() -> None:
    row = {
        "place_label": "Albox",
        "value": None,
        "place_lat": 37.3897,
        "place_lng": -2.1469,
        "place_country": "ES",
    }
    assert _resolve_row_coords(row) == (37.3897, -2.1469, "ES", "Albox")


def test_resolve_row_coords_geocodes_a_place_without_coordinates() -> None:
    row = {
        "place_label": "Resistencia, Chaco, Argentina",
        "value": None,
        "place_lat": None,
        "place_lng": None,
        "place_country": None,
    }
    coords = _resolve_row_coords(row)
    assert coords is not None
    assert coords[2] == "AR"


def test_resolve_row_coords_drops_a_blank_place() -> None:
    row = {
        "place_label": None,
        "value": "   ",
        "place_lat": 1.0,
        "place_lng": 2.0,
        "place_country": None,
    }
    assert _resolve_row_coords(row) is None


def test_resolve_row_coords_drops_a_place_it_cannot_find() -> None:
    row = {
        "place_label": "Atlantis",
        "value": None,
        "place_lat": None,
        "place_lng": None,
        "place_country": None,
    }
    assert _resolve_row_coords(row) is None

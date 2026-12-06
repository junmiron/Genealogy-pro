"""Integration tests for World Migration Map API."""

from pathlib import Path

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.app.tree_authoring import (
    add_person_milestone,
    create_person_canvas,
)
from genealogy_pro.storage.engine import connect


def test_world_map_empty_and_populated(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    app = create_app(db_path)
    client = TestClient(app)

    # 1. Empty tree returns empty world map with valid structure
    res = client.get("/api/map/world-data")
    assert res.status_code == 200
    data = res.json()
    assert data["places"] == []
    assert data["corridors"] == []
    assert data["summary"]["total_mapped_people"] == 0

    # 2. Add an ancestor with migration journey:
    # Birth in Poland (1884), Departure/Residence in Buenos Aires (1910), Settlement in Chaco (1920)
    conn = connect(db_path)
    person = create_person_canvas(
        conn,
        given_name="Stanislaw",
        surname="Lubieniecki",
        sex="M",
        birth_year=1884,
        death_year=1955,
        living="no",
    )
    # Milestone 1: Birth in Dryszczów, Poland
    add_person_milestone(
        conn,
        person_id=person.id,
        event_type="birth",
        event_date="14 May 1884",
        value="Dryszczów, Podhajce, Tarnopolskie, Polonia",
    )
    # Milestone 2: Emigration arrival in Buenos Aires
    add_person_milestone(
        conn,
        person_id=person.id,
        event_type="migration",
        event_date="1910",
        value="Puerto de Buenos Aires, Argentina",
    )
    # Milestone 3: Residence in Resistencia, Chaco
    add_person_milestone(
        conn,
        person_id=person.id,
        event_type="residence",
        event_date="1920",
        value="Resistencia, Chaco, Argentina",
    )

    # 3. Query world map API
    res = client.get("/api/map/world-data")
    assert res.status_code == 200
    map_data = res.json()

    # Check places
    places = map_data["places"]
    assert len(places) >= 3
    countries = {p["country_code"] for p in places}
    assert "PL" in countries
    assert "AR" in countries

    # Check trajectories
    trajectories = map_data["trajectories"]
    assert len(trajectories) >= 1
    stanislaw_traj = next(t for t in trajectories if t["person_id"] == person.id)
    assert len(stanislaw_traj["steps"]) == 2  # Poland -> BA -> Resistencia
    assert "Dryszczów" in stanislaw_traj["steps"][0]["from_place"]
    assert "Buenos Aires" in stanislaw_traj["steps"][0]["to_place"]
    assert "Resistencia" in stanislaw_traj["steps"][1]["to_place"]

    # Check migration corridors
    corridors = map_data["corridors"]
    assert len(corridors) >= 1
    transatlantic = next(
        (c for c in corridors if c["origin_country"] == "PL" and c["dest_country"] == "AR"),
        None,
    )
    assert transatlantic is not None
    assert transatlantic["person_count"] >= 1

    # Check filter by person_id
    res = client.get(f"/api/map/world-data?person_id={person.id}")
    assert res.status_code == 200
    single_person_data = res.json()
    assert len(single_person_data["trajectories"]) == 1

    # Check filter by year range
    res = client.get("/api/map/world-data?min_year=1915&max_year=1930")
    assert res.status_code == 200
    filtered_data = res.json()
    # 1920 Resistencia should be included, 1884 excluded
    years = [
        ev["anchor_year"]
        for p in filtered_data["places"]
        for ev in p["events"]
        if ev["anchor_year"]
    ]
    assert all(1915 <= y <= 1930 for y in years)


def test_world_map_drops_unresolvable_places_and_undated_people(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    client = TestClient(create_app(db_path))

    conn = connect(db_path)
    undated = create_person_canvas(conn, given_name="Ana", surname="Sin fecha", sex="F")
    # Two undated events at one place: one node, no step, no trajectory.
    add_person_milestone(
        conn,
        person_id=undated.id,
        event_type="birth",
        value="Resistencia, Chaco, Argentina",
    )
    add_person_milestone(
        conn,
        person_id=undated.id,
        event_type="residence",
        value="Resistencia, Chaco, Argentina",
    )
    # The gazetteer does not know this place, so the row never becomes an event.
    add_person_milestone(conn, person_id=undated.id, event_type="residence", value="Atlantis")

    late = create_person_canvas(
        conn, given_name="Tomas", surname="Tardio", sex="M", birth_year=1950, living="no"
    )
    add_person_milestone(
        conn,
        person_id=late.id,
        event_type="residence",
        event_date="1950",
        value="Resistencia, Chaco, Argentina",
    )

    res = client.get("/api/map/world-data?max_year=1900")
    assert res.status_code == 200
    data = res.json()
    assert len(data["places"]) == 1
    assert data["places"][0]["event_count"] == 2
    assert data["trajectories"] == []
    assert data["corridors"] == []
    assert data["summary"]["total_mapped_people"] == 1

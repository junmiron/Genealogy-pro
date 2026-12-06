"""Integration tests for workspace, custom sources, and direct tree authoring APIs."""

from pathlib import Path

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app


def test_workspace_api_lifecycle(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    app = create_app(db_path)
    app.state.workspace_dir = tmp_path / "trees"
    client = TestClient(app)

    # 1. Health check
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    # 2. Workspace trees
    res = client.get("/api/workspace/trees")
    assert res.status_code == 200
    trees = res.json()
    assert len(trees) >= 1

    # 3. Create new tree
    res = client.post(
        "/api/workspace/trees",
        json={
            "id": "chaco-miron",
            "name": "Familia Miron Chaco",
            "description": "Pruebas de integracion",
            "active_pack": "ar",
        },
    )
    assert res.status_code == 201
    new_tree = res.json()
    assert new_tree["id"] == "chaco-miron"
    assert new_tree["active_pack"] == "ar"

    # 4. Activate tree
    res = client.post("/api/workspace/trees/chaco-miron/activate")
    assert res.status_code == 200
    assert res.json()["is_active"] is True

    # 5. Create tree with auto-generated identifier and multi-pack
    res = client.post(
        "/api/workspace/trees",
        json={
            "name": "Familia Polonia y España",
            "active_pack": "all",
        },
    )
    assert res.status_code == 201
    auto_tree = res.json()
    assert auto_tree["id"].startswith("familia-polonia-y-espana-")
    assert auto_tree["active_pack"] == "all"

    # 6. Delete tree
    res = client.delete(f"/api/workspace/trees/{new_tree['id']}")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.json()["deleted_tree_id"] == "chaco-miron"

    # 7. A name with nothing to slug still gets an identifier
    res = client.post("/api/workspace/trees", json={"name": "!!!"})
    assert res.status_code == 201
    assert res.json()["id"].startswith("tree-")

    # 8. Deleting a tree that does not exist is a 404
    res = client.delete("/api/workspace/trees/no-such-tree")
    assert res.status_code == 404


def test_custom_sources_api(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    app = create_app(db_path)
    client = TestClient(app)

    # List initially empty
    res = client.get("/api/sources/custom")
    assert res.status_code == 200
    assert res.json() == []

    # Add custom source
    res = client.post(
        "/api/sources/custom",
        json={
            "name": "PARES Portal de Archivos Españoles",
            "base_url": "https://pares.cultura.gob.es/",
            "search_url_template": "https://pares.cultura.gob.es/inicio.html?txt_buscar={surname}",
            "country": "ES",
            "record_types": ["civil", "parish"],
            "tier": 1,
            "description": "Portal oficial de archivos estatales de España",
        },
    )
    assert res.status_code == 201
    source = res.json()
    assert source["name"] == "PARES Portal de Archivos Españoles"
    source_id = source["id"]

    # Format search URL
    res = client.post(
        f"/api/sources/custom/{source_id}/format-url",
        json={"surname": "Miron", "given_name": "Arnoldo"},
    )
    assert res.status_code == 200
    assert res.json()["search_url"] == "https://pares.cultura.gob.es/inicio.html?txt_buscar=Miron"

    # A format-url lookup walks the list and then reports the source as missing
    res = client.post(
        "/api/sources/custom/CSR-missing/format-url",
        json={"surname": "Miron"},
    )
    assert res.status_code == 404

    # Deleting a source that is not there is a 404
    res = client.delete("/api/sources/custom/CSR-missing")
    assert res.status_code == 404

    # Delete custom source
    res = client.delete(f"/api/sources/custom/{source_id}")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_direct_tree_authoring_api(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    app = create_app(db_path)
    client = TestClient(app)

    # 1. Create Person A (Father)
    res = client.post(
        "/api/tree/authoring/persons",
        json={
            "given_name": "Arnoldo",
            "surname": "Miron",
            "sex": "M",
            "birth_year": 1945,
            "living": "yes",
        },
    )
    assert res.status_code == 201
    father = res.json()
    assert father["given_name"] == "Arnoldo"
    assert father["birth_year"] == 1945

    # 2. Create Person B (Child)
    res = client.post(
        "/api/tree/authoring/persons",
        json={
            "given_name": "Juan Manuel",
            "surname": "Miron",
            "sex": "M",
            "birth_year": 1975,
            "living": "yes",
        },
    )
    assert res.status_code == 201
    child = res.json()

    # 3. Link Father -> Child
    res = client.post(
        "/api/tree/authoring/parent-child",
        json={
            "child_id": child["id"],
            "parent_id": father["id"],
        },
    )
    assert res.status_code == 201
    rel = res.json()
    assert rel["claim_type"] == "parent_child"

    # 4. Check tree query to verify it renders the parentage!
    res = client.get(f"/api/tree/{child['id']}")
    assert res.status_code == 200
    tree_data = res.json()
    assert tree_data["root_id"] == child["id"]

    # 5. Add milestone to father (residence)
    res = client.post(
        "/api/tree/authoring/milestones",
        json={
            "person_id": father["id"],
            "event_type": "residence",
            "event_date": "1910",
            "value": "Resistencia, Chaco, Argentina",
        },
    )
    assert res.status_code == 201
    milestone = res.json()
    assert milestone["claim_type"] == "residence"
    assert milestone["value"] == "Resistencia, Chaco, Argentina"

    # 6. Check father's person page timeline includes milestone
    res = client.get(f"/api/person/{father['id']}")
    assert res.status_code == 200
    page_data = res.json()
    timeline_entries = page_data["timeline"]["entries"]
    assert any("Resistencia" in (e.get("value") or "") for e in timeline_entries)

    # 7. Update person vitals and name
    res = client.put(
        f"/api/tree/authoring/persons/{child['id']}",
        json={
            "given_name": "Juan Manuel Editado",
            "surname": "Miron",
            "birth_year": 1976,
            "death_year": None,
            "sex": "M",
            "living": "yes",
        },
    )
    assert res.status_code == 200
    updated_child = res.json()
    assert updated_child["given_name"] == "Juan Manuel Editado"
    assert updated_child["birth_year"] == 1976

    # 8. Query relationships for child
    res = client.get(f"/api/tree/authoring/persons/{child['id']}/relationships")
    assert res.status_code == 200
    rels = res.json()
    assert len(rels) >= 1
    assert any(r["person_id"] == father["id"] and r["role"] == "parent" for r in rels)
    parent_rel = next(r for r in rels if r["person_id"] == father["id"])

    # 9. Unlink relationship
    res = client.delete(f"/api/tree/authoring/relationships/{parent_rel['claim_id']}")
    assert res.status_code == 200

    # 10. Verify relationship is no longer active
    res = client.get(f"/api/tree/authoring/persons/{child['id']}/relationships")
    assert res.status_code == 200
    assert len(res.json()) == 0

    # 11. Delete a person
    res = client.delete(f"/api/tree/authoring/persons/{father['id']}")
    assert res.status_code == 200
    assert res.json()["deleted_person_id"] == father["id"]


def test_person_creation_needs_a_given_name_or_surname(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "test.db"))

    res = client.post(
        "/api/tree/authoring/persons",
        json={"given_name": "  ", "surname": ""},
    )
    assert res.status_code == 422
    assert "given name or surname" in res.json()["detail"]


def test_tree_consistency_api(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    app = create_app(db_path)
    client = TestClient(app)

    # Empty tree initially has 0 findings
    res = client.get("/api/tree/consistency")
    assert res.status_code == 200
    report = res.json()
    assert report["total_count"] == 0

    # Create person with Death Before Birth anomaly
    res = client.post(
        "/api/tree/authoring/persons",
        json={
            "given_name": "Time",
            "surname": "Traveler",
            "sex": "M",
            "birth_year": 1950,
            "death_year": 1920,
            "living": "no",
        },
    )
    assert res.status_code == 201

    # Check consistency API detects this anomaly
    res = client.get("/api/tree/consistency")
    assert res.status_code == 200
    report = res.json()
    assert report["total_count"] >= 1
    assert report["error_count"] >= 1
    anomaly = next(f for f in report["findings"] if f["code"] == "DEATH_BEFORE_BIRTH")
    assert anomaly["person_name"] == "Traveler, Time"
    assert "1920" in anomaly["message"]

"""Integration tests for Phase 2 Deep Research and Document Intake APIs."""

from pathlib import Path

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app


def test_phase2_deep_research_api_lifecycle(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    app = create_app(db_path)
    client = TestClient(app)

    # 1. Query Country Pack Sources catalog
    res = client.get("/api/research/packs/sources")
    assert res.status_code == 200
    sources = res.json()
    assert len(sources) >= 4

    # Filter by country=AR
    res_ar = client.get("/api/research/packs/sources?country=AR")
    assert res_ar.status_code == 200
    sources_ar = res_ar.json()
    assert len(sources_ar) >= 2
    for s in sources_ar:
        assert s["country"] in ("AR", "GLOBAL")

    # 2. Search open registers
    res_search = client.post(
        "/api/research/search-open-registers",
        json={"surname": "Miron", "given_name": "Arnoldo", "country": "AR"},
    )
    assert res_search.status_code == 200
    search_hits = res_search.json()
    assert len(search_hits) >= 1
    assert any("cemla" in hit["id"] for hit in search_hits)
    cemla_hit = next(hit for hit in search_hits if "cemla" in hit["id"])
    assert "Miron" in cemla_hit["search_url"]

    # 3. Create a person to investigate
    res_person = client.post(
        "/api/tree/authoring/persons",
        json={
            "given_name": "Arnoldo",
            "surname": "Miron",
            "sex": "M",
            "living": "no",
        },
    )
    assert res_person.status_code == 201
    person = res_person.json()

    # 4. Investigate person via Deep Research Agent
    res_inv = client.post(f"/api/research/investigate/{person['id']}?country=AR")
    assert res_inv.status_code == 200
    dossier = res_inv.json()
    assert dossier["person_id"] == person["id"]
    assert len(dossier["leads"]) >= 1
    assert len(dossier["identified_gaps"]) >= 1

    # 5. Document intake: Upload and extract candidate claims from local document
    doc_file = tmp_path / "acta_defuncion.txt"
    doc_file.write_text(
        "Certificado de Defuncion expedido en 2015 en Resistencia, Chaco.\n"
        "Fallecido: Arnoldo Miron.\n",
        encoding="utf-8",
    )

    res_intake = client.post(
        "/api/intake/document",
        json={
            "file_path": str(doc_file),
            "document_type": "death_certificate",
            "subject_person_id": person["id"],
            "title": "Acta de Defunción de Arnoldo Miron",
        },
    )
    assert res_intake.status_code == 200
    doc_res = res_intake.json()
    assert doc_res["media_id"].startswith("MED-")
    assert doc_res["source_id"].startswith("SRC-")
    assert doc_res["proposals_created"] >= 1

    # 6. Check that the proposal is in the Review Queue!
    res_queue = client.get(f"/api/review/queue?person={person['id']}")
    assert res_queue.status_code == 200
    queue_entries = res_queue.json()
    assert len(queue_entries) >= 1
    p = queue_entries[0]["proposal"]
    assert p["claim_type"] == "death"
    assert p["value"] == "2015"

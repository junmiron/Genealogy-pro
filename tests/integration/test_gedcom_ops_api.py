from pathlib import Path

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app

SAMPLE_GEDCOM = """0 HEAD
1 SOUR MyHeritage
1 GEDC
2 VERS 5.5.1
2 FORM LINEAGE-LINKED
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Juan /Perez/
1 SEX M
1 BIRT
2 DATE 12 MAY 1920
2 PLAC Resistencia, Chaco, Argentina
0 TRLR
"""


def test_gedcom_inspect_and_import_api(tmp_path: Path):
    db_file = tmp_path / "test_gedcom.db"
    app = create_app(db_file)
    client = TestClient(app)

    # Test inspection from raw content
    resp = client.post("/api/gedcom/inspect", json={"gedcom_content": SAMPLE_GEDCOM})
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["total_persons"] == 1
    assert data["error_count"] == 0

    # Test import (dry run)
    resp_dry = client.post(
        "/api/gedcom/import",
        json={"gedcom_content": SAMPLE_GEDCOM, "dry_run": True, "file_name": "test.ged"},
    )
    assert resp_dry.status_code == 200
    assert resp_dry.json()["dry_run"] is True

    # Test real import
    resp_real = client.post(
        "/api/gedcom/import",
        json={"gedcom_content": SAMPLE_GEDCOM, "dry_run": False, "file_name": "test.ged"},
    )
    assert resp_real.status_code == 200
    real_data = resp_real.json()
    assert real_data["success"] is True
    assert real_data["created_counts"]["person"] >= 1


def test_gedcom_api_reads_a_local_file_and_refuses_missing_input(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "test_gedcom.db"))
    gedcom_file = tmp_path / "family.ged"
    gedcom_file.write_text(SAMPLE_GEDCOM, encoding="utf-8")

    inspected = client.post("/api/gedcom/inspect", json={"file_path": str(gedcom_file)})
    assert inspected.status_code == 200
    assert inspected.json()["file_name"] == "family.ged"
    assert inspected.json()["total_persons"] == 1

    missing = client.post("/api/gedcom/inspect", json={"file_path": str(tmp_path / "absent.ged")})
    assert missing.status_code == 404
    assert "no existe" in missing.json()["detail"]

    blank = client.post("/api/gedcom/inspect", json={"gedcom_content": "   "})
    assert blank.status_code == 422
    assert "file_path" in blank.json()["detail"]

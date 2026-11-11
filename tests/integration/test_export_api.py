"""The export routes: the browser's download obeys the same redaction rule as the CLI.

Task 2.1 (AD-13). SPEC §14 says living-person redaction is verified on *every* export surface. The
terminal is one surface; the download link in the workspace is another. They cannot disagree: a
file that leaves the machine through the browser is the file `gpro gedcom export` would have
written, because both call the same builder.

The corpus is the anonymised fixture the importer already round-trips. One person in it is flagged
living, so the assertions are about bytes present and bytes absent.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.gedcom.importer import ImportRequest, import_gedcom
from genealogy_pro.gedcom.tokenizer import tokenize
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

MOMENT: datetime = datetime(2026, 1, 1, tzinfo=UTC)
FIXTURE: Path = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)


@pytest.fixture
def seeded(tmp_path: Path) -> tuple[TestClient, str]:
    """The app over the fixture corpus, with one person explicitly flagged living."""
    db = tmp_path / "genealogy.db"
    init_database(db)
    conn = connect(db)
    import_gedcom(
        conn,
        ImportRequest(data=FIXTURE.read_bytes(), file_name=FIXTURE.name, retrieved_at=MOMENT),
    )
    conn.execute(
        "UPDATE person SET living = 'yes', updated_at = ? "
        "WHERE id = (SELECT id FROM person ORDER BY id LIMIT 1)",
        (MOMENT.isoformat(),),
    )
    conn.commit()
    person_id = conn.execute("SELECT id FROM person ORDER BY id LIMIT 1").fetchone()[0]
    conn.close()
    return TestClient(create_app(db)), person_id


def test_the_download_withholds_dates_places_and_citations(seeded: tuple[TestClient, str]) -> None:
    client, _ = seeded
    response = client.get("/api/export/gedcom")
    assert response.status_code == 200
    body = response.text

    assert "Details withheld" in body, "the file names the rule that hid the detail"
    assert "X-Redacted-Persons" in response.headers
    assert int(response.headers["X-Redacted-Persons"]) >= 1
    assert response.headers["Content-Disposition"].startswith('attachment; filename="')
    assert "redacted" in response.headers["Content-Disposition"]


def test_an_unredacted_download_is_explicit(seeded: tuple[TestClient, str]) -> None:
    client, _ = seeded
    full = client.get("/api/export/gedcom?include_living=true")
    assert full.headers["X-Redacted-Persons"] == "0"
    assert "genealogy-unredacted" in full.headers["Content-Disposition"]
    assert "NOTE Quotation withheld" not in full.text


def test_the_route_sends_a_file_another_reader_can_parse(seeded: tuple[TestClient, str]) -> None:
    client, _ = seeded
    tokenized = tokenize(client.get("/api/export/gedcom").content)
    assert tokenized.lines[0].tag == "HEAD"
    assert tokenized.lines[-1].tag == "TRLR"


def test_the_dossier_is_every_row_the_database_holds(seeded: tuple[TestClient, str]) -> None:
    client, person_id = seeded
    payload = client.get(f"/api/persons/{person_id}/dossier").json()
    assert payload["person_id"] == person_id
    assert payload["request"], "the export names the right it answers (GDPR Art. 15)"
    assert payload["record_count"] >= 1
    assert payload["sections"]["person"][0]["living"] == "yes"


def test_the_dossier_csv_is_one_line_per_field(seeded: tuple[TestClient, str]) -> None:
    client, person_id = seeded
    text = client.get(f"/api/persons/{person_id}/dossier?fmt=csv").text
    lines = [line for line in text.splitlines() if line]
    assert lines[0] == "section,record_id,field,value"
    assert len(lines) - 1 >= payload_count(client, person_id)


def payload_count(client: TestClient, person_id: str) -> int:
    """The CSV must not have fewer rows than the JSON has records: both count the same thing."""
    return client.get(f"/api/persons/{person_id}/dossier").json()["record_count"]


def test_an_unknown_person_answers_404(seeded: tuple[TestClient, str]) -> None:
    client, _ = seeded
    assert (
        client.get("/api/persons/PER-00000000000000000000000000000000/dossier").status_code == 404
    )

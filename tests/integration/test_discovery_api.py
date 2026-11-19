"""M3 public discovery routes keep provider output normalized and separate from conclusions."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.app.routes import discovery as routes
from genealogy_pro.providers.base import (
    ProviderCapabilities,
    ProviderConfigurationError,
    ProviderRecord,
    ProviderTier,
    ProviderUnavailableError,
    RateLimit,
    RecordPerson,
    RecordReference,
    RecordScan,
    SearchField,
    SearchHit,
    SearchResult,
    TermsOfServiceCheck,
)
from genealogy_pro.providers.openarchives import PROVIDER_ID
from genealogy_pro.storage.migrator import init_database


class StubProvider:
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id=PROVIDER_ID,
            display_name="Open Archives test fixture",
            search_fields=frozenset({SearchField.NAME}),
            supports_fetch=True,
            requires_credentials=False,
            provider_tier=ProviderTier.FREE_NO_CREDENTIALS,
            rate_limit=RateLimit(1.0),
            terms_of_service=TermsOfServiceCheck(
                date(2026, 11, 17), "https://example.test/terms", "public fixture terms"
            ),
        )

    def search(self, query, *, at=None):
        return SearchResult(
            query=query,
            total_found=1,
            hits=(
                SearchHit(
                    reference=RecordReference(PROVIDER_ID, "archive:record-42"),
                    person_name="Aurora Núñez",
                    role="bride",
                    event_type="marriage",
                    event_date="1884-01-03",
                    event_place="Cambados",
                    source_type="parish register",
                    url="https://example.test/record/42",
                    provider_archive="Test archive",
                ),
            ),
            fetched_at=at or datetime(2026, 11, 18, tzinfo=UTC),
        )

    def fetch(self, reference, *, at=None):
        return ProviderRecord(
            reference=reference,
            provider_id=PROVIDER_ID,
            archive="Test archive",
            title="Marriage record",
            citation="Parish book 4, folio 21",
            url="https://example.test/record/42",
            event_type="marriage",
            event_date="1884-01-03",
            event_place="Cambados",
            source_type="parish register",
            source_place="Cambados",
            repository_reference="book 4 folio 21",
            persons=(RecordPerson("p1", "Aurora Núñez", "bride", None, "Cambados"),),
            scans=(RecordScan(1, None, None, None),),
            raw={"fixture": True},
            fetched_at=at or datetime(2026, 11, 18, tzinfo=UTC),
        )


class StubRegistry:
    def registered(self):
        return (PROVIDER_ID,)

    def provider(self, provider_id):
        assert provider_id == PROVIDER_ID
        return StubProvider()

    def search(self, provider_id, query):
        return self.provider(provider_id).search(query)

    def fetch(self, reference):
        return self.provider(reference.provider_id).fetch(reference)


def test_archive_api_lists_provider_and_searches_normalized_hits(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(routes, "default_registry", StubRegistry)
    db = tmp_path / "discovery.db"
    init_database(db)
    client = TestClient(create_app(db))

    providers = client.get("/api/archive/providers")
    assert providers.status_code == 200
    assert providers.json()[0]["terms_checked_on"] == "2026-11-17"

    result = client.post(
        f"/api/archive/{PROVIDER_ID}/search",
        json={"name": "Aurora Núñez", "event_place": "Cambados", "limit": 5},
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["total_found"] == 1
    assert body["hits"][0]["reference"] == "archive:record-42"
    assert body["hits"][0]["person_name"] == "Aurora Núñez"


def test_archive_api_fetches_source_record_without_creating_evidence(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(routes, "default_registry", StubRegistry)
    db = tmp_path / "discovery.db"
    init_database(db)
    client = TestClient(create_app(db))

    record = client.get(
        f"/api/archive/{PROVIDER_ID}/record",
        params={"reference": "archive:record-42"},
    )
    assert record.status_code == 200, record.text
    assert record.json()["citation"] == "Parish book 4, folio 21"
    assert record.json()["persons"][0]["name"] == "Aurora Núñez"
    with __import__("sqlite3").connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM claim").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM evidence").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ProviderConfigurationError("unknown provider"), 404),
        (ProviderUnavailableError("provider is offline"), 502),
    ],
)
def test_archive_api_maps_provider_errors_to_http_status(
    tmp_path: Path, monkeypatch, error: Exception, status: int
) -> None:
    class ErrorRegistry:
        def search(self, provider_id, query):
            raise error

    monkeypatch.setattr(routes, "default_registry", ErrorRegistry)
    db = tmp_path / "discovery.db"
    init_database(db)
    response = TestClient(create_app(db)).post(
        f"/api/archive/{PROVIDER_ID}/search", json={"name": "Aurora Núñez"}
    )
    assert response.status_code == status
    assert str(error) in response.json()["detail"]

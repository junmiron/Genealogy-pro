"""Open Archives connector contract tests."""

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.providers.base import (
    ProviderTier,
    RateLimit,
    RecordReference,
    SearchField,
    SearchQuery,
)
from genealogy_pro.providers.http import HttpResponse
from genealogy_pro.providers.openarchives import (
    PROVIDER_ID,
    OpenArchivesProvider,
    QueryNotSupported,
)


class FakeTransport:
    def __init__(self) -> None:
        self.urls: list[str] = []
        self.headers: list[Mapping[str, str]] = []
        self.responses: list[HttpResponse] = []

    def get_json(self, url: str, *, headers: Mapping[str, str], timeout: float) -> HttpResponse:
        self.urls.append(url)
        self.headers.append(headers)
        assert timeout > 0
        return self.responses.pop(0)


def query(name: str = "Jansen") -> SearchQuery:
    return SearchQuery(name=name, event_place="'s-Gravenhage", limit=1, offset=0)


def test_capabilities_declare_free_public_terms_and_rate_limit() -> None:
    caps = OpenArchivesProvider().capabilities()
    assert caps.provider_id == PROVIDER_ID
    assert caps.provider_tier is ProviderTier.FREE_NO_CREDENTIALS
    assert caps.requires_credentials is False
    assert SearchField.NAME in caps.search_fields
    assert caps.rate_limit == RateLimit(
        requests_per_second=4.0,
        burst=4,
        user_agent="GenealogyPro/0.1 (local-first research app; D:/Code/Genealogy-pro)",
    )
    assert caps.terms_of_service is not None
    assert "4/second" in caps.terms_of_service.notes


def test_search_maps_filters_parses_hit_and_uses_public_policy_headers() -> None:
    transport = FakeTransport()
    transport.responses.append(
        HttpResponse(
            200,
            {
                "response": {
                    "number_found": "7100",
                    "docs": [
                        {
                            "archive": "Stadsarchief 's-Gravenhage",
                            "archive_code": "SAHG",
                            "archive_place": "'s-Gravenhage",
                            "country_code": "NL",
                            "eventdate": {"day": 3, "month": 11, "year": 1855},
                            "eventplace": "'s-Gravenhage",
                            "eventtype": "doodakten",
                            "identifier": "1093-44929",
                            "institution": "Gemeentearchief Den Haag",
                            "personname": "Cornelis van Dijk",
                            "relationtype": "getuige",
                            "sourcetype": "DTS_Overlijdsakte",
                            "url": "https://www.openarchieven.nl/sahg:1093-44929",
                        }
                    ],
                }
            },
        )
    )
    provider = OpenArchivesProvider(transport)
    result = provider.search(query())
    assert transport.urls == [
        "https://api.openarchieven.nl/1.1/records/search.json?"
        "name=Jansen&number_show=1&start=0&lang=en&eventplace=%27s-Gravenhage"
    ]
    assert transport.headers[0]["user-agent"].startswith("GenealogyPro/")
    assert result.total_found == 7100
    hit = result.hits[0]
    assert hit.reference == RecordReference(PROVIDER_ID, "SAHG:1093-44929")
    assert hit.person_name == "Cornelis van Dijk"
    assert hit.event_date == "1855-11-03"
    assert hit.provider_archive == "Stadsarchief 's-Gravenhage"


def test_fetch_maps_show_payload_to_provider_record_without_touching_the_db() -> None:
    transport = FakeTransport()
    transport.responses.append(
        HttpResponse(
            200,
            {
                "Event": {
                    "EventDate": {"Day": "3", "Month": "11", "Year": "1855"},
                    "EventPlace": {"Place": "'s-Gravenhage"},
                    "EventType": "Doodakte",
                    "Description": "overleden op 3 november 1855 te 's-Gravenhage",
                },
                "Source": {
                    "Archive": "Stadsarchief 's-Gravenhage",
                    "SourcePlace": {"Place": "'s-Gravenhage", "Country": "Nederland"},
                    "SourceReference": {
                        "InstitutionCode": "SAHG",
                        "InstitutionName": "Gemeentearchief Den Haag",
                        "Collection": "BS Huwelijk",
                        "Book": "Den Haag",
                        "RegistryNumber": "1093",
                        "DocumentNumber": "44929",
                    },
                    "SourceType": "DTS_Burgerlijke Stand",
                    "SourceAvailableScans": {
                        "Scan": {
                            "UriViewer": "https://example.test/viewer.jpg",
                            "UriPreview": "https://example.test/preview.jpg",
                            "Uri": "https://example.test/download.jpg",
                            "OrderSequenceNumber": "1",
                        }
                    },
                },
                "Person": [
                    {
                        "@pid": "1",
                        "PersonName": {
                            "PersonNameFirstName": "Cornelis",
                            "PersonNamePrefixLastName": "van",
                            "PersonNameLastName": "Dijk",
                        },
                        "BirthPlace": {"Place": "Utrecht"},
                        "Age": {"PersonAgeLiteral": "50"},
                    }
                ],
                "RelationEP": [{"PersonKeyRef": "1", "RelationType": "overledene"}],
            },
        )
    )
    provider = OpenArchivesProvider(transport)
    record = provider.fetch(
        RecordReference(PROVIDER_ID, "SAHG:1093-44929"),
        at=datetime(2026, 11, 17, 12, 0, 0),
    )
    assert transport.urls == [
        "https://api.openarchieven.nl/1.1/records/show.json?"
        "archive=SAHG&identifier=1093-44929&lang=en"
    ]
    assert record.archive == "SAHG"
    assert record.event_type == "Doodakte"
    assert record.event_date == "1855-11-03"
    assert record.event_place == "'s-Gravenhage"
    assert record.persons[0].name == "Cornelis van Dijk"
    assert record.persons[0].role == "overledene"
    assert record.scans[0].download_url == "https://example.test/download.jpg"
    assert "accessed 2026-11-17" in record.citation


def test_search_rejects_undocumented_year_filter_without_calling_the_network() -> None:
    transport = FakeTransport()
    provider = OpenArchivesProvider(transport)
    with pytest.raises(QueryNotSupported, match="match endpoint"):
        provider.search(SearchQuery(name="Jansen", birth_year=1850))
    assert transport.urls == []


def test_recorded_public_api_response_satisfies_the_contract() -> None:
    """The M3 acceptance fixture is a real Open Archives page, not a hand-made example."""
    fixtures = Path(__file__).resolve().parents[2] / "fixtures" / "providers" / "openarchives"
    search_payload = json.loads((fixtures / "search.json").read_text(encoding="utf-8"))
    show_payload = json.loads((fixtures / "show.json").read_text(encoding="utf-8"))

    transport = FakeTransport()
    transport.responses.extend(
        [
            HttpResponse(200, search_payload),
            HttpResponse(200, show_payload),
        ]
    )
    provider = OpenArchivesProvider(transport)

    search_result = provider.search(query())
    hit = search_result.hits[0]
    assert hit.reference == RecordReference(PROVIDER_ID, "ghn:6df9eb7c-1386-86b8-48c8-699155afcdec")
    assert hit.person_name == "# Jansen-Walet"
    assert hit.event_date == "1878"
    assert hit.event_place == "'s-Gravenhage"

    record = provider.fetch(
        hit.reference,
        at=datetime(2026, 11, 17, tzinfo=UTC),
    )
    assert record.archive == "ghn"
    assert record.event_type == "other:Handtekening"
    assert record.event_date == "1878"
    assert record.persons[0].person_ref == "Person1"
    assert record.persons[0].role == "other:Ondertekenaar"
    assert record.scans[0].viewer_url is not None
    assert transport.urls == [
        "https://api.openarchieven.nl/1.1/records/search.json?"
        "name=Jansen&number_show=1&start=0&lang=en&eventplace=%27s-Gravenhage",
        "https://api.openarchieven.nl/1.1/records/show.json?"
        "archive=ghn&identifier=6df9eb7c-1386-86b8-48c8-699155afcdec&lang=en",
    ]

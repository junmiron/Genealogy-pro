"""Open Archives connector.

Open Archives publishes Dutch and Belgian civil, church and population records through a public
JSON API. The connector implements the documented search and show endpoints, enforces the
published 4 requests/second ceiling, and keeps retrieval separate from conclusion-making.

Verified on 2026-11-17:
- API: https://www.openarchieven.nl/api/docs/?lang=en
- Terms: https://www.openarchieven.nl/disclaimer.php?lang=en
- No API credential is required; requests are limited to 4/second and the operator asks for a
  descriptive user-agent.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Final, cast
from urllib.parse import urlencode

from .base import (
    JsonObject,
    JsonValue,
    ProviderCapabilities,
    ProviderError,
    ProviderProtocolError,
    ProviderRecord,
    ProviderTier,
    ProviderUnavailableError,
    RateLimit,
    RecordPerson,
    RecordReference,
    RecordScan,
    SearchField,
    SearchHit,
    SearchQuery,
    SearchResult,
    TermsOfServiceCheck,
)
from .http import CachedJsonClient, HttpTransport, UrllibJsonTransport

BASE_URL: Final[str] = "https://api.openarchieven.nl/1.1"
PROVIDER_ID: Final[str] = "openarchieven"
TERMS_URL: Final[str] = "https://www.openarchieven.nl/disclaimer.php?lang=en"
USER_AGENT: Final[str] = "GenealogyPro/0.1 (local-first research app; D:/Code/Genealogy-pro)"


class OpenArchivesError(ProviderError):
    """Base for Open Archives endpoint failures."""


class RecordNotFound(OpenArchivesError):
    """The referenced record no longer resolves at the provider."""


class InvalidRecordReference(OpenArchivesError):
    """The reference cannot address an Open Archives record."""


class QueryNotSupported(OpenArchivesError):
    """The query asks for a filter this endpoint does not expose."""


def _is_object(value: JsonValue) -> bool:
    return isinstance(value, Mapping)


def _as_object(value: JsonValue, where: str) -> JsonObject:
    if not _is_object(value):
        raise ProviderProtocolError(f"{where}: expected a JSON object")
    return cast(JsonObject, value)


def _optional_object(value: JsonValue | None) -> JsonObject:
    return cast(JsonObject, value) if _is_object(value) else {}


def _as_list(value: JsonValue | None) -> list[JsonValue]:
    """Accept both arrays and the single-object spelling used by Open Archives."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _text(value: JsonValue | None, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    return default


def _optional_text(value: JsonValue | None) -> str | None:
    text = _text(value)
    return text if text else None


def _parse_iso_date(value: JsonObject) -> str | None:
    year = _optional_text(value.get("Year") or value.get("year"))
    month = _optional_text(value.get("Month") or value.get("month"))
    day = _optional_text(value.get("Day") or value.get("day"))
    if year and month and day:
        return f"{year.zfill(4)}-{month.zfill(2)}-{day.zfill(2)}"
    if year and month:
        return f"{year.zfill(4)}-{month.zfill(2)}"
    if year:
        return year.zfill(4)
    return _optional_text(value.get("LiteralDate") or value.get("literalDate"))


def _person_name(person: JsonObject) -> str:
    name = _optional_object(person.get("PersonName"))
    parts = (
        _text(name.get("PersonNameFirstName")),
        _text(name.get("PersonNamePrefixLastName")),
        _text(name.get("PersonNameLastName")),
    )
    return " ".join(part for part in parts if part)


def _parse_reference(reference: RecordReference) -> tuple[str, str]:
    if reference.provider_id != PROVIDER_ID:
        raise OpenArchivesError(f"{reference.provider_id} cannot answer {reference.value!r}")
    archive, separator, identifier = reference.value.partition(":")
    if not separator or not archive.strip() or not identifier.strip():
        raise OpenArchivesError("an Open Archives reference must be 'archive:identifier'")
    return archive.strip(), identifier.strip()


class OpenArchivesProvider:
    """A small, inspectable implementation of the M3 ArchiveProvider protocol."""

    provider_id = PROVIDER_ID

    def __init__(
        self,
        transport: HttpTransport | None = None,
        *,
        base_url: str = BASE_URL,
        cache_ttl_seconds: float = 3600.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = CachedJsonClient(
            transport or UrllibJsonTransport(),
            RateLimit(requests_per_second=4.0, burst=4, user_agent=USER_AGENT),
            cache_ttl_seconds=cache_ttl_seconds,
        )

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id=PROVIDER_ID,
            display_name="Open Archives",
            search_fields=frozenset(
                {
                    SearchField.NAME,
                    SearchField.EVENT_PLACE,
                    SearchField.BIRTH_PLACE,
                    SearchField.COUNTRY,
                    SearchField.ARCHIVE,
                    SearchField.RECORD_TYPE,
                }
            ),
            supports_fetch=True,
            requires_credentials=False,
            provider_tier=ProviderTier.FREE_NO_CREDENTIALS,
            rate_limit=RateLimit(requests_per_second=4.0, burst=4, user_agent=USER_AGENT),
            terms_of_service=TermsOfServiceCheck(
                checked_on=date(2026, 11, 17),
                url=TERMS_URL,
                notes=(
                    "Public search and show endpoints require no account. The operator's API "
                    "terms throttle requests to 4/second and request a descriptive user-agent."
                ),
            ),
        )

    def search(self, query: SearchQuery, *, at: datetime | None = None) -> SearchResult:
        self._validate_search(query)
        params = {
            "name": query.name,
            "number_show": str(query.limit),
            "start": str(query.offset),
            "lang": "en",
        }
        for key, value in (
            ("eventplace", query.event_place),
            ("birthplace", query.birth_place),
            ("country_code", query.country_code),
            ("archive_code", query.archive_code),
            ("sourcetype", query.record_type),
        ):
            if value is not None:
                params[key] = value

        payload = self._get_json(f"{self._base_url}/records/search.json", params)
        response = _as_object(payload.get("response"), "search.response")
        hits = tuple(self._search_hit(doc) for doc in _as_list(response.get("docs")))
        return SearchResult(
            query=query,
            total_found=int(_text(response.get("number_found"), "0")),
            hits=hits,
            fetched_at=at or datetime.now(UTC),
        )

    def fetch(self, reference: RecordReference, *, at: datetime | None = None) -> ProviderRecord:
        archive, identifier = _parse_reference(reference)
        payload = self._get_json(
            f"{self._base_url}/records/show.json",
            {"archive": archive, "identifier": identifier, "lang": "en"},
        )
        return _record(payload, archive, identifier, at or datetime.now(UTC))

    @staticmethod
    def _validate_search(query: SearchQuery) -> None:
        if query.birth_year is not None or query.death_year is not None:
            raise QueryNotSupported(
                "Open Archives search does not document birth/death-year parameters; "
                "use the match endpoint when a birth year is known"
            )

    @staticmethod
    def _search_hit(value: JsonValue) -> SearchHit:
        doc = _as_object(value, "search doc")
        archive = _text(doc.get("archive_code"))
        identifier = _text(doc.get("identifier"))
        if not archive or not identifier:
            raise ProviderProtocolError("a search doc must name its archive and identifier")
        return SearchHit(
            reference=RecordReference(PROVIDER_ID, f"{archive}:{identifier}"),
            person_name=_text(doc.get("personname")),
            role=_optional_text(doc.get("relationtype")),
            event_type=_optional_text(doc.get("eventtype")),
            event_date=_search_event_date(doc.get("eventdate")),
            event_place=_search_text_list(doc.get("eventplace")),
            source_type=_optional_text(doc.get("sourcetype")),
            url=_text(doc.get("url")),
            provider_archive=_text(doc.get("archive")),
        )

    def _get_json(self, url: str, params: Mapping[str, str]) -> JsonObject:
        full_url = f"{url}?{urlencode(params)}"
        response = self._client.get(full_url)
        payload = response.payload
        if not _is_object(payload):
            raise ProviderProtocolError(f"{full_url}: expected a JSON object")
        obj = cast(JsonObject, payload)
        error_code = obj.get("error_code")
        if error_code is not None:
            message = _text(obj.get("error_description"), "unknown error")
            if response.status in (404, 410):
                raise RecordNotFound(f"Open Archives record is gone: {message}")
            if response.status in (400, 401, 403):
                raise ProviderUnavailableError(f"Open Archives refused the request: {message}")
            raise OpenArchivesError(f"Open Archives error {error_code}: {message}")
        if response.status in (404, 410):
            raise RecordNotFound(f"Open Archives record is gone ({response.status})")
        if not 200 <= response.status < 300:
            raise ProviderUnavailableError(
                f"Open Archives returned HTTP {response.status} for {full_url}"
            )
        return obj


def _search_event_date(value: JsonValue | None) -> str | None:
    if _is_object(value):
        return _parse_iso_date(cast(JsonObject, value))
    return _optional_text(value)


def _search_text_list(value: JsonValue | None) -> str | None:
    if isinstance(value, list):
        return ", ".join(text for item in value if (text := _optional_text(item))) or None
    return _optional_text(value)


def _record(payload: JsonObject, archive: str, identifier: str, at: datetime) -> ProviderRecord:
    event = _optional_object(payload.get("Event"))
    source = _optional_object(payload.get("Source"))
    event_date = _parse_iso_date(_optional_object(event.get("EventDate")))
    event_type = _text(event.get("EventType"), "Record")
    event_place = _optional_text(_optional_object(event.get("EventPlace")).get("Place"))
    source_place_obj = _optional_object(source.get("SourcePlace"))
    source_place = ", ".join(
        part
        for part in (
            _text(source_place_obj.get("Place")),
            _text(source_place_obj.get("Province")),
            _text(source_place_obj.get("Country")),
        )
        if part
    )
    reference_obj = _optional_object(source.get("SourceReference"))
    repository_reference = ", ".join(
        part
        for part in (
            _text(reference_obj.get("InstitutionName")),
            _text(reference_obj.get("Archive")),
            _text(reference_obj.get("Collection")),
            _text(reference_obj.get("Book")),
            _text(reference_obj.get("RegistryNumber")),
            _text(reference_obj.get("DocumentNumber")),
        )
        if part
    )
    source_type = _text(source.get("SourceType"), "genealogical record")
    title = " | ".join(part for part in (event_type, event_date or "", event_place or "") if part)
    citation = (
        f"Open Archives, {archive}:{identifier}, {source_type}, {title}, "
        f"https://www.openarchieven.nl/{archive}:{identifier}/en "
        f"(accessed {at.strftime('%Y-%m-%d')})"
    )
    roles = _relation_roles(payload)
    persons = tuple(_record_person(person, roles) for person in _as_list(payload.get("Person")))
    return ProviderRecord(
        reference=RecordReference(PROVIDER_ID, f"{archive}:{identifier}"),
        provider_id=PROVIDER_ID,
        archive=archive,
        title=title,
        citation=citation,
        url=f"https://www.openarchieven.nl/{archive}:{identifier}/en",
        event_type=event_type,
        event_date=event_date,
        event_place=event_place,
        source_type=source_type,
        source_place=source_place or None,
        repository_reference=repository_reference or None,
        persons=persons,
        scans=_record_scans(source),
        raw=payload,
        fetched_at=at,
    )


def _relation_roles(payload: JsonObject) -> dict[str, str]:
    roles: dict[str, str] = {}
    for item in _as_list(payload.get("RelationEP")):
        relation = _as_object(item, "RelationEP")
        pid = _text(relation.get("PersonKeyRef"))
        if pid:
            roles[pid] = _text(relation.get("RelationType"))
    return roles


def _record_scans(source: JsonObject) -> tuple[RecordScan, ...]:
    available = source.get("SourceAvailableScans")
    if available is None:
        return ()
    scan_value = _as_object(available, "SourceAvailableScans").get("Scan")
    scan_items = scan_value if isinstance(scan_value, list) else [scan_value]
    scans: list[RecordScan] = []
    for item in scan_items:
        scan = _as_object(item, "Scan")
        order_text = _optional_text(scan.get("OrderSequenceNumber"))
        scans.append(
            RecordScan(
                order=int(order_text) if order_text is not None else None,
                download_url=_optional_text(scan.get("Uri")),
                viewer_url=_optional_text(scan.get("UriViewer")),
                preview_url=_optional_text(scan.get("UriPreview")),
            )
        )
    return tuple(scans)


def _record_person(person_value: JsonValue, roles: Mapping[str, str]) -> RecordPerson:
    person = _as_object(person_value, "Person")
    pid = _text(person.get("@pid"))
    birth_place = _optional_object(person.get("BirthPlace"))
    age = _optional_object(person.get("Age"))
    return RecordPerson(
        person_ref=pid,
        name=_person_name(person),
        role=_optional_text(roles.get(pid)),
        age=_optional_text(age.get("PersonAgeLiteral")),
        birth_place=_optional_text(birth_place.get("Place")),
    )

"""Provider-neutral vocabulary for M3 discovery connectors.

The protocol keeps remote retrieval separate from evidence adjudication. A connector answers
"what did this producer publish?"; the evidence engine later decides what that answer proves.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol, runtime_checkable

type JsonValue = bool | int | float | str | list[JsonValue] | dict[str, JsonValue] | None
type JsonObject = Mapping[str, JsonValue]


class ProviderError(RuntimeError):
    """Base for every failure a connector can explain without touching evidence state."""


class ProviderConfigurationError(ProviderError):
    """The connector is missing something it was required to know about its producer."""


class ProviderUnavailableError(ProviderError):
    """The provider could not be reached, or is not currently available."""


class ProviderProtocolError(ProviderError):
    """The response arrived in a shape the connector's contract does not describe."""


class SearchField(StrEnum):
    """Fields a provider is allowed to advertise; routing data never guesses."""

    NAME = "name"
    NAME_AND_BIRTH_YEAR = "name_and_birth_year"
    EVENT_PLACE = "event_place"
    BIRTH_PLACE = "birth_place"
    COUNTRY = "country"
    ARCHIVE = "archive"
    RECORD_TYPE = "record_type"
    PAGE = "page"


class ProviderTier(StrEnum):
    """The producer's public access terms, not the evidence tier."""

    FREE_NO_CREDENTIALS = "free_no_credentials"
    DOCUMENTED_API_WITH_CREDENTIALS = "documented_api_with_credentials"
    HTML_RETRIEVAL_AFTER_TOS_REVIEW = "html_retrieval_after_tos_review"


@dataclass(frozen=True, slots=True)
class TermsOfServiceCheck:
    """Evidence that a connector's access path was reviewed before it was enabled."""

    checked_on: date
    url: str
    notes: str

    def __post_init__(self) -> None:
        if not self.url.startswith(("http://", "https://")):
            raise ValueError("a ToS check must cite a URL")
        if not self.notes.strip():
            raise ValueError("a ToS check must state what it found")


@dataclass(frozen=True, slots=True)
class RateLimit:
    """Connector-side politeness. The client enforces the declared ceiling."""

    requests_per_second: float
    burst: int = 1
    user_agent: str = "GenealogyPro/0.1"

    def __post_init__(self) -> None:
        if self.requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        if self.burst <= 0:
            raise ValueError("burst must be positive")
        if not self.user_agent.strip():
            raise ValueError("public archives require a descriptive user agent")


@dataclass(frozen=True, slots=True)
class ProviderCapabilities:
    provider_id: str
    display_name: str
    search_fields: frozenset[SearchField]
    supports_fetch: bool
    requires_credentials: bool
    provider_tier: ProviderTier
    rate_limit: RateLimit
    terms_of_service: TermsOfServiceCheck

    def __post_init__(self) -> None:
        if not self.provider_id.strip():
            raise ValueError("provider_id is mandatory")
        if not self.search_fields:
            raise ValueError("a provider with no searchable fields cannot be routed")


@dataclass(frozen=True, slots=True)
class SearchQuery:
    """A deliberately small query object: providers expose less than a search engine can."""

    name: str
    birth_year: int | None = None
    death_year: int | None = None
    event_place: str | None = None
    birth_place: str | None = None
    country_code: str | None = None
    archive_code: str | None = None
    record_type: str | None = None
    offset: int = 0
    limit: int = 25

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("a person search needs a name")
        if self.offset < 0:
            raise ValueError("offset cannot be negative")
        if self.limit <= 0 or self.limit > 100:
            raise ValueError("limit must be between 1 and 100")


@dataclass(frozen=True, slots=True)
class RecordReference:
    """A stable, scoped reference. The provider id prevents cross-provider id collisions."""

    provider_id: str
    value: str

    def __post_init__(self) -> None:
        if not self.provider_id.strip() or not self.value.strip():
            raise ValueError("a record reference needs a provider and a value")


@dataclass(frozen=True, slots=True)
class SearchHit:
    reference: RecordReference
    person_name: str
    role: str | None
    event_type: str | None
    event_date: str | None
    event_place: str | None
    source_type: str | None
    url: str
    provider_archive: str


@dataclass(frozen=True, slots=True)
class SearchResult:
    query: SearchQuery
    total_found: int
    hits: tuple[SearchHit, ...]
    fetched_at: datetime


@dataclass(frozen=True, slots=True)
class RecordPerson:
    person_ref: str
    name: str
    role: str | None
    age: str | None
    birth_place: str | None


@dataclass(frozen=True, slots=True)
class RecordScan:
    order: int | None
    download_url: str | None
    viewer_url: str | None
    preview_url: str | None


@dataclass(frozen=True, slots=True)
class ProviderRecord:
    """Normalized, citation-ready record content.

    `raw` is retained because provenance should be auditable, but the normalized fields are the
    only inputs that downstream code should rely on.
    """

    reference: RecordReference
    provider_id: str
    archive: str
    title: str
    citation: str
    url: str
    event_type: str
    event_date: str | None
    event_place: str | None
    source_type: str
    source_place: str | None
    repository_reference: str | None
    persons: tuple[RecordPerson, ...]
    scans: tuple[RecordScan, ...]
    raw: JsonObject
    fetched_at: datetime


@runtime_checkable
class ArchiveProvider(Protocol):
    """The M3 provider surface. Fetching is separate from conclusion-making."""

    def capabilities(self) -> ProviderCapabilities: ...

    def search(self, query: SearchQuery, *, at: datetime | None = None) -> SearchResult: ...

    def fetch(
        self, reference: RecordReference, *, at: datetime | None = None
    ) -> ProviderRecord: ...

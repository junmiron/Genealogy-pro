"""Provider registry and reference routing.

The registry deliberately holds factories, not long-lived network clients. A request handler or
CLI command creates one provider per operation and can close its cache without a process-global
provider keeping sockets, rate-limit state or ToS decisions alive.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from .base import (
    ArchiveProvider,
    ProviderConfigurationError,
    ProviderRecord,
    ProviderTier,
    RecordReference,
    SearchQuery,
    SearchResult,
)
from .openarchives import PROVIDER_ID as OPEN_ARCHIVES_ID
from .openarchives import OpenArchivesProvider

ProviderFactory = Callable[[], ArchiveProvider]


@dataclass(frozen=True, slots=True)
class ProviderRegistration:
    provider_id: str
    factory: ProviderFactory
    free_v1: bool


class ProviderRegistry:
    def __init__(self, registrations: Mapping[str, ProviderRegistration] | None = None) -> None:
        self._registrations = dict(registrations or {})
        self._instances: dict[str, ArchiveProvider] = {}

    def register(self, provider_id: str, factory: ProviderFactory, *, free_v1: bool) -> None:
        if not provider_id.strip():
            raise ProviderConfigurationError("provider_id cannot be blank")
        if provider_id in self._registrations:
            raise ProviderConfigurationError(f"{provider_id} is already registered")
        self._registrations[provider_id] = ProviderRegistration(provider_id, factory, free_v1)

    def registered(self) -> tuple[str, ...]:
        return tuple(sorted(self._registrations))

    def provider(self, provider_id: str) -> ArchiveProvider:
        cached = self._instances.get(provider_id)
        if cached is not None:
            return cached
        registration = self._registrations.get(provider_id)
        if registration is None:
            raise ProviderConfigurationError(f"no provider is registered as {provider_id!r}")
        instance = registration.factory()
        self._instances[provider_id] = instance
        return instance

    def for_reference(self, reference: RecordReference) -> ArchiveProvider:
        return self.provider(reference.provider_id)

    def search(
        self, provider_id: str, query: SearchQuery, *, at: datetime | None = None
    ) -> SearchResult:
        return self.provider(provider_id).search(query, at=at)

    def fetch(self, reference: RecordReference, *, at: datetime | None = None) -> ProviderRecord:
        return self.for_reference(reference).fetch(reference, at=at)

    def free_v1_providers(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                provider_id
                for provider_id, reg in self._registrations.items()
                if reg.free_v1
                and _provider_tier(self.provider(provider_id)) is ProviderTier.FREE_NO_CREDENTIALS
            )
        )


def _provider_tier(provider: ArchiveProvider) -> ProviderTier:
    return provider.capabilities().provider_tier


def default_registry() -> ProviderRegistry:
    """The providers approved for local v1 use.

    Free/open only, per openspec/config.yaml: credential and HTML-retrieval providers are
    deferred unless a
    per-site terms-of-service check and explicit user approval bring them forward.
    """
    registry = ProviderRegistry()
    registry.register(OPEN_ARCHIVES_ID, OpenArchivesProvider, free_v1=True)
    return registry

"""Registry routing and free-v1 policy."""

from genealogy_pro.providers.base import (
    ProviderConfigurationError,
    RecordReference,
)
from genealogy_pro.providers.openarchives import PROVIDER_ID, OpenArchivesProvider
from genealogy_pro.providers.registry import default_registry


def test_default_registry_ships_one_free_public_provider() -> None:
    registry = default_registry()
    assert registry.registered() == (PROVIDER_ID,)
    assert registry.free_v1_providers() == (PROVIDER_ID,)
    assert isinstance(registry.provider(PROVIDER_ID), OpenArchivesProvider)
    # Repeated lookup uses one client, preserving its rate-limit and cache state.
    assert registry.provider(PROVIDER_ID) is registry.provider(PROVIDER_ID)


def test_reference_routes_to_the_provider_named_in_it() -> None:
    registry = default_registry()
    provider = registry.for_reference(RecordReference(PROVIDER_ID, "example:1"))
    assert provider is registry.provider(PROVIDER_ID)


def test_unknown_provider_is_a_configuration_error_not_a_network_attempt() -> None:
    registry = default_registry()
    try:
        registry.provider("familysearch")
    except ProviderConfigurationError as error:
        assert "no provider is registered" in str(error)
    else:  # pragma: no cover - the assertion below makes the failure explicit
        raise AssertionError("expected an unknown provider to be refused")

# providers

## Overview
`genealogy_pro.providers` defines the archive-provider abstraction and concrete provider implementations/adapters. It includes provider protocols/errors/capabilities, HTTP transport/rate-limit helpers, OpenArchives integration, custom web-source storage, country-pack source catalog access, and provider registry wiring.

## Interface
- Core contracts/errors: `ProviderError`, `ProviderConfigurationError`, `ProviderUnavailableError`, `ProviderProtocolError`, `SearchField`, `ProviderTier`, `TermsOfServiceCheck`, `RateLimit`, `ProviderCapabilities`, `SearchQuery`, `RecordReference`, `SearchHit`, `SearchResult`, `RecordPerson`, `RecordScan`, `ProviderRecord`, `ArchiveProvider` protocol. [`base.py:*`]
- HTTP helpers: `HttpResponse`, `HttpTransport` protocol, `UrllibJsonTransport`, `RateLimiter`, `CachedJsonClient`. [`http.py:*`]
- OpenArchives: `OpenArchivesProvider` and related parsing/error types (`OpenArchivesError`, `RecordNotFound`, `InvalidRecordReference`, `QueryNotSupported`). [`openarchives.py:*`]
- Custom sources: `CustomWebSource`, `CustomSourceStore` (persistent user-defined web sources). [`custom.py:*`]
- Country packs catalog: `OpenRegisterSource`, `CountryPacksCatalog`, `DEFAULT_PACKS_DIR`. [`country_packs.py:*`]
- Source recipes: `Recipe`, `SearchQuery`, `PageKind`, `RECIPES`, `recipe_for` (one recipe per source; a source without one stays manual). [`recipes/base.py`, `recipes/__init__.py`]
- Registry: `ProviderRegistration`, `ProviderRegistry`, `default_registry()`. [`registry.py:*`]

## Invariants
- Providers expose a common search/fetch contract via `ArchiveProvider` and typed request/response dataclasses. [`base.py:ArchiveProvider`, `base.py:SearchQuery`, `base.py:ProviderRecord`]
- Provider errors are typed (`configuration/unavailable/protocol/not found/invalid reference`) rather than generic failures. [`base.py:ProviderError`, `openarchives.py:*`]
- HTTP access is mediated through transport/rate-limit/cache helpers. [`http.py:HttpTransport`, `http.py:RateLimiter`, `http.py:CachedJsonClient`]

## Side Effects
- May perform network HTTP requests to external archives/providers. [`http.py:UrllibJsonTransport`, `openarchives.py:OpenArchivesProvider`]
- May read/write local cache or DB-backed custom source records depending on component. [`http.py:CachedJsonClient`, `custom.py:CustomSourceStore`]
- Reads country pack files from `packs/` via catalog. [`country_packs.py:CountryPacksCatalog`]

## Verification
- Run: `pytest`

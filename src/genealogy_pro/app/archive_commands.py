"""`gpro archive ...` commands for the M3 free-source provider registry."""

from __future__ import annotations

import argparse
import sys

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.providers.base import ProviderError, RecordReference, SearchQuery
from genealogy_pro.providers.registry import default_registry


def handle_archive_providers(args: argparse.Namespace) -> int:
    """List registered providers and their reviewed access terms."""
    del args
    registry = default_registry()
    for provider_id in registry.registered():
        capability = registry.provider(provider_id).capabilities()
        terms = capability.terms_of_service
        print(
            f"{capability.provider_id}: {capability.display_name} "
            f"({capability.provider_tier.value}; credentials={capability.requires_credentials})\n"
            f"    terms checked {terms.checked_on.isoformat()}: {terms.url}\n"
            f"    {terms.notes}"
        )
    return EXIT_OK


def handle_archive_search(args: argparse.Namespace) -> int:
    """Search a registered free provider; print normalized source references, not conclusions."""
    query = SearchQuery(
        name=args.name,
        birth_year=args.birth_year,
        death_year=args.death_year,
        event_place=args.event_place,
        birth_place=args.birth_place,
        country_code=args.country,
        archive_code=args.archive,
        record_type=args.record_type,
        offset=args.offset,
        limit=args.limit,
    )
    try:
        result = default_registry().search(args.provider, query)
    except ProviderError as exc:
        print(f"gpro archive search: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    print(f"{args.provider}: {result.total_found} record(s) found; showing {len(result.hits)}")
    for hit in result.hits:
        event = " ".join(part for part in (hit.event_type, hit.event_date, hit.event_place) if part)
        print(
            f"{hit.reference.value}  {hit.person_name}  {hit.role or ''}  {event}\n"
            f"    {hit.provider_archive} · {hit.source_type or 'record'} · {hit.url}"
        )
    return EXIT_OK


def handle_archive_fetch(args: argparse.Namespace) -> int:
    """Fetch one normalized provider record, preserving its citation and source reference."""
    try:
        record = default_registry().fetch(RecordReference(args.provider, args.reference))
    except ProviderError as exc:
        print(f"gpro archive fetch: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    print(f"{record.title}\n{record.citation}\n{record.url}")
    print(f"{record.event_type} {record.event_date or ''} {record.event_place or ''}".strip())
    for person in record.persons:
        print(f"  {person.name} — {person.role or 'role not stated'}")
    return EXIT_OK

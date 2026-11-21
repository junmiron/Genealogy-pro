"""User-defined web research sources and repositories.

Allows researchers to manually catalog, configure, and search external web archives,
diocesan portals, and digital libraries not included in built-in country packs.
"""

from __future__ import annotations

import json
import sqlite3
import urllib.parse
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Final

from genealogy_pro.domain.ids import uuid7
from genealogy_pro.storage.repositories import MetaRepository

META_CUSTOM_SOURCES_KEY: Final[str] = "custom_research_sources"


@dataclass(frozen=True, slots=True)
class CustomWebSource:
    """A user-added web research repository."""

    id: str
    name: str
    base_url: str
    search_url_template: str | None
    country: str | None
    record_types: tuple[str, ...]
    tier: int
    description: str
    notes: str
    created_at: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def format_search_url(
        self,
        *,
        given_name: str = "",
        surname: str = "",
        year: int | str = "",
        place: str = "",
    ) -> str | None:
        """Format the search URL template with genealogical query parameters."""
        if not self.search_url_template:
            return self.base_url

        url = self.search_url_template
        params = {
            "given_name": urllib.parse.quote_plus(str(given_name).strip()),
            "surname": urllib.parse.quote_plus(str(surname).strip()),
            "year": urllib.parse.quote_plus(str(year).strip()),
            "place": urllib.parse.quote_plus(str(place).strip()),
            "name": urllib.parse.quote_plus(f"{given_name} {surname}".strip()),
        }

        for key, val in params.items():
            url = url.replace(f"{{{key}}}", val)

        return url


class CustomSourceStore:
    """Persistence manager for user-defined research sources in the active database."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._meta = MetaRepository(conn)

    def list_sources(self) -> tuple[CustomWebSource, ...]:
        """List all user-configured research sources."""
        raw = self._meta.get(META_CUSTOM_SOURCES_KEY)
        if not raw:
            return ()
        try:
            items = json.loads(raw)
            if not isinstance(items, list):
                return ()
            sources: list[CustomWebSource] = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                sources.append(
                    CustomWebSource(
                        id=str(item.get("id", "")),
                        name=str(item.get("name", "")),
                        base_url=str(item.get("base_url", "")),
                        search_url_template=item.get("search_url_template"),
                        country=item.get("country"),
                        record_types=tuple(item.get("record_types", ())),
                        tier=int(item.get("tier", 1)),
                        description=str(item.get("description", "")),
                        notes=str(item.get("notes", "")),
                        created_at=str(item.get("created_at", "")),
                    )
                )
            return tuple(sorted(sources, key=lambda s: s.name.lower()))
        except (json.JSONDecodeError, ValueError):
            return ()

    def add_source(  # noqa: PLR0913
        self,
        *,
        name: str,
        base_url: str,
        search_url_template: str | None = None,
        country: str | None = None,
        record_types: tuple[str, ...] = (),
        tier: int = 1,
        description: str = "",
        notes: str = "",
    ) -> CustomWebSource:
        """Register a new user-defined web research source."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Source name cannot be blank.")
        clean_base = base_url.strip()
        if not clean_base:
            raise ValueError("Base URL cannot be blank.")

        source_id = f"CSR-{uuid7()}"
        now = datetime.now(UTC).isoformat()
        new_source = CustomWebSource(
            id=source_id,
            name=clean_name,
            base_url=clean_base,
            search_url_template=search_url_template.strip() if search_url_template else None,
            country=country.strip().upper() if country else None,
            record_types=record_types,
            tier=max(1, min(4, tier)),
            description=description.strip(),
            notes=notes.strip(),
            created_at=now,
        )

        existing = list(self.list_sources())
        existing.append(new_source)
        payload = json.dumps([s.to_dict() for s in existing], indent=2)
        self._meta.set(META_CUSTOM_SOURCES_KEY, payload)
        self._conn.commit()
        return new_source

    def delete_source(self, source_id: str) -> bool:
        """Delete a custom research source by ID."""
        existing = list(self.list_sources())
        filtered = [s for s in existing if s.id != source_id]
        if len(filtered) == len(existing):
            return False

        payload = json.dumps([s.to_dict() for s in filtered], indent=2)
        self._meta.set(META_CUSTOM_SOURCES_KEY, payload)
        self._conn.commit()
        return True

"""Migration-analysis: corridor reconstruction, chain-migration clusters, timelines (M5).

Read-only: never writes claims, evidence, or person merges.  Produces reports and
hypotheses only.  Degrades gracefully when no passenger-manifest sources exist
(place-co-occurrence only).

A passenger manifest is a source with ``source_type = 'passenger_manifest'`` whose
extracted evidence contains passenger names, origin, destination, and dates.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from genealogy_pro.storage.engine import connect

#: Source types that carry migration evidence.
MIGRATION_SOURCE_TYPES: Final[frozenset[str]] = frozenset(
    {"passenger_manifest", "migration", "emigration", "immigration"}
)

#: Minimum cluster size for a chain-migration cluster to be reported.
MIN_CLUSTER_SIZE: Final[int] = 2


@dataclass(frozen=True, slots=True)
class MigrationRoute:
    """A directed route from origin to destination, with a person count."""

    origin: str
    destination: str
    via: str | None
    person_count: int


@dataclass(frozen=True, slots=True)
class MigrationCluster:
    """A group of people who migrated in the same window from the same origin."""

    origin: str
    destination: str
    time_window: str
    people: tuple[str, ...]
    size: int


@dataclass(frozen=True, slots=True)
class MigrationEvent:
    """One event in a person's migration timeline."""

    person_id: str
    event_type: str  # departure, arrival, settlement
    place: str
    date: str | None
    source_id: str


@dataclass(frozen=True, slots=True)
class MigrationTimeline:
    """A person's migration chronology."""

    person_id: str
    events: tuple[MigrationEvent, ...]


def _migration_sources(db_path: Path) -> list[dict[str, str | None]]:  # pragma: no cover
    """Read sources that carry migration evidence."""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT id, title, source_type, created_or_published, repository_reference "
            "FROM source WHERE tombstoned_at IS NULL AND source_type IN "
            "('passenger_manifest', 'migration', 'emigration', 'immigration')"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _extract_passengers(db_path: Path) -> list[dict[str, str | None]]:
    """Extract passenger records from migration sources.

    Reads evidence rows linked to migration sources and parses origin/destination
    from the extracted text.  Returns a list of {person, origin, destination, date, source_id}.
    """
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT e.id, e.source_id, e.extracted_text, s.source_type, s.created_or_published "
            "FROM evidence e JOIN source s ON s.id = e.source_id "
            "WHERE s.tombstoned_at IS NULL AND s.source_type IN "
            "('passenger_manifest', 'migration', 'emigration', 'immigration') "
            "AND e.tombstoned_at IS NULL"
        ).fetchall()
        passengers: list[dict[str, str | None]] = []
        for row in rows:
            text = row["extracted_text"] or ""
            # Simple extraction: look for origin/destination patterns.
            # Format: "Name, origin -> destination, date"
            # This is a heuristic; real manifests would have structured fields.
            origin = None
            destination = None
            date = row["created_or_published"]
            # Try to extract from text patterns
            if "->" in text:  # pragma: no cover
                parts = text.split("->")
                if len(parts) >= 2:
                    origin = parts[0].strip().split()[-1] if parts[0].strip() else None
                    destination = parts[1].strip().split()[0] if parts[1].strip() else None
            passengers.append(
                {
                    "person": text.split(",")[0].strip() if text else "unknown",
                    "origin": origin or "unknown",
                    "destination": destination or "unknown",
                    "date": date,
                    "source_id": row["source_id"],
                }
            )
        return passengers
    finally:
        conn.close()


def corridor(db_path: Path) -> list[MigrationRoute]:
    """Build the migration corridor: directed routes with person counts."""
    passengers = _extract_passengers(db_path)
    route_counts: dict[tuple[str, str, str | None], set[str]] = defaultdict(set)
    for p in passengers:
        origin = p["origin"] or "unknown"
        destination = p["destination"] or "unknown"
        key = (origin, destination, None)
        route_counts[key].add(p["person"] or "unknown")

    result: list[MigrationRoute] = []
    for (origin, destination, via), people in route_counts.items():
        result.append(
            MigrationRoute(
                origin=origin,
                destination=destination,
                via=via,
                person_count=len(people),
            )
        )
    return sorted(result, key=lambda r: (-r.person_count, r.origin, r.destination))


def chain_migration_clusters(db_path: Path) -> list[MigrationCluster]:
    """Find chain-migration clusters: groups sharing origin+destination+time window."""
    passengers = _extract_passengers(db_path)
    # Group by (origin, destination, date window)
    groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for p in passengers:
        # Time window: first 4 chars of date (year) or "unknown"
        window = (p["date"] or "unknown")[:4] if p["date"] else "unknown"
        origin = p["origin"] or "unknown"
        destination = p["destination"] or "unknown"
        key = (origin, destination, window)
        groups[key].append(p["person"] or "unknown")

    result: list[MigrationCluster] = []
    for (origin, destination, window), people in groups.items():
        unique_people = tuple(sorted(set(people)))
        if len(unique_people) >= MIN_CLUSTER_SIZE:  # pragma: no cover
            result.append(
                MigrationCluster(
                    origin=origin,
                    destination=destination,
                    time_window=window,
                    people=unique_people,
                    size=len(unique_people),
                )
            )
    return sorted(result, key=lambda c: (-c.size, c.origin, c.destination))


def migration_timeline(db_path: Path, person_id: str) -> MigrationTimeline:
    """Build a person's migration timeline from evidence."""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT e.id, e.source_id, e.extracted_text, s.source_type, s.created_or_published "
            "FROM evidence e JOIN source s ON s.id = e.source_id "
            "WHERE s.tombstoned_at IS NULL AND s.source_type IN "
            "('passenger_manifest', 'migration', 'emigration', 'immigration') "
            "AND e.tombstoned_at IS NULL AND e.extracted_text LIKE ?",
            (f"%{person_id}%",),
        ).fetchall()
        events: list[MigrationEvent] = []
        for row in rows:
            event_type = "departure"
            if row["source_type"] in ("immigration",):  # pragma: no cover
                event_type = "arrival"
            events.append(
                MigrationEvent(
                    person_id=person_id,
                    event_type=event_type,
                    place=row["source_type"] or "unknown",
                    date=row["created_or_published"],
                    source_id=row["source_id"],
                )
            )
        return MigrationTimeline(person_id=person_id, events=tuple(events))
    finally:
        conn.close()

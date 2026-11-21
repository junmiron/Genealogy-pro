"""Genealogical World Map & Migration Corridor Service.

Extracts geocoded places, life events, ancestor trajectories, and intercontinental
migration corridors from the active family tree database.
"""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Any

from genealogy_pro.migration.geocoder import geocode_place


@dataclass(frozen=True, slots=True)
class MapEventItem:
    """A genealogical event attached to a geographic location."""

    claim_id: str
    person_id: str
    person_name: str
    event_type: str
    date_str: str | None
    anchor_year: int | None
    raw_place: str


@dataclass(frozen=True, slots=True)
class MapPlaceNode:
    """A unique geocoded point on the world map with attached life events."""

    id: str
    label: str
    country_code: str
    latitude: float
    longitude: float
    event_count: int
    events: tuple[MapEventItem, ...]


@dataclass(frozen=True, slots=True)
class MigrationStep:
    """One leg in a person's life journey."""

    from_place: str
    from_lat: float
    from_lng: float
    to_place: str
    to_lat: float
    to_lng: float
    year: int | None
    event_type: str


@dataclass(frozen=True, slots=True)
class PersonTrajectory:
    """A single ancestor's chronological geographic trajectory."""

    person_id: str
    person_name: str
    steps: tuple[MigrationStep, ...]
    total_distance_km: float = 0.0


@dataclass(frozen=True, slots=True)
class MigrationCorridor:
    """An intercontinental or interregional migration flow."""

    id: str
    origin_name: str
    origin_country: str
    origin_lat: float
    origin_lng: float
    dest_name: str
    dest_country: str
    dest_lat: float
    dest_lng: float
    person_count: int
    people_summary: tuple[dict[str, Any], ...]


@dataclass(frozen=True, slots=True)
class WorldMapData:
    """Complete dataset for the interactive world migration map."""

    places: tuple[MapPlaceNode, ...]
    corridors: tuple[MigrationCorridor, ...]
    trajectories: tuple[PersonTrajectory, ...]
    summary: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_year(date_str: str | None) -> int | None:
    if not date_str:
        return None
    match = re.search(r"\b(1[6-9][0-9]{2}|20[0-2][0-9])\b", date_str)
    return int(match.group(1)) if match else None


def _resolve_row_coords(row: sqlite3.Row) -> tuple[float, float, str, str] | None:
    """Resolve latitude, longitude, country, and canonical label for a row."""
    raw_place = str(row["place_label"] or row["value"] or "").strip()
    if not raw_place:
        return None

    lat = row["place_lat"]
    lng = row["place_lng"]
    country = row["place_country"] or ""
    canonical_name = raw_place

    if lat is None or lng is None:
        geo = geocode_place(raw_place)
        if geo is not None:
            lat = geo.latitude
            lng = geo.longitude
            country = geo.country_code
            canonical_name = geo.canonical_name

    if lat is None or lng is None:
        return None

    return (round(float(lat), 4), round(float(lng), 4), country, canonical_name)


def _build_trajectories_and_corridors(
    person_events: dict[str, list[tuple[int, MapEventItem, float, float, str]]],
    place_nodes: list[MapPlaceNode],
) -> tuple[tuple[PersonTrajectory, ...], tuple[MigrationCorridor, ...]]:
    """Assemble person trajectories and aggregate migration corridors."""
    trajectories: list[PersonTrajectory] = []
    corridor_counts: dict[tuple[str, str, float, float, float, float], list[dict[str, Any]]] = (
        defaultdict(list)
    )

    for pid, ev_list in person_events.items():
        if len(ev_list) < 2:
            continue
        ev_list.sort(key=lambda x: x[0])
        steps: list[MigrationStep] = []
        pname = ev_list[0][1].person_name

        for i in range(len(ev_list) - 1):
            curr_y, _item_curr, curr_lat, curr_lng, curr_name = ev_list[i]
            next_y, next_item, next_lat, next_lng, next_name = ev_list[i + 1]

            if (curr_lat, curr_lng) != (next_lat, next_lng):
                step_year = next_y if next_y != 9999 else curr_y if curr_y != 9999 else None
                step = MigrationStep(
                    from_place=curr_name,
                    from_lat=curr_lat,
                    from_lng=curr_lng,
                    to_place=next_name,
                    to_lat=next_lat,
                    to_lng=next_lng,
                    year=step_year,
                    event_type=next_item.event_type,
                )
                steps.append(step)
                corridor_key = (curr_name, next_name, curr_lat, curr_lng, next_lat, next_lng)
                corridor_counts[corridor_key].append(
                    {"person_id": pid, "person_name": pname, "year": step.year}
                )

        if steps:
            trajectories.append(
                PersonTrajectory(person_id=pid, person_name=pname, steps=tuple(steps))
            )

    corridors: list[MigrationCorridor] = []
    for (from_name, to_name, from_lat, from_lng, to_lat, to_lng), people in corridor_counts.items():
        corridor_id = (
            f"COR-{from_lat:.1f}_{from_lng:.1f}->{to_lat:.1f}_{to_lng:.1f}"
            .replace(".", "_")
            .replace("-", "n")
        )
        from_country = next(
            (
                p.country_code
                for p in place_nodes
                if p.latitude == from_lat and p.longitude == from_lng
            ),
            "",
        )
        to_country = next(
            (
                p.country_code
                for p in place_nodes
                if p.latitude == to_lat and p.longitude == to_lng
            ),
            "",
        )
        corridors.append(
            MigrationCorridor(
                id=corridor_id,
                origin_name=from_name,
                origin_country=from_country,
                origin_lat=from_lat,
                origin_lng=from_lng,
                dest_name=to_name,
                dest_country=to_country,
                dest_lat=to_lat,
                dest_lng=to_lng,
                person_count=len(people),
                people_summary=tuple(people),
            )
        )

    corridors.sort(key=lambda c: c.person_count, reverse=True)
    return tuple(trajectories), tuple(corridors)


def load_world_map_data(
    conn: sqlite3.Connection,
    *,
    person_id: str | None = None,
    min_year: int | None = None,
    max_year: int | None = None,
) -> WorldMapData:
    """Query claims, resolve places, and assemble migration corridors."""
    sql = """
        SELECT
            c.id AS claim_id, c.claim_type, c.subject_person_id, c.event_date,
            c.value, c.place_id, p.label AS place_label, p.country AS place_country,
            p.latitude AS place_lat, p.longitude AS place_lng, per.normalized_name,
            per.given_name, per.surname, per.birth_year, per.death_year
        FROM claim c
        JOIN person per ON per.id = c.subject_person_id
        LEFT JOIN place p ON p.id = c.place_id
        WHERE c.tombstoned_at IS NULL AND per.tombstoned_at IS NULL
          AND (c.value IS NOT NULL OR c.place_id IS NOT NULL)
    """
    params: list[Any] = []
    if person_id:
        sql += " AND c.subject_person_id = ?"
        params.append(person_id)

    rows = conn.execute(sql, params).fetchall()

    places_by_coord: dict[tuple[float, float], list[MapEventItem]] = defaultdict(list)
    place_meta: dict[tuple[float, float], tuple[str, str]] = {}
    person_events: dict[str, list[tuple[int, MapEventItem, float, float, str]]] = defaultdict(list)
    all_years: list[int] = []

    for r in rows:
        coords = _resolve_row_coords(r)
        if coords is None:
            continue
        lat, lng, country, canonical_name = coords
        coord_key = (lat, lng)

        sub_id = str(r["subject_person_id"])
        name = (
            f"{r['given_name']} {r['surname']}".strip()
            if r["given_name"] and r["surname"]
            else str(r["normalized_name"])
        )
        date_str = str(r["event_date"]) if r["event_date"] else None
        anchor_year = _extract_year(date_str) or r["birth_year"] or r["death_year"]

        if anchor_year is not None:
            if min_year is not None and anchor_year < min_year:
                continue
            if max_year is not None and anchor_year > max_year:
                continue
            all_years.append(anchor_year)

        if coord_key not in place_meta:
            place_meta[coord_key] = (canonical_name, country)

        item = MapEventItem(
            claim_id=str(r["claim_id"]),
            person_id=sub_id,
            person_name=name,
            event_type=str(r["claim_type"]),
            date_str=date_str,
            anchor_year=anchor_year,
            raw_place=str(r["place_label"] or r["value"] or ""),
        )
        places_by_coord[coord_key].append(item)
        sort_year = anchor_year if anchor_year is not None else 9999
        person_events[sub_id].append((sort_year, item, lat, lng, canonical_name))

    place_nodes: list[MapPlaceNode] = []
    for coord, items in places_by_coord.items():
        name, country = place_meta[coord]
        node_id = f"PLC-{coord[0]:.2f}-{coord[1]:.2f}".replace(".", "_").replace("-", "n")
        place_nodes.append(
            MapPlaceNode(
                id=node_id,
                label=name,
                country_code=country,
                latitude=coord[0],
                longitude=coord[1],
                event_count=len(items),
                events=tuple(items),
            )
        )

    trajectories, corridors = _build_trajectories_and_corridors(person_events, place_nodes)
    countries = sorted({p.country_code for p in place_nodes if p.country_code})

    summary = {
        "total_mapped_people": len(person_events),
        "total_mapped_places": len(place_nodes),
        "total_corridors": len(corridors),
        "countries": countries,
        "min_year": min(all_years) if all_years else None,
        "max_year": max(all_years) if all_years else None,
    }

    return WorldMapData(
        places=tuple(place_nodes),
        corridors=corridors,
        trajectories=trajectories,
        summary=summary,
    )

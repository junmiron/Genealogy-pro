# migration

## Overview
`genealogy_pro.migration` analyzes migration/corridor patterns and provides map-ready migration data. It extracts migration-related events from the database, clusters/correlates routes, geocodes place strings with a built-in gazetteer, and builds world-map payloads.

## Interface
- Corridor/timeline models: `MigrationRoute`, `MigrationCluster`, `MigrationEvent`, `MigrationTimeline`. [`__init__.py:MigrationRoute`, `__init__.py:MigrationCluster`, `__init__.py:MigrationEvent`, `__init__.py:MigrationTimeline`]
- `corridor(db_path: Path) -> list[MigrationRoute]`: groups migration events into origin/destination corridors. [`__init__.py:corridor`]
- `chain_migration_clusters(db_path: Path) -> list[MigrationCluster]`: clusters repeated migration patterns. [`__init__.py:chain_migration_clusters`]
- `migration_timeline(db_path: Path, person_id: str) -> MigrationTimeline`: returns ordered migration events for a person. [`__init__.py:migration_timeline`]
- Map models: `MapEventItem`, `MapPlaceNode`, `MigrationStep`, `PersonTrajectory`, `MigrationCorridor`, `WorldMapData`. [`map_service.py:MapEventItem`, `map_service.py:WorldMapData`]
- `load_world_map_data(conn, min_year=None, max_year=None) -> WorldMapData`: builds map places/trajectories/corridors from DB rows. [`map_service.py:load_world_map_data`]
- Geocoding: `GeoCoordinate`, `fold_text`, `geocode_place(place_text)`. [`geocoder.py:GeoCoordinate`, `geocoder.py:fold_text`, `geocoder.py:geocode_place`]

## Invariants
- Geocoding normalizes text (accent fold/lowercase/punctuation cleanup) before matching gazetteer/country aliases. [`geocoder.py:fold_text`, `geocoder.py:geocode_place`]
- Map rows without resolvable coordinates are skipped. [`map_service.py:_resolve_row_coords`, `map_service.py:load_world_map_data`]
- Year filtering excludes events outside `min_year`/`max_year` bounds when provided. [`map_service.py:load_world_map_data`]
- Trajectories/corridors are derived from grouped person events and movement steps. [`map_service.py:_build_trajectories_and_corridors`]

## Side Effects
- Reads migration/place/event data from SQLite connections/paths. [`__init__.py:_extract_passengers`, `map_service.py:load_world_map_data`]
- No network geocoding; uses local in-code gazetteer data. [`geocoder.py:GENEALOGICAL_GAZETTEER`, `geocoder.py:geocode_place`]

## Verification
- Run: `pytest`

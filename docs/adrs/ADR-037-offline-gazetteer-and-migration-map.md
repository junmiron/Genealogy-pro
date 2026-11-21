# ADR-037: Pure Offline Historical Gazetteer and Migration Trajectory Projection

## Context

Genealogy Pro requires visualizing transatlantic migration corridors and geographic life trajectories (birth, baptism, residence, marriage, death) without depending on external cloud map APIs (such as Google Maps or Mapbox). Calling third-party geocoders leaks sensitive ancestor locations over the network, violates local-first privacy requirements, and fails in offline environments.

## Decision

1. **Local Historical Gazetteer (`migration/geocoder.py`):**
   - Implemented a curated offline gazetteer mapping historical provinces, ports of embarkation/debarkation, and partition-era municipalities across Europe and the Americas (Spain, Poland, Galicia, Italy, Argentina, United States).
   - Text normalization with diacritic folding (`fold_text`) matches diverse genealogical spelling variants.
2. **Equirectangular SVG Vector Cartography (`components/world-map-studio.tsx`):**
   - Pre-rendered vectorized continent paths and graticules rendered purely in SVG.
   - Coordinate transformation converts longitude/latitude into SVG canvas coordinates with pan, zoom, and bounding box calculations.
3. **Trajectory & Corridor Generation (`migration/map_service.py`):**
   - Life events for an ancestor are chronologically sequenced to compute personal displacement trajectories.
   - Intercontinental migration corridors aggregate flows (e.g. Poland ➔ Argentina, Italy ➔ Argentina, Spain ➔ Argentina).
   - Interactive era slider filters events chronologically.

## Consequences

- 100% offline operation with zero network dependencies.
- Zero API cost and zero data leakage.
- High-performance, animated visualization of historical family diaspora.

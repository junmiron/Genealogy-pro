# Biographical Timeline & World Migration Map

## Overview

Genealogy Pro integrates two rich, visual presentation surfaces designed to match and exceed the exploratory experience of MyHeritage, while running 100% locally with zero cloud dependencies.

---

## 1. Biographical Life-Story Timeline (`web/src/components/life-story-timeline.tsx`)

A chronological, card-based biographical narrative for individual ancestors:

### Key Features
- **Hero Ancestor Summary:** Avatar, complete lifespan (`1884 – 1952 (68 años)`), living person status badge (`🟢 Persona Viva`, `🕊️ Fallecido`, `⚪ Desconocido`), and total evidence count.
- **Dynamic Age Progression:** Automatically calculates age at every life event relative to the birth year (`Nacimiento (Edad 0)`, `A los 26 años`, `Defunción (a los 68 años)`).
- **Categorized Event Cards:** Custom icons and cards for Birth (👶), Baptism (⛪), Marriage (💍), Family Relations (👨‍👩‍👧), Residence & Census (🏡), Occupation (💼), Emigration/Ship Manifests (🚢), Death (🕊️), and Burial (🪦).
- **Genealogical Proof Standard (GPS) Assurances:** Displays confidence band badges (`PROVEN`, `HIGHLY_LIKELY`, `PROBABLE`, `POSSIBLE`) and witness counts.
- **Direct GPS Provenance Inspector:** Clicking `Ver Cadena GPS ↗` opens an overlay drawer showing the full cryptographic reasoning chain, transcription, gate conditions, and calculation components.
- **Direct Milestone Authoring:** Real-time modal to add new milestones (`POST /api/tree/authoring/milestones`) with automatic baseline evidence synthesis.

---

## 2. World Migration Map Studio (`web/src/components/world-map-studio.tsx`)

An interactive geographic visualization of ancestral migrations, diaspora, and settlement patterns:

### Key Features
- **Zero-Network Vector Cartography:** Equirectangular projection rendering offline SVG continents and graticule coordinates. No Google Maps, Mapbox, or external network calls.
- **Local-First Historical Gazetteer (`src/genealogy_pro/migration/geocoder.py`):** Resolves historical, partition-era, and provincial place names across Galicia/Spain, Poland, Italy, Argentina, and the US without internet access.
- **Animated Transatlantic Migration Arcs:** Curved quadratic bezier trajectories with flowing dashes representing diaspora movements across continents.
- **Chronological Era Slider:** Allows researchers to scrub across time (e.g. 1850 to 1950) to observe generational migration waves.
- **Ancestor Path Highlighting:** Isolate individual lineage trajectories (e.g. Stanislaw Lubieniecki's journey from Dryszczów/Tarnopol to Resistencia/Argentina).
- **Place Details Drawer:** Clicking any map pin reveals an inspector drawer listing all historical events recorded at that locality, with direct jump buttons to the person page or timeline.

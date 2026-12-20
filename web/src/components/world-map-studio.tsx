import { useEffect, useMemo, useState } from "react";
import {
  fetchWorldMapData,
  MapPlaceNode,
  MigrationCorridor,
  PersonTrajectory,
  WorldMapData,
} from "../lib/api";
import { useLocale } from "../lib/i18n";
import { eventWords } from "../lib/tree-format";

interface WorldMapStudioProps {
  personId?: string;
  personLabel?: string;
  onOpenPersonPage?: (personId: string) => void;
  onOpenTimeline?: (personId: string) => void;
}

// Equirectangular projection mapping: lon (-180..180) -> x (0..1000), lat (90..-90) -> y (0..500)
function project(lat: number, lng: number): { x: number; y: number } {
  // Clamp lat to valid bounds
  const clampedLat = Math.max(-85, Math.min(85, lat));
  const x = ((lng + 180) / 360) * 1000;
  const y = ((90 - clampedLat) / 180) * 500;
  return { x, y };
}

// SVG Vector Landmass paths representing the world continents (local-first offline)
const CONTINENTS_PATHS = [
  // North America
  "M 120 70 L 160 50 L 260 50 L 320 80 L 290 120 L 260 160 L 240 210 L 220 250 L 260 270 L 270 290 L 240 290 L 190 260 L 170 200 L 130 180 L 110 130 Z",
  // Greenland
  "M 340 40 L 400 35 L 430 65 L 390 100 L 350 90 Z",
  // South America
  "M 270 290 L 320 300 L 370 330 L 390 380 L 350 440 L 320 480 L 290 440 L 270 370 L 260 320 Z",
  // Europe
  "M 460 110 L 520 80 L 560 90 L 570 140 L 520 180 L 480 170 L 450 150 L 470 130 Z",
  // British Isles & Scandinavia
  "M 470 70 L 500 50 L 520 70 L 490 90 Z M 440 110 L 460 100 L 455 130 L 435 125 Z",
  // Africa
  "M 470 180 L 530 180 L 570 230 L 550 300 L 520 370 L 490 380 L 460 330 L 440 250 L 450 200 Z",
  // Asia
  "M 560 90 L 680 70 L 780 80 L 840 120 L 870 180 L 800 240 L 740 240 L 710 210 L 660 220 L 620 190 L 580 190 L 570 140 Z",
  // Indian Subcontinent
  "M 660 220 L 710 220 L 690 280 L 670 260 Z",
  // Australia & New Zealand
  "M 790 330 L 860 320 L 880 370 L 840 400 L 780 380 Z M 890 390 L 910 390 L 900 420 Z",
];

export function WorldMapStudio({
  personId = "",
  personLabel = "",
  onOpenPersonPage,
  onOpenTimeline,
}: WorldMapStudioProps) {
  const { t, locale } = useLocale();
  const [data, setData] = useState<WorldMapData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Filters; the person comes from the shell's shared context.
  const selectedPersonId = personId;
  const [eventTypeFilter, setEventTypeFilter] = useState("all");
  const [selectedYear, setSelectedYear] = useState<number | null>(null);

  // Selected Pin / Location Drawer
  const [selectedPlace, setSelectedPlace] = useState<MapPlaceNode | null>(null);

  // Pan & Zoom
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isPanning, setIsPanning] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });

  async function loadMap(personId?: string) {
    setLoading(true);
    setError("");
    try {
      const res = await fetchWorldMapData({ personId: personId || undefined });
      setData(res);
      if (res.summary.max_year) {
        setSelectedYear(res.summary.max_year);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t("map.loadError"));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadMap(selectedPersonId);
  }, [selectedPersonId]);

  // Pan interaction handlers
  function handleMouseDown(e: React.MouseEvent) {
    if (e.button !== 0) return;
    setIsPanning(true);
    setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
  }

  function handleMouseMove(e: React.MouseEvent) {
    if (!isPanning) return;
    setPan({
      x: e.clientX - dragStart.x,
      y: e.clientY - dragStart.y,
    });
  }

  function handleMouseUp() {
    setIsPanning(false);
  }

  function handleZoomIn() {
    setZoom((z) => Math.min(z + 0.5, 4));
  }

  function handleZoomOut() {
    setZoom((z) => Math.max(z - 0.5, 1));
  }

  function handleResetView() {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }

  // Filtered places and events
  const filteredPlaces = useMemo(() => {
    if (!data) return [];
    return data.places
      .map((p) => {
        const filteredEvents = p.events.filter((ev) => {
          if (eventTypeFilter !== "all" && !ev.event_type.toLowerCase().includes(eventTypeFilter)) {
            return false;
          }
          if (selectedYear !== null && ev.anchor_year !== null && ev.anchor_year > selectedYear) {
            return false;
          }
          return true;
        });
        return {
          ...p,
          filteredEvents,
          visibleCount: filteredEvents.length,
        };
      })
      .filter((p) => p.visibleCount > 0);
  }, [data, eventTypeFilter, selectedYear]);

  // Filtered corridors
  const filteredCorridors = useMemo(() => {
    if (!data) return [];
    return data.corridors.filter((c) => {
      if (selectedYear !== null) {
        const hasVisiblePerson = c.people_summary.some(
          (p) => p.year === null || p.year <= selectedYear
        );
        return hasVisiblePerson;
      }
      return true;
    });
  }, [data, selectedYear]);

  // Active Person Trajectory (if single ancestor selected)
  const activeTrajectory: PersonTrajectory | null = useMemo(() => {
    if (!data || !selectedPersonId) return null;
    return data.trajectories.find((t) => t.person_id === selectedPersonId) ?? null;
  }, [data, selectedPersonId]);

  function getCountryFlag(countryCode: string) {
    const flags: Record<string, string> = {
      AR: "🇦🇷",
      ES: "🇪🇸",
      PL: "🇵🇱",
      IT: "🇮🇹",
      US: "🇺🇸",
      DE: "🇩🇪",
      FR: "🇫🇷",
      GB: "🇬🇧",
      UY: "🇺🇾",
      BR: "🇧🇷",
      UA: "🇺🇦",
    };
    return flags[(countryCode || "").toUpperCase()] || "📍";
  }

  function getEventIcon(eventType: string) {
    const ev = eventType.toLowerCase();
    if (ev.includes("birth") || ev.includes("nacimiento")) {
      return t("map.filter.birth").trim().slice(0, 1).toUpperCase();
    }
    if (ev.includes("death") || ev.includes("defuncion")) {
      return t("map.filter.death").trim().slice(0, 1).toUpperCase();
    }
    if (ev.includes("marriage") || ev.includes("matrimonio")) {
      return t("map.filter.marriage").trim().slice(0, 1).toUpperCase();
    }
    if (ev.includes("residence") || ev.includes("censo")) {
      return t("map.filter.residence").trim().slice(0, 1).toUpperCase();
    }
    if (ev.includes("migration") || ev.includes("inmigra")) {
      return t("map.filter.migration").trim().slice(0, 1).toUpperCase();
    }
    return "•";
  }

  return (
    <section className="world-map-studio" aria-label={t("map.aria")}>
      {/* Top Controls Header */}
      <div className="map-header-bar">
        <div className="map-title-group">
          <h2>{t("map.title")}</h2>
          <p className="map-subtitle">{t("map.subtitle")}</p>
        </div>

        {/* Person context comes from the shell's one control; this view shows what it selected. */}
        <div className="map-selector-group">
          <span className="map-person-context">
            {t("map.lineage", {
              name: personLabel || selectedPersonId || t("map.allAncestors"),
            })}
          </span>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {loading && <div className="timeline-loading">{t("map.loading")}</div>}

      {/* Map Stats Banner */}
      {data && (
        <div className="map-summary-strip">
          <span className="strip-item">
            📍 <strong>{filteredPlaces.length}</strong> {t("map.places")}
          </span>
          <span className="strip-item">
            🚢 <strong>{filteredCorridors.length}</strong> {t("map.corridors")}
          </span>
          <span className="strip-item">
            🌐 <strong>{data.summary.countries.map(getCountryFlag).join(" ")}</strong> (
            {data.summary.countries.join(", ")})
          </span>
          {activeTrajectory && (
            <span className="strip-item highlight-trajectory">
              {t("map.trajectory", {
                name: activeTrajectory.person_name,
                count: activeTrajectory.steps.length,
              })}
            </span>
          )}
        </div>
      )}

      {/* Filter Toolbar */}
      <div className="map-toolbar">
        {/* Event Type Filter Pills */}
        <div className="event-filter-pills">
          <button
            type="button"
            className={`filter-pill ${eventTypeFilter === "all" ? "active" : ""}`}
            onClick={() => setEventTypeFilter("all")}
          >
            {t("map.filter.all")}
          </button>
          <button
            type="button"
            className={`filter-pill ${eventTypeFilter === "birth" ? "active" : ""}`}
            onClick={() => setEventTypeFilter("birth")}
          >
            {t("map.filter.birth")}
          </button>
          <button
            type="button"
            className={`filter-pill ${eventTypeFilter === "marriage" ? "active" : ""}`}
            onClick={() => setEventTypeFilter("marriage")}
          >
            {t("map.filter.marriage")}
          </button>
          <button
            type="button"
            className={`filter-pill ${eventTypeFilter === "residence" ? "active" : ""}`}
            onClick={() => setEventTypeFilter("residence")}
          >
            {t("map.filter.residence")}
          </button>
          <button
            type="button"
            className={`filter-pill ${eventTypeFilter === "migration" ? "active" : ""}`}
            onClick={() => setEventTypeFilter("migration")}
          >
            {t("map.filter.migration")}
          </button>
          <button
            type="button"
            className={`filter-pill ${eventTypeFilter === "death" ? "active" : ""}`}
            onClick={() => setEventTypeFilter("death")}
          >
            {t("map.filter.death")}
          </button>
        </div>

        {/* Chronological Era Slider */}
        {data?.summary.min_year && data?.summary.max_year && (
          <div className="era-slider-group">
            <span className="slider-label">{t("map.era")}</span>
            <input
              type="range"
              min={data.summary.min_year}
              max={data.summary.max_year}
              value={selectedYear ?? data.summary.max_year}
              onChange={(e) => setSelectedYear(parseInt(e.target.value, 10))}
            />
            <span className="year-indicator">{t("map.upTo", { year: selectedYear ?? "" })}</span>
            <button
              type="button"
              className="btn-reset-era"
              onClick={() => setSelectedYear(data.summary.max_year)}
            >
              {t("map.showAll")}
            </button>
          </div>
        )}

        {/* Zoom & Pan Controls */}
        <div className="zoom-controls">
          <button type="button" onClick={handleZoomIn} title={t("map.zoomIn")}>
            ➕
          </button>
          <button type="button" onClick={handleZoomOut} title={t("map.zoomOut")}>
            ➖
          </button>
          <button type="button" onClick={handleResetView} title={t("map.resetView")}>
            ⟲
          </button>
          <span className="zoom-level">{(zoom * 100).toFixed(0)}%</span>
        </div>
      </div>

      {/* SVG Interactive Canvas */}
      <div
        className="map-viewport"
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        style={{ cursor: isPanning ? "grabbing" : "grab" }}
      >
        <svg
          viewBox="0 0 1000 500"
          className="world-map-svg"
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
            transformOrigin: "center center",
          }}
        >
          <defs>
            {/* Ocean & Atmosphere Gradients */}
            <radialGradient id="oceanGrad" cx="50%" cy="50%" r="75%">
              <stop offset="0%" stopColor="#1e293b" />
              <stop offset="100%" stopColor="#0f172a" />
            </radialGradient>

            {/* Migration Arc Gradient */}
            <linearGradient id="migrationFlowGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.85" />
              <stop offset="50%" stopColor="#fbbf24" stopOpacity="0.95" />
              <stop offset="100%" stopColor="#22c55e" stopOpacity="0.85" />
            </linearGradient>

            {/* Marker Arrow */}
            <marker
              id="arrowHead"
              viewBox="0 0 10 10"
              refX="6"
              refY="5"
              markerWidth="4"
              markerHeight="4"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#fbbf24" />
            </marker>
          </defs>

          {/* Ocean Background */}
          <rect width="1000" height="500" fill="url(#oceanGrad)" />

          {/* Graticule Grid Lines (Equator, Meridians) */}
          <g className="graticule-lines" stroke="#334155" strokeWidth="0.5" strokeDasharray="3,3">
            <line x1="0" y1="250" x2="1000" y2="250" /> {/* Equator */}
            <line x1="0" y1="125" x2="1000" y2="125" /> {/* 45 N */}
            <line x1="0" y1="375" x2="1000" y2="375" /> {/* 45 S */}
            <line x1="500" y1="0" x2="500" y2="500" /> {/* Prime Meridian */}
            <line x1="250" y1="0" x2="250" y2="500" /> {/* -90 Lon */}
            <line x1="750" y1="0" x2="750" y2="500" /> {/* +90 Lon */}
          </g>

          {/* Continent Landmasses */}
          <g className="continents-layer" fill="#1e293b" stroke="#475569" strokeWidth="0.75">
            {CONTINENTS_PATHS.map((d, idx) => (
              <path key={idx} d={d} />
            ))}
          </g>

          {/* Migration Corridors (Curved Arcs) */}
          <g className="migration-corridors-layer">
            {filteredCorridors.map((c: MigrationCorridor) => {
              const p1 = project(c.origin_lat, c.origin_lng);
              const p2 = project(c.dest_lat, c.dest_lng);
              // Midpoint calculation with parabolic curve offset
              const midX = (p1.x + p2.x) / 2;
              const midY = Math.min(p1.y, p2.y) - Math.abs(p1.x - p2.x) * 0.18;
              const pathD = `M ${p1.x} ${p1.y} Q ${midX} ${midY} ${p2.x} ${p2.y}`;

              return (
                <g key={c.id} className="corridor-group">
                  {/* Outer glow stroke */}
                  <path
                    d={pathD}
                    fill="none"
                    stroke="#38bdf8"
                    strokeWidth={Math.min(c.person_count * 2.5 + 1.5, 6)}
                    strokeOpacity="0.3"
                  />
                  {/* Animated dashed path */}
                  <path
                    d={pathD}
                    fill="none"
                    stroke="url(#migrationFlowGrad)"
                    strokeWidth={Math.min(c.person_count * 1.5 + 1, 4)}
                    strokeDasharray="6,4"
                    className="animated-flow-line"
                    markerEnd="url(#arrowHead)"
                  />
                </g>
              );
            })}
          </g>

          {/* Ancestor Personal Trajectory (if single ancestor selected) */}
          {activeTrajectory && (
            <g className="personal-trajectory-layer">
              {activeTrajectory.steps.map((st, sidx) => {
                const sp1 = project(st.from_lat, st.from_lng);
                const sp2 = project(st.to_lat, st.to_lng);
                const smidX = (sp1.x + sp2.x) / 2;
                const smidY = Math.min(sp1.y, sp2.y) - 30;
                const sPathD = `M ${sp1.x} ${sp1.y} Q ${smidX} ${smidY} ${sp2.x} ${sp2.y}`;
                return (
                  <path
                    key={sidx}
                    d={sPathD}
                    fill="none"
                    stroke="#ec4899"
                    strokeWidth="3"
                    strokeDasharray="4,2"
                    markerEnd="url(#arrowHead)"
                  />
                );
              })}
            </g>
          )}

          {/* Place Nodes (Pins) */}
          <g className="places-layer">
            {filteredPlaces.map((place) => {
              const pt = project(place.latitude, place.longitude);
              const radius = Math.min(6 + place.visibleCount * 1.5, 16);
              const isSelected = selectedPlace?.id === place.id;

              return (
                <g
                  key={place.id}
                  className={`place-marker-group ${isSelected ? "selected" : ""}`}
                  transform={`translate(${pt.x}, ${pt.y})`}
                  onClick={(e) => {
                    e.stopPropagation();
                    setSelectedPlace(place);
                  }}
                >
                  {/* Pulsing ring */}
                  <circle
                    r={radius + 4}
                    fill="#38bdf8"
                    fillOpacity="0.25"
                    className="pulse-ring"
                  />
                  {/* Center Node */}
                  <circle
                    r={radius}
                    fill={isSelected ? "#ec4899" : "#3b82f6"}
                    stroke="#ffffff"
                    strokeWidth="1.5"
                    className="marker-circle"
                  />
                  {/* Event Count Label */}
                  <text
                    textAnchor="middle"
                    dy="3"
                    fill="#ffffff"
                    fontSize="9"
                    fontWeight="bold"
                    pointerEvents="none"
                  >
                    {place.visibleCount}
                  </text>
                  {/* Place Name Label on hover */}
                  <text
                    textAnchor="middle"
                    dy={-(radius + 4)}
                    fill="#f8fafc"
                    fontSize="9.5"
                    fontWeight="600"
                    className="place-svg-label"
                  >
                    {getCountryFlag(place.country_code)} {place.label}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>
      </div>

      {/* Prominent Corridors Quick Filter Strip */}
      {data && data.corridors.length > 0 && (
        <div className="corridors-bar">
          <span className="corridors-label">{t("map.mainCorridors")}</span>
          <div className="corridor-pills">
            {data.corridors.slice(0, 5).map((cor) => (
              <button
                key={cor.id}
                type="button"
                className="corridor-btn"
                onClick={() => {
                  const pt = project(cor.dest_lat, cor.dest_lng);
                  setPan({ x: 500 - pt.x, y: 250 - pt.y });
                  setZoom(2);
                }}
              >
                {getCountryFlag(cor.origin_country)} {cor.origin_name} ➔{" "}
                {getCountryFlag(cor.dest_country)} {cor.dest_name} (
                <strong>{cor.person_count}</strong>)
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Slide-over Location Inspector Drawer */}
      {selectedPlace && (
        <div className="location-drawer-overlay" onClick={() => setSelectedPlace(null)}>
          <div
            className="location-drawer-content"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="drawer-header">
              <div className="location-title-group">
                <h3>
                  {getCountryFlag(selectedPlace.country_code)} {selectedPlace.label}
                </h3>
                <span className="coords-subtitle">
                  {selectedPlace.latitude.toFixed(4)}°, {selectedPlace.longitude.toFixed(4)}° ·{" "}
                  {t("map.events", { count: selectedPlace.events.length })}
                </span>
              </div>
              <button
                type="button"
                className="btn-modal-close"
                onClick={() => setSelectedPlace(null)}
                aria-label={t("dialog.close")}
              >
                ✕
              </button>
            </div>

            <div className="location-events-list">
              <h4>{t("map.placeEvents")}</h4>
              <ul>
                {selectedPlace.events.map((ev) => (
                  <li key={ev.claim_id} className="loc-event-item">
                    <div className="event-icon-box">{getEventIcon(ev.event_type)}</div>
                    <div className="event-details">
                      <strong>{ev.person_name}</strong>
                      <span className="event-tag">
                        {eventWords(ev.event_type, locale).toUpperCase()} ·{" "}
                        {ev.date_str || (ev.anchor_year ? t("map.year", { year: ev.anchor_year }) : t("map.unknownDate"))}
                      </span>
                    </div>
                    <div className="event-actions">
                      {onOpenPersonPage && (
                        <button
                          type="button"
                          className="btn-event-action"
                          onClick={() => {
                            setSelectedPlace(null);
                            onOpenPersonPage(ev.person_id);
                          }}
                        >
                          {t("nav.personTab")}
                        </button>
                      )}
                      {onOpenTimeline && (
                        <button
                          type="button"
                          className="btn-event-action"
                          onClick={() => {
                            setSelectedPlace(null);
                            onOpenTimeline(ev.person_id);
                          }}
                        >
                          {t("map.chronology")}
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

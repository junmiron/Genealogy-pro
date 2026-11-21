import { useEffect, useMemo, useState } from "react";
import {
  addPersonMilestone,
  Chain,
  fetchChain,
  fetchPersonPage,
  PersonPage,
  TimelineEntry,
} from "../lib/api";
import { bandWords, witnessWords } from "../lib/tree-format";
import { ChainPanel } from "./chain-panel";

interface LifeStoryTimelineProps {
  initialPersonId?: string;
  knownPeople?: { id: string; label: string }[];
  onOpenPersonPage?: (personId: string) => void;
  onOpenTree?: (personId: string) => void;
}

export function LifeStoryTimeline({
  initialPersonId,
  knownPeople = [],
  onOpenTree,
}: LifeStoryTimelineProps) {
  const [selectedPersonId, setSelectedPersonId] = useState(initialPersonId || "");
  const [page, setPage] = useState<PersonPage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Filter state: 'all' | 'vitals' | 'undated' | 'rejected'
  const [filterMode, setFilterMode] = useState<"all" | "vitals" | "undated" | "rejected">("all");

  // Add Milestone Modal State
  const [showAddModal, setShowAddModal] = useState(false);
  const [newEventType, setNewEventType] = useState("residence");
  const [newEventDate, setNewEventDate] = useState("");
  const [newEventValue, setNewEventValue] = useState("");
  const [savingMilestone, setSavingMilestone] = useState(false);
  const [milestoneError, setMilestoneError] = useState("");

  // Chain Drawer State
  const [activeChain, setActiveChain] = useState<Chain | null>(null);
  const [chainLoading, setChainLoading] = useState(false);
  const [chainError, setChainError] = useState("");

  useEffect(() => {
    if (!selectedPersonId && knownPeople.length > 0) {
      setSelectedPersonId(knownPeople[0].id);
    }
  }, [knownPeople, selectedPersonId]);

  useEffect(() => {
    if (initialPersonId) {
      setSelectedPersonId(initialPersonId);
    }
  }, [initialPersonId]);

  useEffect(() => {
    if (!selectedPersonId) return;
    loadPerson(selectedPersonId);
  }, [selectedPersonId]);

  async function loadPerson(id: string) {
    setLoading(true);
    setError("");
    setActiveChain(null);
    try {
      const data = await fetchPersonPage(id);
      setPage(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error cargando cronología del ancestro");
      setPage(null);
    } finally {
      setLoading(false);
    }
  }

  async function handleOpenChain(claimId: string) {
    setChainLoading(true);
    setChainError("");
    try {
      const c = await fetchChain(claimId);
      setActiveChain(c);
    } catch (err) {
      setChainError(err instanceof Error ? err.message : "Error cargando cadena de evidencia GPS");
    } finally {
      setChainLoading(false);
    }
  }

  async function handleAddMilestone(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedPersonId) return;
    setSavingMilestone(true);
    setMilestoneError("");
    try {
      await addPersonMilestone({
        person_id: selectedPersonId,
        event_type: newEventType,
        event_date: newEventDate.trim() || undefined,
        value: newEventValue.trim() || undefined,
      });
      setShowAddModal(false);
      setNewEventDate("");
      setNewEventValue("");
      await loadPerson(selectedPersonId);
    } catch (err) {
      setMilestoneError(err instanceof Error ? err.message : "Error guardando hito");
    } finally {
      setSavingMilestone(false);
    }
  }

  // Helper to determine icon and title
  function getEventMeta(event: string) {
    const ev = event.toLowerCase();
    if (ev.includes("birth") || ev.includes("nacimiento")) {
      return { icon: "👶", title: "Nacimiento", vital: true };
    }
    if (ev.includes("baptism") || ev.includes("bautismo")) {
      return { icon: "⛪", title: "Bautismo", vital: true };
    }
    if (ev.includes("death") || ev.includes("defuncion") || ev.includes("fallecimiento")) {
      return { icon: "🕊️", title: "Defunción", vital: true };
    }
    if (ev.includes("burial") || ev.includes("sepultura")) {
      return { icon: "🪦", title: "Sepultura", vital: true };
    }
    if (ev.includes("marriage") || ev.includes("matrimonio")) {
      return { icon: "💍", title: "Matrimonio", vital: true };
    }
    if (ev.includes("residence") || ev.includes("censo")) {
      return { icon: "🏡", title: "Residencia / Censo", vital: true };
    }
    if (ev.includes("occupation") || ev.includes("profesion")) {
      return { icon: "💼", title: "Ocupación / Oficio", vital: false };
    }
    if (ev.includes("migration") || ev.includes("emigra") || ev.includes("inmigra")) {
      return { icon: "🚢", title: "Emigración / Llegada", vital: true };
    }
    if (ev.includes("parent_child") || ev.includes("parent")) {
      return { icon: "👨‍👩‍👧", title: "Vínculo Familiar", vital: true };
    }
    if (ev.includes("name")) {
      return { icon: "🔤", title: "Variante de Nombre", vital: false };
    }
    return { icon: "📜", title: event, vital: false };
  }

  const birthYear = page?.person.birth_year ?? null;

  // Filtered timeline entries
  const visibleEntries = useMemo(() => {
    if (!page) return [];
    if (filterMode === "undated") return page.timeline.undated;
    if (filterMode === "rejected") return page.timeline.rejected;
    if (filterMode === "vitals") {
      return page.timeline.entries.filter((entry) => getEventMeta(entry.event).vital);
    }
    return page.timeline.entries;
  }, [page, filterMode]);

  function computeAgeText(anchorYear: number | null, isBirth: boolean, isDeath: boolean): string {
    if (isBirth) return "Nacimiento (Edad 0)";
    if (anchorYear !== null && birthYear !== null && anchorYear >= birthYear) {
      const age = anchorYear - birthYear;
      return isDeath ? `Defunción (a los ${age} años)` : `A los ${age} años`;
    }
    if (isDeath) return "Defunción";
    return anchorYear !== null ? `Año ${anchorYear}` : "Fecha estimada";
  }

  function getBandBadgeClass(band: string | null) {
    const b = (band ?? "").toUpperCase();
    if (b === "PROVEN") return "band-badge badge-proven";
    if (b === "HIGHLY_LIKELY") return "band-badge badge-likely";
    if (b === "PROBABLE") return "band-badge badge-probable";
    return "band-badge badge-possible";
  }

  return (
    <section className="life-story-timeline-root" aria-label="biographical timeline">
      {/* Top Controls & Selector */}
      <div className="timeline-header-bar">
        <div className="timeline-title-area">
          <h2>📅 Línea de Tiempo Biográfica (MyHeritage Style)</h2>
          <p className="timeline-subtitle">
            Cronología de vida continua con cálculo de edades, hitos vitales, y verificación GPS en cada evento.
          </p>
        </div>

        <div className="person-picker-group">
          <label htmlFor="timeline-person-select">Seleccionar Ancestro:</label>
          <select
            id="timeline-person-select"
            value={selectedPersonId}
            onChange={(e) => setSelectedPersonId(e.target.value)}
          >
            {knownPeople.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label} [{p.id.slice(0, 10)}]
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn-add-milestone"
            onClick={() => setShowAddModal(true)}
            disabled={!page}
          >
            + Agregar Hito Vital
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {loading && <div className="timeline-loading">Cargando cronología de vida...</div>}

      {page && (
        <>
          {/* Person Hero Header Card */}
          <div className="timeline-person-hero">
            <div className="hero-avatar">
              {page.person.sex === "M" ? "👨" : page.person.sex === "F" ? "👩" : "👤"}
            </div>
            <div className="hero-info">
              <h3 className="hero-name">{page.person.label || page.person.normalized_name}</h3>
              <div className="hero-lifespan">
                {page.person.birth_year ? page.person.birth_year : "¿?"} —{" "}
                {page.person.death_year ? page.person.death_year : "¿?"}
                {page.person.birth_year && page.person.death_year && (
                  <span className="lifespan-duration">
                    {" "}
                    ({page.person.death_year - page.person.birth_year} años)
                  </span>
                )}
              </div>
              <div className="hero-meta-pills">
                <span className={`pill-living pill-${page.living.status.replace(/\s+/g, "-")}`}>
                  {page.living.status === "living"
                    ? "🟢 Persona Viva"
                    : page.living.status === "not living"
                    ? "🕊️ Fallecido"
                    : "⚪ Estado Desconocido"}
                </span>
                <span className="pill-witnesses">
                  📄 {page.timeline.witness_count} extracto(s) documental(es)
                </span>
                <span className="pill-milestones">
                  ⭐ {page.timeline.entries.length} hitos cronológicos
                </span>
              </div>
            </div>
            {onOpenTree && (
              <div className="hero-actions">
                <button
                  type="button"
                  className="btn-tree-link"
                  onClick={() => onOpenTree(page.person.id)}
                >
                  🌳 Ver en Árbol
                </button>
              </div>
            )}
          </div>

          {/* Filter Pills */}
          <div className="timeline-filters">
            <button
              type="button"
              className={`filter-pill ${filterMode === "all" ? "active" : ""}`}
              onClick={() => setFilterMode("all")}
            >
              🌟 Todos los Hitos ({page.timeline.entries.length})
            </button>
            <button
              type="button"
              className={`filter-pill ${filterMode === "vitals" ? "active" : ""}`}
              onClick={() => setFilterMode("vitals")}
            >
              👶 Hitos Vitales ({page.timeline.entries.filter((e) => getEventMeta(e.event).vital).length})
            </button>
            <button
              type="button"
              className={`filter-pill ${filterMode === "undated" ? "active" : ""}`}
              onClick={() => setFilterMode("undated")}
            >
              ❓ Hechos Sin Fecha ({page.timeline.undated.length})
            </button>
            <button
              type="button"
              className={`filter-pill ${filterMode === "rejected" ? "active" : ""}`}
              onClick={() => setFilterMode("rejected")}
            >
              🚫 Descartados ({page.timeline.rejected.length})
            </button>
          </div>

          {/* Main Visual Vertical Timeline */}
          <div className="vertical-timeline-container">
            <div className="timeline-spine" />

            {visibleEntries.length === 0 ? (
              <div className="timeline-empty-notice">
                <p>No se encontraron eventos para esta categoría de filtro.</p>
              </div>
            ) : (
              visibleEntries.map((entry: TimelineEntry, idx: number) => {
                const meta = getEventMeta(entry.event);
                const isBirth = entry.event.toLowerCase().includes("birth");
                const isDeath = entry.event.toLowerCase().includes("death");
                const ageText = computeAgeText(entry.anchor_year, isBirth, isDeath);

                return (
                  <div key={entry.claim_id || idx} className="timeline-row">
                    {/* Spine Node / Age Badge */}
                    <div className="timeline-node-wrapper">
                      <div className="node-icon-circle">{meta.icon}</div>
                      <div className="node-age-label">{ageText}</div>
                    </div>

                    {/* Milestone Card */}
                    <div className="timeline-card">
                      <div className="card-top-bar">
                        <span className="event-type-badge">
                          {meta.icon} {meta.title}
                        </span>
                        <span className="event-date-written">
                          {entry.as_written || (entry.anchor_year ? `Año ${entry.anchor_year}` : "Fecha no indicada")}
                        </span>
                      </div>

                      {entry.value && (
                        <div className="card-location">
                          <span className="location-pin">📍</span> {entry.value}
                        </div>
                      )}

                      <div className="card-evidence-bar">
                        <span className={getBandBadgeClass(entry.band)}>
                          {bandWords(entry.band).toUpperCase()}
                        </span>
                        <span className="witness-counter">
                          {witnessWords(entry.evidence_count)}
                        </span>
                        <button
                          type="button"
                          className="btn-chain-trigger"
                          onClick={() => handleOpenChain(entry.claim_id)}
                        >
                          Ver Cadena GPS ↗
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </>
      )}

      {/* Add Milestone Modal */}
      {showAddModal && (
        <div className="modal-overlay" role="dialog" aria-modal="true">
          <div className="modal-content-card">
            <div className="modal-header">
              <h3>➕ Agregar Hito Vital a la Cronología</h3>
              <button
                type="button"
                className="btn-modal-close"
                onClick={() => setShowAddModal(false)}
              >
                ✕
              </button>
            </div>

            {milestoneError && <div className="error-banner">{milestoneError}</div>}

            <form onSubmit={handleAddMilestone} className="add-milestone-form">
              <label>
                <span>Tipo de Hito / Evento:</span>
                <select
                  value={newEventType}
                  onChange={(e) => setNewEventType(e.target.value)}
                >
                  <option value="birth">👶 Nacimiento</option>
                  <option value="baptism">⛪ Bautismo</option>
                  <option value="marriage">💍 Matrimonio</option>
                  <option value="residence">🏡 Residencia / Domicilio</option>
                  <option value="occupation">💼 Profesión / Oficio</option>
                  <option value="migration">🚢 Emigración / Barco</option>
                  <option value="death">🕊️ Defunción / Fallecimiento</option>
                  <option value="burial">🪦 Sepultura</option>
                  <option value="name_variant">🔤 Variante de Nombre</option>
                </select>
              </label>

              <label>
                <span>Fecha (según documento o aprox.):</span>
                <input
                  type="text"
                  placeholder="ej. 14 de Mayo de 1884, hacia 1910, ABT 1925"
                  value={newEventDate}
                  onChange={(e) => setNewEventDate(e.target.value)}
                />
              </label>

              <label>
                <span>Lugar o Detalle Documental:</span>
                <input
                  type="text"
                  placeholder="ej. Génova, Liguria, Italia / Barco Tomaso di Savoia / Sastre"
                  value={newEventValue}
                  onChange={(e) => setNewEventValue(e.target.value)}
                />
              </label>

              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-cancel"
                  onClick={() => setShowAddModal(false)}
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={savingMilestone}
                >
                  {savingMilestone ? "Guardando hito..." : "Guardar en Cronología"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* GPS Chain Inspector Drawer */}
      {activeChain && (
        <div className="chain-drawer-overlay" onClick={() => setActiveChain(null)}>
          <div
            className="chain-drawer-content"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="drawer-header">
              <h3>🛡️ Cadena de Evidencia GPS (Genealogical Proof Standard)</h3>
              <button
                type="button"
                className="btn-modal-close"
                onClick={() => setActiveChain(null)}
              >
                ✕ Cerrar
              </button>
            </div>
            {chainLoading && <p>Cargando trazabilidad GPS...</p>}
            {chainError && <div className="error-banner">{chainError}</div>}
            <ChainPanel chain={activeChain} />
          </div>
        </div>
      )}
    </section>
  );
}

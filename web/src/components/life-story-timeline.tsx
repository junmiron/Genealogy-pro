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
import { useLocale } from "../lib/i18n";
import { ChainPanel } from "./chain-panel";

interface LifeStoryTimelineProps {
  personId?: string;
  personLabel?: string;
  onOpenPersonPage?: (personId: string) => void;
  onOpenTree?: (personId: string) => void;
}

export function LifeStoryTimeline({
  personId = "",
  personLabel = "",
  onOpenTree,
}: LifeStoryTimelineProps) {
  const { t, locale } = useLocale();
  const selectedPersonId = personId;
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
      setError(err instanceof Error ? err.message : t("life.loadError"));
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
      setChainError(err instanceof Error ? err.message : t("life.chainError"));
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
      setMilestoneError(err instanceof Error ? err.message : t("life.milestoneError"));
    } finally {
      setSavingMilestone(false);
    }
  }

  // Helper to determine icon and title. The monogram keeps the timeline quiet and legible.
  function getEventMeta(event: string) {
    const ev = event.toLowerCase();
    const title = (() => {
      if (ev.includes("birth") || ev.includes("nacimiento")) return t("life.event.birth");
      if (ev.includes("baptism") || ev.includes("bautismo")) return t("life.event.baptism");
      if (ev.includes("death") || ev.includes("defuncion") || ev.includes("fallecimiento"))
        return t("life.event.death");
      if (ev.includes("burial") || ev.includes("sepultura")) return t("life.event.burial");
      if (ev.includes("marriage") || ev.includes("matrimonio")) return t("life.event.marriage");
      if (ev.includes("residence") || ev.includes("censo")) return t("life.event.residence");
      if (ev.includes("occupation") || ev.includes("profesion")) return t("life.event.occupation");
      if (ev.includes("migration") || ev.includes("emigra") || ev.includes("inmigra"))
        return t("life.event.migration");
      if (ev.includes("parent_child") || ev.includes("parent")) return t("life.event.parent");
      if (ev.includes("name")) return t("life.event.name");
      return event;
    })();
    const vital =
      !ev.includes("occupation") &&
      !ev.includes("profesion") &&
      !ev.includes("name") &&
      !(title === event);
    return { icon: (title.trim()[0] ?? "•").toUpperCase(), title, vital };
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
    if (isBirth) return t("life.ageBirth");
    if (anchorYear !== null && birthYear !== null && anchorYear >= birthYear) {
      const age = anchorYear - birthYear;
      return isDeath ? t("life.ageDeathAt", { age }) : t("life.ageAt", { age });
    }
    if (isDeath) return t("life.deathWord");
    return anchorYear !== null ? t("life.year", { year: anchorYear }) : t("life.estimatedDate");
  }

  function getBandBadgeClass(band: string | null) {
    const b = (band ?? "").toUpperCase();
    if (b === "PROVEN") return "band-badge badge-proven";
    if (b === "HIGHLY_LIKELY") return "band-badge badge-likely";
    if (b === "PROBABLE") return "band-badge badge-probable";
    return "band-badge badge-possible";
  }

  return (
    <section className="life-story-timeline-root" aria-label={t("life.aria")}>
      {/* Top Controls & Selector */}
      <div className="timeline-header-bar">
        <div className="timeline-title-area">
          <h2>{t("life.title")}</h2>
          <p className="timeline-subtitle">{t("life.subtitle")}</p>
        </div>

        <div className="person-picker-group">
          {/* The shell's person control owns selection; this view only reads the context. */}
          <span className="person-context-label">
            {t("life.ancestor", {
              name: personLabel || selectedPersonId || t("life.noneSelected"),
            })}
          </span>
          <button
            type="button"
            className="btn-add-milestone"
            onClick={() => setShowAddModal(true)}
            disabled={!page}
          >
            {t("life.addMilestone")}
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {loading && <div className="timeline-loading">{t("life.loading")}</div>}

      {page && (
        <>
          {/* Person Hero Header Card */}
          <div className="timeline-person-hero">
            <div className="hero-avatar">
              {(page.person.label || page.person.normalized_name || "?")
                .replace(/\//g, " ")
                .split(/[\s,]+/)
                .filter(Boolean)
                .slice(0, 2)
                .map((part) => part[0]?.toUpperCase() ?? "")
                .join("")}
            </div>
            <div className="hero-info">
              <h3 className="hero-name">{page.person.label || page.person.normalized_name}</h3>
              <div className="hero-lifespan">
                {page.person.birth_year !== null ? page.person.birth_year : "?"} –{" "}
                {page.person.death_year !== null ? page.person.death_year : "?"}
                {page.person.birth_year && page.person.death_year && (
                  <span className="lifespan-duration">
                    {" "}
                    ({t("life.years", { count: page.person.death_year - page.person.birth_year })})
                  </span>
                )}
              </div>
              <div className="hero-meta-pills">
                <span className={`pill-living pill-${page.living.status.replace(/\s+/g, "-")}`}>
                  {page.living.status === "living"
                    ? t("life.living")
                    : page.living.status === "not living"
                    ? t("life.deceased")
                    : t("life.unknownLiving")}
                </span>
                <span className="pill-witnesses">
                  {t("life.extracts", { count: page.timeline.witness_count })}
                </span>
                <span className="pill-milestones">
                  {t("life.milestones", { count: page.timeline.entries.length })}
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
                  {t("life.openTree")}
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
              {t("life.all", { count: page.timeline.entries.length })}
            </button>
            <button
              type="button"
              className={`filter-pill ${filterMode === "vitals" ? "active" : ""}`}
              onClick={() => setFilterMode("vitals")}
            >
              {t("life.vitals", {
                count: page.timeline.entries.filter((e) => getEventMeta(e.event).vital).length,
              })}
            </button>
            <button
              type="button"
              className={`filter-pill ${filterMode === "undated" ? "active" : ""}`}
              onClick={() => setFilterMode("undated")}
            >
              {t("life.undated", { count: page.timeline.undated.length })}
            </button>
            <button
              type="button"
              className={`filter-pill ${filterMode === "rejected" ? "active" : ""}`}
              onClick={() => setFilterMode("rejected")}
            >
              {t("life.rejected", { count: page.timeline.rejected.length })}
            </button>
          </div>

          {/* Main Visual Vertical Timeline */}
          <div className="vertical-timeline-container">
            <div className="timeline-spine" />

            {visibleEntries.length === 0 ? (
              <div className="timeline-empty-notice">
                <p>{t("life.empty")}</p>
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
                          {entry.as_written ||
                            (entry.anchor_year
                              ? t("life.year", { year: entry.anchor_year })
                              : t("life.noDate"))}
                        </span>
                      </div>

                      {entry.value && (
                        <div className="card-location"> {entry.value}
                        </div>
                      )}

                      <div className="card-evidence-bar">
                        <span className={getBandBadgeClass(entry.band)}>
                          {bandWords(entry.band, locale).toUpperCase()}
                        </span>
                        <span className="witness-counter">
                          {witnessWords(entry.evidence_count, locale)}
                        </span>
                        <button
                          type="button"
                          className="btn-chain-trigger"
                          onClick={() => handleOpenChain(entry.claim_id)}
                        >
                          {t("life.openChain")}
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
              <h3>{t("life.addTitle")}</h3>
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
                <span>{t("life.eventType")}</span>
                <select
                  value={newEventType}
                  onChange={(e) => setNewEventType(e.target.value)}
                >
                  <option value="birth">{t("life.option.birth")}</option>
                  <option value="baptism">{t("life.option.baptism")}</option>
                  <option value="marriage">{t("life.option.marriage")}</option>
                  <option value="residence">{t("life.option.residence")}</option>
                  <option value="occupation">{t("life.option.occupation")}</option>
                  <option value="migration">{t("life.option.migration")}</option>
                  <option value="death">{t("life.option.death")}</option>
                  <option value="burial">{t("life.option.burial")}</option>
                  <option value="name_variant">{t("life.option.name")}</option>
                </select>
              </label>

              <label>
                <span>{t("life.dateLabel")}</span>
                <input
                  type="text"
                  placeholder={t("life.datePlaceholder")}
                  value={newEventDate}
                  onChange={(e) => setNewEventDate(e.target.value)}
                />
              </label>

              <label>
                <span>{t("life.valueLabel")}</span>
                <input
                  type="text"
                  placeholder={t("life.valuePlaceholder")}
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
                  {t("dialog.cancel")}
                </button>
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={savingMilestone}
                >
                  {savingMilestone ? t("life.saving") : t("life.save")}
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
              <h3>{t("life.chainTitle")}</h3>
              <button
                type="button"
                className="btn-modal-close"
                onClick={() => setActiveChain(null)}
              >
                ✕ {t("dialog.close")}
              </button>
            </div>
            {chainLoading && <p>{t("life.chainLoading")}</p>}
            {chainError && <div className="error-banner">{chainError}</div>}
            <ChainPanel chain={activeChain} />
          </div>
        </div>
      )}
    </section>
  );
}

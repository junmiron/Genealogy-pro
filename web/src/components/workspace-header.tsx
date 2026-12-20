import { useEffect, useState } from "react";
import {
  activateWorkspaceTree,
  createWorkspaceTree,
  deleteWorkspaceTree,
  fetchWorkspaceTrees,
  WorkspaceTree,
} from "../lib/api";
import { GedcomStudioModal } from "./gedcom-studio-modal";
import { ConfirmDialog, Dialog } from "./dialog";
import { AiSetupDialog } from "./setup-wizard";
import { DESTINATION_ORDER, DESTINATIONS, destinationOf } from "../lib/routes";
import { useLocale, type MessageKey } from "../lib/i18n";

interface WorkspaceHeaderProps {
  activeTab: string;
  onSelectTab: (tabId: string) => void;
  onTreeChanged?: () => void;
}

const AVAILABLE_PACKS: Array<{ id: string; label: MessageKey; desc: MessageKey }> = [
  { id: "all", label: "header.pack.all.label", desc: "header.pack.all.desc" },
  { id: "ar", label: "header.pack.ar.label", desc: "header.pack.ar.desc" },
  { id: "es", label: "header.pack.es.label", desc: "header.pack.es.desc" },
  { id: "it", label: "header.pack.it.label", desc: "header.pack.it.desc" },
  { id: "pl", label: "header.pack.pl.label", desc: "header.pack.pl.desc" },
  { id: "us", label: "header.pack.us.label", desc: "header.pack.us.desc" },
];

const SECTION_LABELS: Record<string, MessageKey> = {
  tree: "nav.section.tree",
  timeline: "nav.section.timeline",
  "world-map": "nav.section.world-map",
  coherence: "nav.section.coherence",
  "deep-research": "nav.section.deep-research",
  research: "nav.section.research",
  sources: "nav.section.sources",
  discovery: "nav.section.discovery",
  ingest: "nav.section.ingest",
  review: "nav.section.review",
  "ai-status": "nav.section.ai-status",
  dashboard: "nav.section.dashboard",
};

function BrandMark() {
  return (
    <span className="brand-logo" aria-hidden="true">
      <svg viewBox="0 0 32 32" width="30" height="30" fill="none">
        <rect width="32" height="32" rx="9" fill="currentColor" opacity="0.12" />
        <path
          d="M16 24V12M16 17c-4.5 0-7-2.4-7-6 4.2 0 7 2.4 7 6Zm0-3c4.2 0 7-2.4 7-6-4.5 0-7 2.4-7 6Z"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  );
}

export function WorkspaceHeader({
  activeTab,
  onSelectTab,
  onTreeChanged,
}: WorkspaceHeaderProps) {
  const { t, locale, setLocale } = useLocale();
  const [trees, setTrees] = useState<WorkspaceTree[]>([]);
  const [activeTree, setActiveTree] = useState<WorkspaceTree | null>(null);
  const [isCreatingTree, setIsCreatingTree] = useState(false);
  const [confirmDeleteTree, setConfirmDeleteTree] = useState<WorkspaceTree | null>(null);
  const [isGedcomModalOpen, setIsGedcomModalOpen] = useState(false);
  const [isAiSettingsOpen, setIsAiSettingsOpen] = useState(false);
  const [newTreeName, setNewTreeName] = useState("");
  const [newTreeDesc, setNewTreeDesc] = useState("");
  const [selectedPacks, setSelectedPacks] = useState<string[]>(["all"]);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);

  async function loadTrees() {
    try {
      const list = await fetchWorkspaceTrees();
      setTrees(list);
      const active = list.find((tree) => tree.is_active) ?? list[0] ?? null;
      setActiveTree(active);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("header.loadError"));
    }
  }

  useEffect(() => {
    void loadTrees();
    // Load once on mount; switching/creating updates the list explicitly.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleSwitchTree(treeId: string) {
    if (!treeId || treeId === activeTree?.id) return;
    setError("");
    try {
      await activateWorkspaceTree(treeId);
      await loadTrees();
      onTreeChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("header.switchError"));
    }
  }

  async function handleDeleteTree(treeId: string) {
    setError("");
    setDeleting(true);
    try {
      await deleteWorkspaceTree(treeId);
      setConfirmDeleteTree(null);
      await loadTrees();
      onTreeChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("header.deleteError"));
    } finally {
      setDeleting(false);
    }
  }

  function handleTogglePack(packId: string) {
    if (packId === "all") {
      setSelectedPacks(["all"]);
      return;
    }
    const withoutAll = selectedPacks.filter((pack) => pack !== "all");
    if (withoutAll.includes(packId)) {
      const next = withoutAll.filter((pack) => pack !== packId);
      setSelectedPacks(next.length === 0 ? ["all"] : next);
    } else {
      setSelectedPacks([...withoutAll, packId]);
    }
  }

  async function handleCreateTree(event: React.FormEvent) {
    event.preventDefault();
    if (!newTreeName.trim()) {
      setError(t("header.nameRequired"));
      return;
    }
    setSaving(true);
    setError("");
    try {
      const packVal = selectedPacks.includes("all") ? "all" : selectedPacks.join(",");
      await createWorkspaceTree({
        name: newTreeName.trim(),
        description: newTreeDesc.trim(),
        active_pack: packVal,
      });
      setIsCreatingTree(false);
      setNewTreeName("");
      setNewTreeDesc("");
      setSelectedPacks(["all"]);
      await loadTrees();
      onTreeChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("header.createError"));
    } finally {
      setSaving(false);
    }
  }

  function formatPackBadge(pack: string | null) {
    if (!pack || pack === "all" || pack === "global") {
      return "GLOBAL (AR, ES, IT, PL, US)";
    }
    return pack.toUpperCase().split(",").join(" · ");
  }

  const activeDestination = destinationOf(activeTab);
  const isPersonView = activeTab === "person";

  return (
    <header className="workspace-main-header">
      <div className="top-branding-bar">
        <div className="brand-group">
          <BrandMark />
          <div className="brand-text">
            <h1 className="app-title">Genealogy Pro</h1>
            <span className="app-tagline">{t("header.tagline")}</span>
          </div>
        </div>

        <div className="workspace-tree-controls">
          <label className="tree-selector-label">
            <span className="tree-label-text">{t("header.activeTree")}</span>
            <select
              aria-label={t("header.selectTree")}
              className="tree-select"
              value={activeTree?.id ?? ""}
              onChange={(event) => handleSwitchTree(event.target.value)}
            >
              {trees.map((tree) => (
                <option key={tree.id} value={tree.id}>
                  {tree.name} ({t("header.personCount", { count: tree.person_count })}){" "}
                  {tree.is_active ? "★" : ""}
                </option>
              ))}
            </select>
          </label>

          {activeTree && (
            <span className="pack-badge" title={t("header.packsTitle")}>
              {t("header.packs", { packs: formatPackBadge(activeTree.active_pack) })}
            </span>
          )}

          {trees.length > 1 && activeTree && (
            <button
              type="button"
              className="btn-delete-tree"
              onClick={() => setConfirmDeleteTree(activeTree)}
              title={t("header.deleteTreeTitle")}
            >
              {t("header.deleteTree")}
            </button>
          )}

          <button
            type="button"
            className="btn-new-tree"
            onClick={() => setIsCreatingTree(true)}
            title={t("header.newTreeTitle")}
          >
            {t("header.newTree")}
          </button>

          <button
            type="button"
            className="btn-import-gedcom"
            onClick={() => setIsGedcomModalOpen(true)}
            title={t("header.importGedcomTitle")}
          >
            {t("header.importGedcom")}
          </button>

          <button
            type="button"
            className="btn-ai-settings"
            onClick={() => setIsAiSettingsOpen(true)}
          >
            {t("setup.configure")}
          </button>

          <div
            className="locale-toggle-header"
            role="group"
            aria-label={t("header.language")}
          >
            <button
              type="button"
              className={locale === "es" ? "active" : ""}
              aria-pressed={locale === "es"}
              aria-label={t("locale.es")}
              onClick={() => setLocale("es")}
            >
              {t("header.languageEs")}
            </button>
            <button
              type="button"
              className={locale === "en" ? "active" : ""}
              aria-pressed={locale === "en"}
              aria-label={t("locale.en")}
              onClick={() => setLocale("en")}
            >
              {t("header.languageEn")}
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="error-banner workspace-header-error" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="btn-dismiss-error"
            onClick={() => setError("")}
            aria-label={t("header.dismissError")}
          >
            ✕
          </button>
        </div>
      )}

      <nav className="workspace-nav-tabs" aria-label={t("nav.mainLabel")}>
        {DESTINATION_ORDER.map((destination) => (
          <button
            key={destination}
            type="button"
            className={`nav-tab-btn ${
              activeDestination === destination && !isPersonView ? "active" : ""
            }`}
            onClick={() => onSelectTab(DESTINATIONS[destination].sections[0])}
            aria-current={activeDestination === destination && !isPersonView ? "page" : undefined}
          >
            {t(DESTINATIONS[destination].label)}
          </button>
        ))}
        <button
          type="button"
          className={`nav-tab-btn ${isPersonView ? "active" : ""}`}
          onClick={() => onSelectTab("person")}
          aria-current={isPersonView ? "page" : undefined}
        >
          {t("nav.personTab")}
        </button>
      </nav>

      {!isPersonView && (
        <nav className="workspace-section-tabs" aria-label={t("nav.sectionLabel")}>
          {DESTINATIONS[activeDestination].sections.map((section) => (
            <button
              key={section}
              type="button"
              className={`section-tab-btn ${activeTab === section ? "active" : ""}`}
              onClick={() => onSelectTab(section)}
              aria-current={activeTab === section ? "page" : undefined}
            >
              {SECTION_LABELS[section] ? t(SECTION_LABELS[section]) : section}
            </button>
          ))}
        </nav>
      )}

      <ConfirmDialog
        open={confirmDeleteTree !== null}
        title={t("header.deleteTitle")}
        message={
          confirmDeleteTree
            ? t("header.deleteMessage", {
                name: confirmDeleteTree.name,
                count: confirmDeleteTree.person_count,
              })
            : ""
        }
        confirmLabel={deleting ? t("header.deleting") : t("header.confirmDelete")}
        danger
        onConfirm={() => {
          if (confirmDeleteTree) handleDeleteTree(confirmDeleteTree.id);
        }}
        onCancel={() => setConfirmDeleteTree(null)}
      />

      <Dialog
        open={isCreatingTree}
        title={t("header.createTitle")}
        onClose={() => setIsCreatingTree(false)}
      >
        <form onSubmit={handleCreateTree} className="modal-form">
          <label>
            <span>{t("header.treeName")}</span>
            <input
              type="text"
              required
              placeholder={t("header.treeNamePlaceholder")}
              value={newTreeName}
              onChange={(event) => setNewTreeName(event.target.value)}
            />
          </label>

          <label>
            <span>{t("header.description")}</span>
            <textarea
              rows={2}
              placeholder={t("header.descriptionPlaceholder")}
              value={newTreeDesc}
              onChange={(event) => setNewTreeDesc(event.target.value)}
            />
          </label>

          <div className="pack-selection-group">
            <span className="field-label">{t("header.packsLabel")}</span>
            <p className="field-help">{t("header.packsHelp")}</p>
            <div className="pack-list">
              {AVAILABLE_PACKS.map((pack) => {
                const isChecked = selectedPacks.includes(pack.id);
                return (
                  <label key={pack.id} className={`pack-option ${isChecked ? "checked" : ""}`}>
                    <input
                      type="checkbox"
                      checked={isChecked}
                      onChange={() => handleTogglePack(pack.id)}
                    />
                    <span className="pack-option-text">
                      <strong>{t(pack.label)}</strong>
                      <small>{t(pack.desc)}</small>
                    </span>
                  </label>
                );
              })}
            </div>
          </div>

          <div className="modal-actions">
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setIsCreatingTree(false)}
            >
              {t("header.cancel")}
            </button>
            <button type="submit" className="btn-primary" disabled={saving}>
              {saving ? t("header.creating") : t("header.create")}
            </button>
          </div>
        </form>
      </Dialog>

      <AiSetupDialog
        open={isAiSettingsOpen}
        onClose={() => setIsAiSettingsOpen(false)}
        onComplete={() => onTreeChanged?.()}
      />

      <GedcomStudioModal
        isOpen={isGedcomModalOpen}
        onClose={() => setIsGedcomModalOpen(false)}
        onImportComplete={() => {
          void loadTrees();
          onTreeChanged?.();
        }}
        onRefresh={onTreeChanged}
      />
    </header>
  );
}

import { useEffect, useState } from "react";
import {
  activateWorkspaceTree,
  createWorkspaceTree,
  deleteWorkspaceTree,
  fetchWorkspaceTrees,
  WorkspaceTree,
} from "../lib/api";
import { GedcomStudioModal } from "./gedcom-studio-modal";

interface WorkspaceHeaderProps {
  activeTab: string;
  onSelectTab: (tabId: string) => void;
  onTreeChanged?: () => void;
}

const AVAILABLE_PACKS = [
  { id: "all", label: "🌐 Todos los Países / Multi-origen (Recomendado)", desc: "AR, ES, IT, PL, US (Ideal para familias con ramas de inmigración combinadas)" },
  { id: "ar", label: "🇦🇷 Argentina", desc: "CEMLA, Archivo General de la Nación, Registro Civil, Censos 1869/1895" },
  { id: "es", label: "🇪🇸 España", desc: "PARES, Archivos Diocesanos, Registro Civil, BNE" },
  { id: "it", label: "🇮🇹 Italia", desc: "Portale Antenati, CISEI Emigrazione, Registri Parrocchiali" },
  { id: "pl", label: "🇵🇱 Polonia", desc: "Geneteka (PTG), Szukaj w Archiwach, BaSIA, Polona" },
  { id: "us", label: "🇺🇸 Estados Unidos", desc: "NARA, Ellis Island, Censos Federales" },
];

export function WorkspaceHeader({
  activeTab,
  onSelectTab,
  onTreeChanged,
}: WorkspaceHeaderProps) {
  const [trees, setTrees] = useState<WorkspaceTree[]>([]);
  const [activeTree, setActiveTree] = useState<WorkspaceTree | null>(null);
  const [isCreatingTree, setIsCreatingTree] = useState(false);
  const [confirmDeleteTree, setConfirmDeleteTree] = useState<WorkspaceTree | null>(null);
  const [isGedcomModalOpen, setIsGedcomModalOpen] = useState(false);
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
      const active = list.find((t) => t.is_active) ?? list[0] ?? null;
      setActiveTree(active);
    } catch {
      // Fallback silently if trees endpoint is pending
    }
  }

  useEffect(() => {
    loadTrees();
  }, []);

  async function handleSwitchTree(treeId: string) {
    if (!treeId || treeId === activeTree?.id) return;
    setError("");
    try {
      await activateWorkspaceTree(treeId);
      await loadTrees();
      if (onTreeChanged) onTreeChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error cambiando de árbol");
    }
  }

  async function handleDeleteTree(treeId: string) {
    setError("");
    setDeleting(true);
    try {
      await deleteWorkspaceTree(treeId);
      setConfirmDeleteTree(null);
      await loadTrees();
      if (onTreeChanged) onTreeChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error al eliminar el árbol");
    } finally {
      setDeleting(false);
    }
  }

  function handleTogglePack(packId: string) {
    if (packId === "all") {
      setSelectedPacks(["all"]);
      return;
    }
    const currentWithoutAll = selectedPacks.filter((p) => p !== "all");
    if (currentWithoutAll.includes(packId)) {
      const next = currentWithoutAll.filter((p) => p !== packId);
      setSelectedPacks(next.length === 0 ? ["all"] : next);
    } else {
      setSelectedPacks([...currentWithoutAll, packId]);
    }
  }

  async function handleCreateTree(e: React.FormEvent) {
    e.preventDefault();
    if (!newTreeName.trim()) {
      setError("El nombre del árbol es requerido.");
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
      if (onTreeChanged) onTreeChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error creando nuevo árbol");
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

  const tabs = [
    { id: "tree", label: "🌳 Árbol Genealógico", icon: "🌳" },
    { id: "timeline", label: "📅 Línea de Tiempo", icon: "📅" },
    { id: "world-map", label: "🗺️ Mapa Mundial", icon: "🗺️" },
    { id: "coherence", label: "🛡️ Coherencia & Alertas", icon: "🛡️" },
    { id: "deep-research", label: "🧭 Agente Deep Research", icon: "🧭" },
    { id: "ingest", label: "📥 Ingesta Documental VLM", icon: "📥" },
    { id: "sources", label: "🌐 Fuentes & Archivos Web", icon: "🌐" },
    { id: "review", label: "📋 Revisión & Hallazgos", icon: "📋" },
    { id: "research", label: "🔍 Búsqueda & GraphRAG", icon: "🔍" },
    { id: "ai-status", label: "🤖 Servidor IA (LM Studio/Strata)", icon: "🤖" },
    { id: "person", label: "👤 Ficha & Cronología", icon: "👤" },
  ];

  return (
    <header className="workspace-main-header">
      <div className="top-branding-bar">
        <div className="brand-group">
          <span className="brand-logo">🌿</span>
          <div className="brand-text">
            <h1 className="app-title">Genealogy Pro</h1>
            <span className="app-tagline">MyHeritage Local-First · Evidencia de Grado Forense</span>
          </div>
        </div>

        {/* Tree Selector & Switcher */}
        <div className="workspace-tree-controls">
          <label className="tree-selector-label">
            <span className="tree-label-text">Árbol Activo:</span>
            <select
              aria-label="select tree"
              className="tree-select"
              value={activeTree?.id ?? ""}
              onChange={(e) => handleSwitchTree(e.target.value)}
            >
              {trees.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.person_count} personas) {t.is_active ? "★" : ""}
                </option>
              ))}
            </select>
          </label>

          {activeTree && (
            <span className="pack-badge" title="Packs de Registros Abiertos configurados">
              Packs: {formatPackBadge(activeTree.active_pack)}
            </span>
          )}

          {trees.length > 1 && activeTree && (
            <button
              type="button"
              className="btn-delete-tree"
              onClick={() => setConfirmDeleteTree(activeTree)}
              title="Eliminar este árbol del espacio de trabajo"
              style={{
                background: "#fee2e2",
                color: "#b91c1c",
                border: "1px solid #fca5a5",
                padding: "5px 10px",
                borderRadius: "6px",
                cursor: "pointer",
                fontWeight: 600,
                fontSize: "0.85rem",
              }}
            >
              🗑️ Eliminar
            </button>
          )}

          <button
            type="button"
            className="btn-new-tree"
            onClick={() => setIsCreatingTree(true)}
            title="Crear un nuevo árbol genealógico independiente"
          >
            + Nuevo Árbol
          </button>

          <button
            type="button"
            className="btn-import-gedcom"
            onClick={() => setIsGedcomModalOpen(true)}
            title="Importar archivo GEDCOM de MyHeritage, FamilySearch o estándar"
          >
            📥 Importar GEDCOM
          </button>
        </div>
      </div>

      {error && (
        <div
          className="error-banner"
          style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={() => handleSwitchTree("default")}
            style={{
              background: "#be123c",
              color: "#fff",
              border: "none",
              padding: "4px 8px",
              borderRadius: "4px",
              cursor: "pointer",
              fontSize: "0.8rem",
              fontWeight: 600,
            }}
          >
            🌳 Volver a Árbol Predeterminado
          </button>
        </div>
      )}

      {/* Main Navigation Tabs */}
      <nav className="workspace-nav-tabs" aria-label="main navigation">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            className={`nav-tab-btn ${activeTab === tab.id ? "active" : ""}`}
            onClick={() => onSelectTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      {/* Confirm Delete Tree Modal */}
      {confirmDeleteTree && (
        <div className="modal-backdrop">
          <div className="modal-dialog">
            <div className="modal-header">
              <h3 style={{ color: "#b91c1c" }}>⚠️ Eliminar Árbol Genealógico</h3>
              <button
                type="button"
                className="btn-close"
                onClick={() => setConfirmDeleteTree(null)}
              >
                ✕
              </button>
            </div>
            <div style={{ padding: "16px 0", fontSize: "0.95rem", lineHeight: 1.5 }}>
              <p>
                ¿Estás seguro de que deseas eliminar permanentemente el árbol{" "}
                <strong>{confirmDeleteTree.name}</strong> ({confirmDeleteTree.person_count} personas)?
              </p>
              <p style={{ color: "#ef4444", fontSize: "0.85rem", marginTop: "10px" }}>
                Esta acción eliminará de forma irreversible su base de datos local y todos los
                registros asociados a este árbol.
              </p>
            </div>
            <div className="modal-actions">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setConfirmDeleteTree(null)}
              >
                Cancelar
              </button>
              <button
                type="button"
                style={{
                  background: "#dc2626",
                  color: "#fff",
                  border: "none",
                  padding: "8px 16px",
                  borderRadius: "6px",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
                onClick={() => handleDeleteTree(confirmDeleteTree.id)}
                disabled={deleting}
              >
                {deleting ? "Eliminando..." : "Sí, Eliminar Árbol"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Create Tree Modal */}
      {isCreatingTree && (
        <div className="modal-backdrop">
          <div className="modal-dialog" style={{ maxWidth: "560px" }}>
            <div className="modal-header">
              <h3>🌱 Crear Nuevo Árbol Genealógico</h3>
              <button
                type="button"
                className="btn-close"
                onClick={() => setIsCreatingTree(false)}
              >
                ✕
              </button>
            </div>
            <form onSubmit={handleCreateTree} className="modal-form">
              <label>
                <span>Nombre del Árbol:</span>
                <input
                  type="text"
                  required
                  placeholder="ej. Familia Mirón - Ramas Argentina, Polonia, España e Italia"
                  value={newTreeName}
                  onChange={(e) => setNewTreeName(e.target.value)}
                />
              </label>

              <label>
                <span>Descripción:</span>
                <textarea
                  rows={2}
                  placeholder="ej. Abuelos nacidos en Polonia y España, bisabuela en Italia, descendientes en Argentina..."
                  value={newTreeDesc}
                  onChange={(e) => setNewTreeDesc(e.target.value)}
                />
              </label>

              <div className="pack-selection-group" style={{ margin: "12px 0" }}>
                <span style={{ display: "block", fontWeight: 600, marginBottom: "6px", fontSize: "0.9rem" }}>
                  Packs de Registros & Corredores Migratorios:
                </span>
                <p style={{ fontSize: "0.8rem", color: "#64748b", marginBottom: "8px" }}>
                  Seleccione uno o más países para que sus archivos, parroquias y registros civiles abiertos estén disponibles en la investigación.
                </p>
                <div style={{ display: "flex", flexDirection: "column", gap: "6px", maxHeight: "200px", overflowY: "auto", border: "1px solid #e2e8f0", padding: "8px", borderRadius: "6px" }}>
                  {AVAILABLE_PACKS.map((pack) => {
                    const isChecked = selectedPacks.includes(pack.id);
                    return (
                      <label
                        key={pack.id}
                        style={{
                          display: "flex",
                          alignItems: "flex-start",
                          gap: "8px",
                          padding: "6px 8px",
                          borderRadius: "4px",
                          background: isChecked ? "#f0fdf4" : "transparent",
                          cursor: "pointer",
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() => handleTogglePack(pack.id)}
                          style={{ marginTop: "3px" }}
                        />
                        <div style={{ display: "flex", flexDirection: "column" }}>
                          <span style={{ fontSize: "0.85rem", fontWeight: isChecked ? 600 : 500 }}>
                            {pack.label}
                          </span>
                          <span style={{ fontSize: "0.75rem", color: "#64748b" }}>
                            {pack.desc}
                          </span>
                        </div>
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
                  Cancelar
                </button>
                <button type="submit" className="btn-primary" disabled={saving}>
                  {saving ? "Creando..." : "Crear Árbol"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Import GEDCOM Modal */}
      <GedcomStudioModal
        isOpen={isGedcomModalOpen}
        onClose={() => setIsGedcomModalOpen(false)}
        onImportComplete={() => {
          loadTrees();
          if (onTreeChanged) onTreeChanged();
        }}
      />
    </header>
  );
}

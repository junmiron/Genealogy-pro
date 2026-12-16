import { useEffect, useState } from "react";
import {
  Coverage,
  createPersonCanvas,
  fetchTree,
  linkParentChildCanvas,
  linkSpouseCanvas,
  Tree,
  TreeNode,
} from "../lib/api";
import { workspaceStore } from "../lib/use-workspace";
import { readCoverage } from "../lib/workspace-reads";
import { useLocale } from "../lib/i18n";
import { GedcomStudioModal } from "../components/gedcom-studio-modal";
import { ErrorBanner } from "../components/error-banner";
import { ProfileDrawer } from "../components/profile-drawer";
import { TreeCanvas } from "../components/tree-canvas";

interface TreeStudioProps {
  onOpenPersonPage: (personId: string) => void;
  onOpenChain?: (claimId: string) => void;
  onRefreshWorkspace?: () => void;
}

export function TreeStudio({ onOpenPersonPage, onOpenChain, onRefreshWorkspace }: TreeStudioProps) {
  const { t } = useLocale();
  const [rootPersonId, setRootPersonId] = useState<string>("");
  const [tree, setTree] = useState<Tree | null>(null);
  const [selectedNode, setSelectedNode] = useState<TreeNode | null>(null);
  const [generations, setGenerations] = useState(4);
  const [includeUnproven, setIncludeUnproven] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [isGedcomModalOpen, setIsGedcomModalOpen] = useState(false);

  // People list for omnibox
  const [knownPeople, setKnownPeople] = useState<{ id: string; label: string }[]>([]);

  // First person creator modal for empty trees
  const [showCreateFirst, setShowCreateFirst] = useState(false);
  const [firstGiven, setFirstGiven] = useState("");
  const [firstSurname, setFirstSurname] = useState("");
  const [firstBirth, setFirstBirth] = useState("");
  const [firstSex, setFirstSex] = useState("M");

  // Relative creation/linking modal state
  const [relModal, setRelModal] = useState<{
    isOpen: boolean;
    targetId: string;
    role: "father" | "mother" | "spouse" | "child";
    givenName: string;
    surname: string;
    birthYear: string;
    sex: string;
    existingPersonId: string;
    mode: "create" | "link_existing";
  }>({
    isOpen: false,
    targetId: "",
    role: "father",
    givenName: "",
    surname: "",
    birthYear: "",
    sex: "M",
    existingPersonId: "",
    mode: "create",
  });

  async function discoverPeople() {
    try {
      const cov: Coverage = await readCoverage(workspaceStore);
      const list = cov.gaps.map((g) => ({ id: g.person_id, label: g.label }));
      setKnownPeople(list);
      if (list.length > 0 && !rootPersonId) {
        setRootPersonId(list[0].id);
        loadTree(list[0].id, generations, includeUnproven);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("treeStudio.peopleError"));
    }
  }

  useEffect(() => {
    discoverPeople();
  }, []);

  async function loadTree(personId: string, gen: number, unproven: boolean) {
    if (!personId) return;
    setLoading(true);
    setError("");
    try {
      const data = await fetchTree(personId, gen, unproven);
      setTree(data);
      const current = data.nodes.find((n) => n.person_id === personId) ?? data.nodes[0] ?? null;
      setSelectedNode(current);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("treeStudio.loadError"));
    } finally {
      setLoading(false);
    }
  }

  function handleSelectPerson(personId: string) {
    if (!tree) return;
    const node = tree.nodes.find((n) => n.person_id === personId);
    if (node) {
      setSelectedNode(node);
    }
  }

  function handleCenterOnPerson(personId: string) {
    setRootPersonId(personId);
    loadTree(personId, generations, includeUnproven);
  }

  async function handleCreateFirstPerson(e: React.FormEvent) {
    e.preventDefault();
    if (!firstGiven.trim() || !firstSurname.trim()) return;
    setLoading(true);
    try {
      const p = await createPersonCanvas({
        given_name: firstGiven.trim(),
        surname: firstSurname.trim(),
        birth_year: firstBirth ? parseInt(firstBirth, 10) : undefined,
        sex: firstSex,
      });
      setShowCreateFirst(false);
      setFirstGiven("");
      setFirstSurname("");
      setFirstBirth("");
      setRootPersonId(p.id);
      await discoverPeople();
      await loadTree(p.id, generations, includeUnproven);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("treeStudio.createError"));
    } finally {
      setLoading(false);
    }
  }

  async function handleLinkOrAddRelative(e: React.FormEvent) {
    e.preventDefault();
    if (!relModal.targetId) return;
    setLoading(true);
    try {
      let relativeId = relModal.existingPersonId;
      if (relModal.mode === "create") {
        if (!relModal.givenName.trim() && !relModal.surname.trim()) {
          setError(t("treeStudio.nameRequired"));
          return;
        }
        const newP = await createPersonCanvas({
          given_name: relModal.givenName.trim(),
          surname: relModal.surname.trim(),
          sex: relModal.sex || undefined,
          birth_year: relModal.birthYear ? parseInt(relModal.birthYear, 10) : undefined,
        });
        relativeId = newP.id;
      }

      if (!relativeId) return;

      if (relModal.role === "father" || relModal.role === "mother") {
        await linkParentChildCanvas({
          child_id: relModal.targetId,
          parent_id: relativeId,
        });
      } else if (relModal.role === "child") {
        await linkParentChildCanvas({
          child_id: relativeId,
          parent_id: relModal.targetId,
        });
      } else if (relModal.role === "spouse") {
        await linkSpouseCanvas({
          person_a_id: relModal.targetId,
          person_b_id: relativeId,
        });
      }

      setRelModal((m) => ({ ...m, isOpen: false }));
      await discoverPeople();
      if (rootPersonId) await loadTree(rootPersonId, generations, includeUnproven);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("treeStudio.linkError"));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="tree-studio-view" aria-label={t("treeStudio.aria")}>
      {/* Studio Toolbar */}
      <div className="studio-toolbar">
        <div className="toolbar-left">
          <label className="omnibox-label">
            <span>{t("treeStudio.focusOn")}</span>
            <select
              className="person-omnibox-select"
              value={rootPersonId}
              onChange={(e) => handleCenterOnPerson(e.target.value)}
            >
              {knownPeople.length === 0 && <option value="">{t("treeStudio.emptyTree")}</option>}
              {knownPeople.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label} [{p.id.slice(0, 10)}]
                </option>
              ))}
            </select>
          </label>

          <label className="gen-label">
            <span>{t("treeStudio.generations")}</span>
            <input
              type="number"
              min={1}
              max={10}
              value={generations}
              onChange={(e) => {
                const val = parseInt(e.target.value, 10) || 4;
                setGenerations(val);
                if (rootPersonId) loadTree(rootPersonId, val, includeUnproven);
              }}
            />
          </label>

          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={includeUnproven}
              onChange={(e) => {
                setIncludeUnproven(e.target.checked);
                if (rootPersonId) loadTree(rootPersonId, generations, e.target.checked);
              }}
            />
            <span>{t("treeStudio.showGaps")}</span>
          </label>
        </div>

        <div className="toolbar-right">
          <button
            type="button"
            className="btn-secondary btn-gedcom-trigger"
            onClick={() => setIsGedcomModalOpen(true)}
            title={t("treeStudio.importGedcomTitle")}
          >
            {t("treeStudio.importGedcom")}
          </button>

          <button
            type="button"
            className="btn-add-person"
            onClick={() => setShowCreateFirst(true)}
            title={t("treeStudio.newPersonTitle")}
          >
            {t("treeStudio.newPerson")}
          </button>
        </div>
      </div>

      <ErrorBanner message={error} />

      {/* Main Interactive Studio Canvas & Drawer */}
      <div className="studio-canvas-layout">
        <div className="canvas-main-area">
          {loading && <div className="canvas-loading-overlay">{t("treeStudio.rendering")}</div>}

          {tree && tree.nodes.length > 0 ? (
            <TreeCanvas
              tree={tree}
              selectedPersonId={selectedNode?.person_id ?? null}
              onSelectPerson={handleSelectPerson}
              onOpenChain={onOpenChain}
              onTreeMutated={() => {
                discoverPeople();
                if (rootPersonId) loadTree(rootPersonId, generations, includeUnproven);
              }}
            />
          ) : (
            <div className="empty-tree-state">
              <span className="empty-icon">🌳</span>
              <h3>{t("treeStudio.startTitle")}</h3>
              <p>{t("treeStudio.startNote")}</p>
              <div className="empty-tree-actions" style={{ display: "flex", gap: "0.75rem", justifyContent: "center" }}>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setIsGedcomModalOpen(true)}
                >
                  {t("treeStudio.importGedcomFile")}
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => setShowCreateFirst(true)}
                >
                  {t("treeStudio.createFirst")}
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Profile Details Drawer */}
        {selectedNode && (
          <ProfileDrawer
            node={selectedNode}
            onClose={() => setSelectedNode(null)}
            onOpenPersonPage={onOpenPersonPage}
            onAddRelative={(targetId, role) => {
              const targetNode = tree?.nodes.find((n) => n.person_id === targetId);
              const defaultSurname = targetNode?.label.includes(",")
                ? targetNode.label.split(",")[0].trim()
                : "";
              setRelModal({
                isOpen: true,
                targetId,
                role,
                givenName: "",
                surname: role === "spouse" ? "" : defaultSurname,
                birthYear: "",
                sex: role === "father" ? "M" : role === "mother" ? "F" : "M",
                existingPersonId: "",
                mode: "create",
              });
            }}
            onPersonUpdated={async () => {
              await discoverPeople();
              if (rootPersonId) await loadTree(rootPersonId, generations, includeUnproven);
            }}
          />
        )}
      </div>

      {/* Add / Link Relative Modal */}
      {relModal.isOpen && (
        <div className="modal-backdrop">
          <div className="modal-dialog">
            <div className="modal-header">
              <h3>
                {relModal.role === "father"
                  ? t("treeStudio.linkFather")
                  : relModal.role === "mother"
                  ? t("treeStudio.linkMother")
                  : relModal.role === "spouse"
                  ? t("treeStudio.linkSpouse")
                  : t("treeStudio.linkChild")}
              </h3>
              <button
                type="button"
                className="btn-close"
                onClick={() => setRelModal((m) => ({ ...m, isOpen: false }))}
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleLinkOrAddRelative} className="modal-form">
              <div style={{ display: "flex", gap: "8px", marginBottom: "12px" }}>
                <button
                  type="button"
                  onClick={() => setRelModal((m) => ({ ...m, mode: "create" }))}
                  style={{
                    flex: 1,
                    padding: "6px",
                    borderRadius: "4px",
                    border: "1px solid #cbd5e1",
                    background: relModal.mode === "create" ? "#0f172a" : "#f8fafc",
                    color: relModal.mode === "create" ? "#ffffff" : "#475569",
                    fontWeight: 600,
                    fontSize: "0.85rem",
                    cursor: "pointer",
                  }}
                >
                  {t("treeStudio.createNewPerson")}
                </button>
                <button
                  type="button"
                  onClick={() => setRelModal((m) => ({ ...m, mode: "link_existing" }))}
                  style={{
                    flex: 1,
                    padding: "6px",
                    borderRadius: "4px",
                    border: "1px solid #cbd5e1",
                    background: relModal.mode === "link_existing" ? "#0f172a" : "#f8fafc",
                    color: relModal.mode === "link_existing" ? "#ffffff" : "#475569",
                    fontWeight: 600,
                    fontSize: "0.85rem",
                    cursor: "pointer",
                  }}
                >
                  {t("treeStudio.linkExistingPerson")}
                </button>
              </div>

              {relModal.mode === "create" ? (
                <>
                  <div className="form-row">
                    <label>
                      <span>{t("treeStudio.givenNames")}</span>
                      <input
                        type="text"
                        required
                        placeholder={t("treeStudio.givenPlaceholder")}
                        value={relModal.givenName}
                        onChange={(e) => setRelModal((m) => ({ ...m, givenName: e.target.value }))}
                      />
                    </label>
                    <label>
                      <span>{t("treeStudio.surnames")}</span>
                      <input
                        type="text"
                        required
                        placeholder={t("treeStudio.surnamePlaceholder")}
                        value={relModal.surname}
                        onChange={(e) => setRelModal((m) => ({ ...m, surname: e.target.value }))}
                      />
                    </label>
                  </div>

                  <div className="form-row">
                    <label>
                      <span>{t("treeStudio.birthYear")}</span>
                      <input
                        type="number"
                        placeholder="1950"
                        value={relModal.birthYear}
                        onChange={(e) => setRelModal((m) => ({ ...m, birthYear: e.target.value }))}
                      />
                    </label>
                    <label>
                      <span>{t("treeStudio.sex")}</span>
                      <select
                        value={relModal.sex}
                        onChange={(e) => setRelModal((m) => ({ ...m, sex: e.target.value }))}
                      >
                        <option value="M">{t("treeStudio.maleM")}</option>
                        <option value="F">{t("treeStudio.femaleF")}</option>
                        <option value="">{t("treeStudio.unspecified")}</option>
                      </select>
                    </label>
                  </div>
                </>
              ) : (
                <label style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                  <span style={{ fontWeight: 600, fontSize: "0.85rem" }}>{t("treeStudio.selectPerson")}</span>
                  <select
                    required
                    value={relModal.existingPersonId}
                    onChange={(e) => setRelModal((m) => ({ ...m, existingPersonId: e.target.value }))}
                    style={{ padding: "8px", borderRadius: "4px", border: "1px solid #cbd5e1" }}
                  >
                    <option value="">{t("treeStudio.choosePerson")}</option>
                    {knownPeople
                      .filter((p) => p.id !== relModal.targetId)
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.label}
                        </option>
                      ))}
                  </select>
                </label>
              )}

              <div className="modal-actions" style={{ marginTop: "16px" }}>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setRelModal((m) => ({ ...m, isOpen: false }))}
                >
                  {t("dialog.cancel")}
                </button>
                <button type="submit" className="btn-primary" disabled={loading}>
                  {loading ? t("treeStudio.linking") : t("treeStudio.linkRelationship")}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Create First Person Modal */}
      {showCreateFirst && (
        <div className="modal-backdrop">
          <div className="modal-dialog">
            <div className="modal-header">
              <h3>{t("treeStudio.createPersonTitle")}</h3>
              <button
                type="button"
                className="btn-close"
                onClick={() => setShowCreateFirst(false)}
              >
                ✕
              </button>
            </div>
            <form onSubmit={handleCreateFirstPerson} className="modal-form">
              <div className="form-row">
                <label>
                  <span>{t("treeStudio.givenNames")}</span>
                  <input
                    type="text"
                    required
                    placeholder={t("treeStudio.givenPlaceholderFirst")}
                    value={firstGiven}
                    onChange={(e) => setFirstGiven(e.target.value)}
                  />
                </label>
                <label>
                  <span>{t("treeStudio.surnames")}</span>
                  <input
                    type="text"
                    required
                    placeholder={t("treeStudio.surnamePlaceholder")}
                    value={firstSurname}
                    onChange={(e) => setFirstSurname(e.target.value)}
                  />
                </label>
              </div>

              <div className="form-row">
                <label>
                  <span>{t("treeStudio.birthYear")}</span>
                  <input
                    type="number"
                    placeholder="1945"
                    value={firstBirth}
                    onChange={(e) => setFirstBirth(e.target.value)}
                  />
                </label>
                <label>
                  <span>{t("treeStudio.sex")}</span>
                  <select value={firstSex} onChange={(e) => setFirstSex(e.target.value)}>
                    <option value="M">{t("treeStudio.male")}</option>
                    <option value="F">{t("treeStudio.female")}</option>
                  </select>
                </label>
              </div>

              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setShowCreateFirst(false)}
                >
                  {t("dialog.cancel")}
                </button>
                <button type="submit" className="btn-primary">
                  {t("treeStudio.createPerson")}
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
          discoverPeople();
          onRefreshWorkspace?.();
        }}
        onRefresh={onRefreshWorkspace}
      />
    </div>
  );
}

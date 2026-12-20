import { useEffect, useMemo, useRef, useState } from "react";

import {
  createPersonCanvas,
  fetchPeopleDirectory,
  fetchTree,
  linkParentChildCanvas,
  linkSpouseCanvas,
  Tree,
  TreeNode,
} from "../lib/api";
import { workspaceStore } from "../lib/use-workspace";
import { useLocale } from "../lib/i18n";
import type { PersonRef } from "../lib/workspace-store";
import { Dialog } from "../components/dialog";
import { GedcomStudioModal } from "../components/gedcom-studio-modal";
import { ErrorBanner } from "../components/error-banner";
import { ProfileDrawer } from "../components/profile-drawer";
import { TreeCanvas } from "../components/tree-canvas";

interface TreeStudioProps {
  onOpenPersonPage: (personId: string) => void;
  onOpenChain?: (claimId: string) => void;
  onRefreshWorkspace?: () => void;
  onOpenSection?: (section: string) => void;
  /** The shell's shared people directory. Omitted only by standalone renders and tests. */
  people?: PersonRef[];
  person?: PersonRef | null;
}

interface RelativeModalState {
  isOpen: boolean;
  targetId: string;
  role: "father" | "mother" | "spouse" | "child";
  givenName: string;
  surname: string;
  birthYear: string;
  deathYear: string;
  sex: string;
  living: string;
  existingPersonId: string;
  mode: "create" | "link_existing";
}

const EMPTY_RELATIVE: RelativeModalState = {
  isOpen: false,
  targetId: "",
  role: "father",
  givenName: "",
  surname: "",
  birthYear: "",
  deathYear: "",
  sex: "M",
  living: "unknown",
  existingPersonId: "",
  mode: "create",
};

function mergePeople(base: PersonRef[], extra: PersonRef[]): PersonRef[] {
  const merged = [...base];
  const indexById = new Map(merged.map((person, index) => [person.id, index]));
  for (const person of extra) {
    const existing = indexById.get(person.id);
    if (existing === undefined) {
      indexById.set(person.id, merged.length);
      merged.push(person);
    } else {
      merged[existing] = { ...merged[existing], label: person.label };
    }
  }
  return merged;
}

export function TreeStudio({
  onOpenPersonPage,
  onOpenChain,
  onRefreshWorkspace,
  onOpenSection,
  people: providedPeople,
  person: sharedPerson,
}: TreeStudioProps) {
  const { t } = useLocale();
  const [localPeople, setLocalPeople] = useState<PersonRef[]>(providedPeople ?? []);
  const [rootPersonId, setRootPersonId] = useState<string>("");
  const [tree, setTree] = useState<Tree | null>(null);
  const [selectedNode, setSelectedNode] = useState<TreeNode | null>(null);
  const [generations, setGenerations] = useState(4);
  const [includeUnproven, setIncludeUnproven] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [isGedcomModalOpen, setIsGedcomModalOpen] = useState(false);

  // First person creator modal for empty trees
  const [showCreateFirst, setShowCreateFirst] = useState(false);
  const [firstGiven, setFirstGiven] = useState("");
  const [firstSurname, setFirstSurname] = useState("");
  const [firstBirth, setFirstBirth] = useState("");
  const [firstSex, setFirstSex] = useState("M");

  const [relModal, setRelModal] = useState<RelativeModalState>(EMPTY_RELATIVE);
  const lastEmittedPerson = useRef<string | null>(null);

  const directory = providedPeople ?? localPeople;

  // Standalone renders (tests) load the directory themselves; the shell passes it in.
  useEffect(() => {
    if (providedPeople !== undefined) {
      setLocalPeople(providedPeople);
      return;
    }
    let cancelled = false;
    fetchPeopleDirectory()
      .then((entries) => {
        if (!cancelled) setLocalPeople(entries);
      })
      .catch((cause) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : t("treeStudio.peopleError"));
        }
      });
    return () => {
      cancelled = true;
    };
    // t only supplies the error wording; a locale change must not refetch the directory.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [providedPeople]);

  // Pick the shared person when present, otherwise the first directory person.
  useEffect(() => {
    if (rootPersonId !== "") return;
    const candidate = sharedPerson ?? directory[0] ?? null;
    if (candidate) {
      setRootPersonId(candidate.id);
    }
  }, [rootPersonId, sharedPerson, directory]);

  // Load the tree around the selected root.
  useEffect(() => {
    if (rootPersonId === "") return;
    void loadTree(rootPersonId, generations, includeUnproven);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rootPersonId]);

  // Follow a person selected elsewhere in the shell (search, dashboard, another view), but do not
  // re-root the tree when the selection came from clicking a card in this same tree.
  useEffect(() => {
    if (!sharedPerson) return;
    if (sharedPerson.id === rootPersonId) {
      lastEmittedPerson.current = null;
      return;
    }
    if (lastEmittedPerson.current === sharedPerson.id) {
      lastEmittedPerson.current = null;
      return;
    }
    if (!directory.some((entry) => entry.id === sharedPerson.id)) return;
    setRootPersonId(sharedPerson.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sharedPerson?.id]);

  async function loadTree(
    personId: string,
    gen: number,
    unproven: boolean,
    keepSelected = false
  ) {
    if (!personId) return;
    setLoading(true);
    setError("");
    try {
      const data = await fetchTree(personId, gen, unproven);
      setTree(data);
      const rootNode = data.nodes.find((node) => node.person_id === personId) ?? data.nodes[0] ?? null;
      setSelectedNode((current) => {
        if (!keepSelected || !current) return rootNode;
        return data.nodes.find((node) => node.person_id === current.person_id) ?? rootNode;
      });
      // The tree's own labels are authoritative over any placeholder label from creation.
      const treePeople = data.nodes.map((node) => ({ id: node.person_id, label: node.label }));
      setLocalPeople((current) => mergePeople(current, treePeople));
      const contextTarget = rootNode ?? data.nodes[0];
      if (contextTarget) {
        lastEmittedPerson.current = contextTarget.person_id;
        workspaceStore.dispatch({
          type: "selectPerson",
          person: { id: contextTarget.person_id, label: contextTarget.label },
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t("treeStudio.loadError"));
    } finally {
      setLoading(false);
    }
  }

  function selectSharedPerson(personId: string) {
    const fromTree = tree?.nodes.find((node) => node.person_id === personId);
    const fromDirectory = directory.find((entry) => entry.id === personId);
    const ref = fromTree
      ? { id: fromTree.person_id, label: fromTree.label }
      : fromDirectory
        ? { id: fromDirectory.id, label: fromDirectory.label }
        : null;
    if (ref) {
      lastEmittedPerson.current = ref.id;
      workspaceStore.dispatch({ type: "selectPerson", person: ref });
    }
  }

  function handleCenterOnPerson(personId: string) {
    if (!personId) return;
    setRootPersonId(personId);
    selectSharedPerson(personId);
    if (personId === rootPersonId) {
      void loadTree(personId, generations, includeUnproven);
    }
  }

  function handleSelectNode(personId: string) {
    const node = tree?.nodes.find((item) => item.person_id === personId);
    if (!node) return;
    setSelectedNode(node);
    lastEmittedPerson.current = node.person_id;
    workspaceStore.dispatch({
      type: "selectPerson",
      person: { id: node.person_id, label: node.label },
    });
  }

  function handleChangeDepth(next: number) {
    setGenerations(next);
    if (rootPersonId) void loadTree(rootPersonId, next, includeUnproven, true);
  }

  function handleChangeUnproven(next: boolean) {
    setIncludeUnproven(next);
    if (rootPersonId) void loadTree(rootPersonId, generations, next, true);
  }

  async function handleCreateFirstPerson(event: React.FormEvent) {
    event.preventDefault();
    if (!firstGiven.trim() && !firstSurname.trim()) return;
    setLoading(true);
    setError("");
    try {
      const created = await createPersonCanvas({
        given_name: firstGiven.trim(),
        surname: firstSurname.trim(),
        birth_year: firstBirth ? parseInt(firstBirth, 10) : undefined,
        sex: firstSex,
      });
      const label = `${created.given_name ?? ""} ${created.surname ?? ""}`.trim() || created.id;
      setLocalPeople((current) => mergePeople([{ id: created.id, label }], current));
      setShowCreateFirst(false);
      setFirstGiven("");
      setFirstSurname("");
      setFirstBirth("");
      setRootPersonId(created.id);
      await loadTree(created.id, generations, includeUnproven);
      lastEmittedPerson.current = created.id;
      workspaceStore.dispatch({ type: "selectPerson", person: { id: created.id, label } });
    } catch (err) {
      setError(err instanceof Error ? err.message : t("treeStudio.createError"));
    } finally {
      setLoading(false);
    }
  }

  async function handleLinkOrAddRelative(event: React.FormEvent) {
    event.preventDefault();
    if (!relModal.targetId) return;
    setLoading(true);
    setError("");
    try {
      let relativeId = relModal.existingPersonId;
      if (relModal.mode === "create") {
        if (!relModal.givenName.trim() && !relModal.surname.trim()) {
          setError(t("treeStudio.nameRequired"));
          return;
        }
        const created = await createPersonCanvas({
          given_name: relModal.givenName.trim(),
          surname: relModal.surname.trim(),
          sex: relModal.sex || undefined,
          birth_year: relModal.birthYear ? parseInt(relModal.birthYear, 10) : undefined,
          death_year: relModal.deathYear ? parseInt(relModal.deathYear, 10) : undefined,
          living: relModal.living,
        });
        relativeId = created.id;
        const label = `${created.given_name ?? ""} ${created.surname ?? ""}`.trim() || created.id;
        setLocalPeople((current) => mergePeople(current, [{ id: created.id, label }]));
      }

      if (!relativeId) return;

      if (relModal.role === "father" || relModal.role === "mother") {
        await linkParentChildCanvas({ child_id: relModal.targetId, parent_id: relativeId });
      } else if (relModal.role === "child") {
        await linkParentChildCanvas({ child_id: relativeId, parent_id: relModal.targetId });
      } else if (relModal.role === "spouse") {
        await linkSpouseCanvas({ person_a_id: relModal.targetId, person_b_id: relativeId });
      }

      setRelModal((current) => ({ ...current, isOpen: false }));
      if (rootPersonId) await loadTree(rootPersonId, generations, includeUnproven, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("treeStudio.linkError"));
    } finally {
      setLoading(false);
    }
  }

  const unsupportedLinks = useMemo(
    () => tree?.links.filter((link) => link.dashed).length ?? 0,
    [tree]
  );

  const relativeTitle =
    relModal.role === "father"
      ? t("treeStudio.linkFather")
      : relModal.role === "mother"
        ? t("treeStudio.linkMother")
        : relModal.role === "spouse"
          ? t("treeStudio.linkSpouse")
          : t("treeStudio.linkChild");

  const targetNode = tree?.nodes.find((node) => node.person_id === relModal.targetId);

  return (
    <div className="tree-studio-view" aria-label={t("treeStudio.aria")}>
      <div className="studio-heading">
        <div>
          <h2>{t("treeStudio.title")}</h2>
          <p>{t("treeStudio.subtitle")}</p>
        </div>
        <div className="studio-stats" aria-live="polite">
          {tree && tree.nodes.length > 0 && (
            <>
              <span className="stat-chip">{t("treeStudio.peopleCount", { count: tree.nodes.length })}</span>
              {unsupportedLinks > 0 && (
                <span className="stat-chip stat-chip-warn">
                  {t("treeStudio.unsupportedCount", { count: unsupportedLinks })}
                </span>
              )}
            </>
          )}
        </div>
      </div>

      <div className="studio-toolbar">
        <div className="toolbar-left">
          <label className="field-inline">
            <span>{t("treeStudio.focusLabel")}</span>
            <select
              className="person-omnibox-select"
              value={rootPersonId}
              aria-label={t("treeStudio.focusLabel")}
              onChange={(event) => handleCenterOnPerson(event.target.value)}
            >
              {directory.length === 0 && <option value="">{t("treeStudio.emptyTree")}</option>}
              {directory.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.label}
                </option>
              ))}
            </select>
          </label>

          <label className="field-inline">
            <span>{t("treeStudio.depth")}</span>
            <select
              aria-label={t("treeStudio.depth")}
              value={generations}
              onChange={(event) => handleChangeDepth(parseInt(event.target.value, 10) || 4)}
            >
              {[2, 3, 4, 5, 6].map((count) => (
                <option key={count} value={count}>
                  {t("treeStudio.generationsCount", { count })}
                </option>
              ))}
            </select>
          </label>

          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={includeUnproven}
              onChange={(event) => handleChangeUnproven(event.target.checked)}
            />
            <span>{t("treeStudio.showGapsLabel")}</span>
          </label>
        </div>

        <div className="toolbar-right">
          <button
            type="button"
            className="btn-add-person"
            onClick={() => setShowCreateFirst(true)}
            title={t("treeStudio.newPersonTitle")}
          >
            {t("treeStudio.addPerson")}
          </button>
        </div>
      </div>

      <ErrorBanner message={error} />

      <div className="studio-canvas-layout">
        <div className="canvas-main-area">
          {loading && <div className="canvas-loading-overlay">{t("treeStudio.rendering")}</div>}

          {tree && tree.nodes.length > 0 ? (
            <TreeCanvas
              tree={tree}
              selectedPersonId={selectedNode?.person_id ?? null}
              onSelectPerson={handleSelectNode}
              onOpenChain={onOpenChain}
            />
          ) : (
            <div className="empty-tree-state">
              <span className="empty-icon" aria-hidden="true">
                <svg viewBox="0 0 64 64" width="56" height="56" fill="none" stroke="currentColor" strokeWidth="2.5">
                  <circle cx="32" cy="14" r="7" />
                  <circle cx="17" cy="42" r="7" />
                  <circle cx="47" cy="42" r="7" />
                  <path d="M32 21v9M32 30l-11 7M32 30l11 7M17 49v7h30v-7" />
                </svg>
              </span>
              <h3>{t("treeStudio.startTitle")}</h3>
              <p>{t("treeStudio.startNote")}</p>
              <p className="empty-hint">{t("treeStudio.emptyStateHint")}</p>
              <div className="empty-tree-actions">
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

        {selectedNode ? (
          <ProfileDrawer
            node={selectedNode}
            onClose={() => setSelectedNode(null)}
            onOpenPersonPage={onOpenPersonPage}
            onOpenSection={onOpenSection}
            onAddRelative={(targetId, role) => {
              const node = tree?.nodes.find((item) => item.person_id === targetId);
              const defaultSurname = node ? node.label.split(",")[0]?.trim() ?? "" : "";
              setRelModal({
                ...EMPTY_RELATIVE,
                isOpen: true,
                targetId,
                role,
                surname: role === "spouse" ? "" : defaultSurname,
                sex: role === "father" ? "M" : role === "mother" ? "F" : "M",
              });
            }}
            onPersonUpdated={async () => {
              if (rootPersonId) await loadTree(rootPersonId, generations, includeUnproven, true);
            }}
          />
        ) : (
          <aside className="inspector-empty">
            <p>{t("treeStudio.selectHint")}</p>
          </aside>
        )}
      </div>

      <Dialog
        open={relModal.isOpen}
        title={targetNode ? `${relativeTitle} — ${targetNode.label}` : relativeTitle}
        onClose={() => setRelModal((current) => ({ ...current, isOpen: false }))}
      >
        <form onSubmit={handleLinkOrAddRelative} className="modal-form">
          <div className="segmented-control" role="group">
            <button
              type="button"
              className={`segmented-btn ${relModal.mode === "create" ? "active" : ""}`}
              onClick={() => setRelModal((current) => ({ ...current, mode: "create" }))}
            >
              {t("treeStudio.createNewPerson")}
            </button>
            <button
              type="button"
              className={`segmented-btn ${relModal.mode === "link_existing" ? "active" : ""}`}
              onClick={() => setRelModal((current) => ({ ...current, mode: "link_existing" }))}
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
                    onChange={(event) =>
                      setRelModal((current) => ({ ...current, givenName: event.target.value }))
                    }
                  />
                </label>
                <label>
                  <span>{t("treeStudio.surnames")}</span>
                  <input
                    type="text"
                    required
                    placeholder={t("treeStudio.surnamePlaceholder")}
                    value={relModal.surname}
                    onChange={(event) =>
                      setRelModal((current) => ({ ...current, surname: event.target.value }))
                    }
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
                    onChange={(event) =>
                      setRelModal((current) => ({ ...current, birthYear: event.target.value }))
                    }
                  />
                </label>
                <label>
                  <span>{t("treeStudio.deathYear")}</span>
                  <input
                    type="number"
                    placeholder="2010"
                    value={relModal.deathYear}
                    onChange={(event) =>
                      setRelModal((current) => ({ ...current, deathYear: event.target.value }))
                    }
                  />
                </label>
              </div>

              <div className="form-row">
                <label>
                  <span>{t("treeStudio.sex")}</span>
                  <select
                    value={relModal.sex}
                    onChange={(event) =>
                      setRelModal((current) => ({ ...current, sex: event.target.value }))
                    }
                  >
                    <option value="M">{t("treeStudio.maleM")}</option>
                    <option value="F">{t("treeStudio.femaleF")}</option>
                    <option value="">{t("treeStudio.unspecified")}</option>
                  </select>
                </label>
                <label>
                  <span>{t("treeStudio.livingStatus")}</span>
                  <select
                    value={relModal.living}
                    onChange={(event) =>
                      setRelModal((current) => ({ ...current, living: event.target.value }))
                    }
                  >
                    <option value="yes">{t("treeStudio.livingYes")}</option>
                    <option value="no">{t("treeStudio.livingNo")}</option>
                    <option value="unknown">{t("treeStudio.livingUnknown")}</option>
                  </select>
                </label>
              </div>
            </>
          ) : (
            <label>
              <span>{t("treeStudio.selectPerson")}</span>
              <select
                required
                value={relModal.existingPersonId}
                onChange={(event) =>
                  setRelModal((current) => ({ ...current, existingPersonId: event.target.value }))
                }
              >
                <option value="">{t("treeStudio.choosePerson")}</option>
                {directory
                  .filter((person) => person.id !== relModal.targetId)
                  .map((person) => (
                    <option key={person.id} value={person.id}>
                      {person.label}
                    </option>
                  ))}
              </select>
            </label>
          )}

          <div className="modal-actions">
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setRelModal((current) => ({ ...current, isOpen: false }))}
            >
              {t("dialog.cancel")}
            </button>
            <button type="submit" className="btn-primary" disabled={loading}>
              {loading ? t("treeStudio.linking") : t("treeStudio.linkRelationship")}
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={showCreateFirst}
        title={t("treeStudio.createPersonTitle")}
        onClose={() => setShowCreateFirst(false)}
      >
        <form onSubmit={handleCreateFirstPerson} className="modal-form">
          <div className="form-row">
            <label>
              <span>{t("treeStudio.givenNames")}</span>
              <input
                type="text"
                required
                placeholder={t("treeStudio.givenPlaceholderFirst")}
                value={firstGiven}
                onChange={(event) => setFirstGiven(event.target.value)}
              />
            </label>
            <label>
              <span>{t("treeStudio.surnames")}</span>
              <input
                type="text"
                required
                placeholder={t("treeStudio.surnamePlaceholder")}
                value={firstSurname}
                onChange={(event) => setFirstSurname(event.target.value)}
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
                onChange={(event) => setFirstBirth(event.target.value)}
              />
            </label>
            <label>
              <span>{t("treeStudio.sex")}</span>
              <select value={firstSex} onChange={(event) => setFirstSex(event.target.value)}>
                <option value="M">{t("treeStudio.male")}</option>
                <option value="F">{t("treeStudio.female")}</option>
              </select>
            </label>
          </div>

          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={() => setShowCreateFirst(false)}>
              {t("dialog.cancel")}
            </button>
            <button type="submit" className="btn-primary">
              {t("treeStudio.createPerson")}
            </button>
          </div>
        </form>
      </Dialog>

      <GedcomStudioModal
        isOpen={isGedcomModalOpen}
        onClose={() => setIsGedcomModalOpen(false)}
        onImportComplete={() => {
          if (providedPeople === undefined) {
            fetchPeopleDirectory()
              .then((entries) => setLocalPeople(entries))
              .catch(() => undefined);
          }
          if (rootPersonId) void loadTree(rootPersonId, generations, includeUnproven, true);
          onRefreshWorkspace?.();
        }}
        onRefresh={onRefreshWorkspace}
      />
    </div>
  );
}

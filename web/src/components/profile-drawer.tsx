import { useEffect, useState } from "react";

import {
  deletePersonCanvas,
  fetchPersonPage,
  fetchPersonRelationships,
  PersonPage,
  PersonRelationship,
  removeRelationship,
  TreeNode,
  updatePersonCanvas,
} from "../lib/api";
import { useLocale, type MessageKey } from "../lib/i18n";
import { reportUrl } from "../lib/report-links";
import { relationLabel } from "../lib/tree-format";
import { ConfirmDialog } from "./dialog";
import { ErrorBanner } from "./error-banner";

type InspectorTab = "overview" | "family" | "edit";

interface ProfileDrawerProps {
  node: TreeNode | null;
  onClose: () => void;
  onOpenPersonPage: (personId: string) => void;
  onAddRelative: (targetPersonId: string, role: "father" | "mother" | "spouse" | "child") => void;
  onPersonUpdated?: () => void;
  onOpenSection?: (section: string) => void;
}

const LIVING_STATUS_KEYS: Record<string, MessageKey> = {
  living: "drawer.living.living",
  "not living": "drawer.living.notLiving",
  undecidable: "drawer.living.undecidable",
};

const LIVING_SOURCE_KEYS: Record<string, MessageKey> = {
  "the record": "drawer.source.record",
  "the heuristic": "drawer.source.heuristic",
};

function parseLabel(label: string): { given: string; surname: string } {
  const raw = label.replace(/\//g, "").trim();
  if (raw.includes(",")) {
    const [surname, ...rest] = raw.split(",");
    return { surname: surname.trim(), given: rest.join(" ").trim() };
  }
  const parts = raw.split(/\s+/).filter(Boolean);
  if (parts.length > 1) {
    return { given: parts.slice(0, -1).join(" "), surname: parts[parts.length - 1] };
  }
  return { given: raw, surname: "" };
}

export function ProfileDrawer({
  node,
  onClose,
  onOpenPersonPage,
  onAddRelative,
  onPersonUpdated,
  onOpenSection,
}: ProfileDrawerProps) {
  const { t, locale } = useLocale();
  const [tab, setTab] = useState<InspectorTab>("overview");
  const [copied, setCopied] = useState(false);
  const [page, setPage] = useState<PersonPage | null>(null);
  const [relationships, setRelationships] = useState<PersonRelationship[]>([]);
  const [loadingRels, setLoadingRels] = useState(false);
  const [loadingPage, setLoadingPage] = useState(false);
  const [relActionBusy, setRelActionBusy] = useState<string | null>(null);

  const [givenName, setGivenName] = useState("");
  const [surname, setSurname] = useState("");
  const [sex, setSex] = useState("M");
  const [birthYear, setBirthYear] = useState("");
  const [deathYear, setDeathYear] = useState("");
  const [living, setLiving] = useState("unknown");
  const [savingEdit, setSavingEdit] = useState(false);
  const [editError, setEditError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [pending, setPending] = useState<
    { kind: "unlink"; rel: PersonRelationship } | { kind: "delete" } | null
  >(null);

  async function loadRelationships(id: string) {
    setLoadingRels(true);
    try {
      setRelationships(await fetchPersonRelationships(id));
    } catch (cause) {
      setRelationships([]);
      setLoadError(cause instanceof Error ? cause.message : t("drawer.loadRelationshipsError"));
    } finally {
      setLoadingRels(false);
    }
  }

  // Populate fields and prefetch the page snapshot whenever the selected node changes.
  useEffect(() => {
    if (!node) return;
    setTab("overview");
    setEditError("");
    setActionError("");
    setPage(null);
    const parsed = parseLabel(node.label);
    setGivenName(parsed.given);
    setSurname(parsed.surname);
    setSex("M");
    setBirthYear(node.birth_year !== null ? String(node.birth_year) : "");
    setDeathYear(node.death_year !== null ? String(node.death_year) : "");
    setLiving(node.death_year !== null ? "no" : "unknown");
    loadRelationships(node.person_id);

    let cancelled = false;
    setLoadingPage(true);
    fetchPersonPage(node.person_id)
      .then((pg) => {
        if (cancelled || !pg) return;
        setPage(pg);
        if (pg.person.sex) setSex(pg.person.sex);
        if (pg.person.birth_year !== null) setBirthYear(String(pg.person.birth_year));
        if (pg.person.death_year !== null) setDeathYear(String(pg.person.death_year));
        if (pg.living) setLiving(pg.living.status === "living" ? "yes" : pg.living.status === "not living" ? "no" : "unknown");
      })
      .catch((cause) => {
        if (!cancelled) {
          setLoadError(cause instanceof Error ? cause.message : t("drawer.loadPageError"));
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingPage(false);
      });
    return () => {
      cancelled = true;
    };
    // loadRelationships is stable enough for this effect's lifetime; node identity drives it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [node]);

  if (!node) return null;
  const activeNode = node;

  function copyId() {
    void navigator.clipboard?.writeText(activeNode.person_id);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  }

  async function handleSaveEdit(event: React.FormEvent) {
    event.preventDefault();
    if (!node) return;
    if (!givenName.trim() && !surname.trim()) {
      setEditError(t("drawer.nameRequired"));
      return;
    }
    setSavingEdit(true);
    setEditError("");
    try {
      await updatePersonCanvas(node.person_id, {
        given_name: givenName.trim(),
        surname: surname.trim(),
        sex: sex || undefined,
        birth_year: birthYear ? parseInt(birthYear, 10) : null,
        death_year: deathYear ? parseInt(deathYear, 10) : null,
        living,
      });
      setTab("overview");
      if (onPersonUpdated) onPersonUpdated();
    } catch (err) {
      setEditError(err instanceof Error ? err.message : t("drawer.saveError"));
    } finally {
      setSavingEdit(false);
    }
  }

  async function handleUnlinkRelationship(rel: PersonRelationship) {
    if (!node) return;
    setActionError("");
    setPending(null);
    setRelActionBusy(rel.claim_id);
    try {
      await removeRelationship(rel.claim_id, node.person_id, rel.person_id);
      await loadRelationships(node.person_id);
      if (onPersonUpdated) onPersonUpdated();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : t("drawer.unlinkError"));
    } finally {
      setRelActionBusy(null);
    }
  }

  async function handleDeletePerson() {
    if (!node) return;
    setActionError("");
    setPending(null);
    try {
      await deletePersonCanvas(node.person_id);
      onClose();
      if (onPersonUpdated) onPersonUpdated();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : t("drawer.deleteError"));
    }
  }

  const hasDates = node.birth_year !== null || node.death_year !== null;
  const lifespan = hasDates
    ? `${node.birth_year ?? "?"} – ${node.death_year ?? t("drawer.present")}`
    : t("drawer.noDates");
  const generationWords =
    node.generation === 0
      ? t("drawer.rootPerson")
      : node.generation > 0
        ? t("drawer.ancestor", { count: node.generation })
        : t("drawer.descendant", { count: node.generation });

  const livingStatusKey = page?.living.status ? LIVING_STATUS_KEYS[page.living.status] : undefined;
  const livingSourceKey = page?.living.source ? LIVING_SOURCE_KEYS[page.living.source] : undefined;
  const relationName = relationLabel(node.relation, locale);
  const initials = node.label
    .replace(/\//g, " ")
    .split(/[\s,]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");

  const researchTools: Array<{ key: MessageKey; section: string }> = [
    { key: "drawer.openTimeline", section: "timeline" },
    { key: "drawer.openMap", section: "world-map" },
    { key: "drawer.openDeepResearch", section: "deep-research" },
    { key: "drawer.openIngest", section: "ingest" },
  ];

  return (
    <aside className="profile-drawer" aria-label={t("drawer.aria")}>
      <div className="drawer-header">
        <div className="drawer-identity">
          <div className="drawer-avatar" aria-hidden="true">
            {initials || "?"}
          </div>
          <div className="drawer-title-group">
            <span className="drawer-relation-tag">{relationName || t("relation.self")}</span>
            <h3 className="drawer-name">{node.label}</h3>
            <span className="drawer-lifespan">{lifespan}</span>
          </div>
        </div>
        <button
          type="button"
          className="btn-close-drawer"
          onClick={onClose}
          aria-label={t("dialog.close")}
        >
          ✕
        </button>
      </div>

      <div className="drawer-tabs" role="tablist" aria-label={t("drawer.aria")}>
        {(["overview", "family", "edit"] as const).map((item) => (
          <button
            key={item}
            type="button"
            role="tab"
            aria-selected={tab === item}
            className={`drawer-tab ${tab === item ? "active" : ""}`}
            onClick={() => setTab(item)}
          >
            {t(item === "overview" ? "drawer.tab.overview" : item === "family" ? "drawer.tab.family" : "drawer.tab.edit")}
          </button>
        ))}
      </div>

      <div className="drawer-body">
        <ErrorBanner message={loadError} />
        <ErrorBanner message={actionError} />

        {tab === "overview" && (
          <>
            <div className="vitals-box">
              <div className="vital-item">
                <span className="vital-label">{t("drawer.lifespan")}</span>
                <span className="vital-value">{lifespan}</span>
              </div>
              <div className="vital-item">
                <span className="vital-label">{t("drawer.generation")}</span>
                <span className="vital-value">{generationWords}</span>
              </div>
              <div className="vital-item vital-item-stack">
                <span className="vital-label">{t("drawer.recordId")}</span>
                <div className="id-row">
                  <code>{node.person_id}</code>
                  <button type="button" className="btn-copy" onClick={copyId}>
                    {copied ? t("drawer.copied") : t("drawer.copy")}
                  </button>
                </div>
              </div>
            </div>

            <div className={`living-card ${page ? `living-${page.living.status.replace(/\s+/g, "-")}` : ""}`}>
              <span className="living-card-label">{t("drawer.livingStatus")}</span>
              {loadingPage && !page ? (
                <span className="muted">{t("setup.loading")}</span>
              ) : page && livingStatusKey ? (
                <>
                  <strong>{t(livingStatusKey)}</strong>
                  <span className="living-source">
                    {t("drawer.livingSource", {
                      status: t(livingStatusKey),
                      source: livingSourceKey ? t(livingSourceKey) : page.living.source,
                    })}
                  </span>
                  {page.living.reason && (
                    <span className="living-reason" title={page.living.reason}>
                      {t("drawer.livingReason")}: {page.living.reason}
                    </span>
                  )}
                </>
              ) : (
                <span className="muted">{t("drawer.noLivingStatus")}</span>
              )}
            </div>

            {node.contested && (
              <div className="drawer-alert-contested" role="note">
                <strong>{t("drawer.contestedTitle")}</strong>
                <span>{t("drawer.contestedNote")}</span>
              </div>
            )}
            {node.caveat && <div className="drawer-caveat">{node.caveat}</div>}

            {page && (
              <div className="research-stats">
                <div className="research-stat">
                  <strong>{page.timeline.entries.length}</strong>
                  <span>{t("drawer.timelineFacts")}</span>
                </div>
                <div className="research-stat">
                  <strong>{page.conflicts.filter((conflict) => !conflict.resolved).length}</strong>
                  <span>{t("drawer.openConflicts")}</span>
                </div>
              </div>
            )}

            <section className="drawer-section">
              <h4>{t("drawer.researchTools")}</h4>
              <div className="research-tools-grid">
                {researchTools.map((tool) => (
                  <button
                    key={tool.section}
                    type="button"
                    className="btn-tool-link"
                    onClick={() => onOpenSection?.(tool.section)}
                    disabled={!onOpenSection}
                  >
                    {t(tool.key)}
                  </button>
                ))}
                <button
                  type="button"
                  className="btn-tool-link btn-tool-primary"
                  onClick={() => onOpenPersonPage(node.person_id)}
                >
                  {t("drawer.openProfile")}
                </button>
                <a
                  className="btn-tool-link"
                  href={reportUrl(node.person_id)}
                  target="_blank"
                  rel="noopener"
                >
                  {t("drawer.printReport")}
                </a>
              </div>
            </section>

            <div className="drawer-footer-actions">
              <button
                type="button"
                className="btn-danger-link"
                onClick={() => setPending({ kind: "delete" })}
              >
                {t("drawer.deletePerson")}
              </button>
            </div>
          </>
        )}

        {tab === "family" && (
          <>
            <div className="drawer-section">
              <div className="drawer-section-head">
                <h4>{t("drawer.familyTitle")}</h4>
                <button
                  type="button"
                  className="btn-icon-subtle"
                  onClick={() => loadRelationships(node.person_id)}
                  title={t("drawer.refreshRelationships")}
                  aria-label={t("drawer.refreshRelationships")}
                >
                  ↻
                </button>
              </div>
              {loadingRels ? (
                <p className="muted">{t("drawer.loadingRelationships")}</p>
              ) : relationships.length === 0 ? (
                <p className="muted">{t("drawer.noRelationships")}</p>
              ) : (
                <div className="relationship-list">
                  {relationships.map((rel) => (
                    <div key={`${rel.claim_id}-${rel.person_id}`} className="relationship-card">
                      <div className="relationship-main">
                        <span className={`relationship-tag role-${rel.role}`}>{rel.label}</span>
                        <span className="relationship-name">{rel.name.replace(/\//g, "")}</span>
                        {rel.lifespan && <span className="relationship-life">{rel.lifespan}</span>}
                      </div>
                      <button
                        type="button"
                        className="btn-unlink"
                        onClick={() => setPending({ kind: "unlink", rel })}
                        disabled={relActionBusy === rel.claim_id}
                        title={t("drawer.unlinkTitle")}
                      >
                        {relActionBusy === rel.claim_id ? "…" : t("drawer.unlink")}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="drawer-section">
              <h4>{t("drawer.addRelationship")}</h4>
              <div className="quick-rel-actions">
                <button
                  type="button"
                  className="btn-rel-action father"
                  onClick={() => onAddRelative(node.person_id, "father")}
                >
                  {t("drawer.father")}
                </button>
                <button
                  type="button"
                  className="btn-rel-action mother"
                  onClick={() => onAddRelative(node.person_id, "mother")}
                >
                  {t("drawer.mother")}
                </button>
                <button
                  type="button"
                  className="btn-rel-action spouse"
                  onClick={() => onAddRelative(node.person_id, "spouse")}
                >
                  {t("drawer.spouse")}
                </button>
                <button
                  type="button"
                  className="btn-rel-action child"
                  onClick={() => onAddRelative(node.person_id, "child")}
                >
                  {t("drawer.child")}
                </button>
              </div>
            </div>
          </>
        )}

        {tab === "edit" && (
          <form onSubmit={handleSaveEdit} className="drawer-edit-form">
            {editError && (
              <div className="error-banner" role="alert">
                {editError}
              </div>
            )}
            <label>
              <span>{t("drawer.editGiven")}</span>
              <input
                type="text"
                value={givenName}
                onChange={(event) => setGivenName(event.target.value)}
                placeholder={t("treeStudio.givenPlaceholder")}
              />
            </label>
            <label>
              <span>{t("drawer.editSurname")}</span>
              <input
                type="text"
                value={surname}
                onChange={(event) => setSurname(event.target.value)}
                placeholder={t("treeStudio.surnamePlaceholder")}
              />
            </label>
            <div className="form-row">
              <label>
                <span>{t("drawer.editSex")}</span>
                <select value={sex} onChange={(event) => setSex(event.target.value)}>
                  <option value="M">{t("drawer.sexM")}</option>
                  <option value="F">{t("drawer.sexF")}</option>
                  <option value="">{t("drawer.sexUnspecified")}</option>
                </select>
              </label>
              <label>
                <span>{t("drawer.editLiving")}</span>
                <select value={living} onChange={(event) => setLiving(event.target.value)}>
                  <option value="yes">{t("treeStudio.livingYes")}</option>
                  <option value="no">{t("treeStudio.livingNo")}</option>
                  <option value="unknown">{t("treeStudio.livingUnknown")}</option>
                </select>
              </label>
            </div>
            <div className="form-row">
              <label>
                <span>{t("drawer.editBirth")}</span>
                <input
                  type="number"
                  min="1"
                  max="9999"
                  value={birthYear}
                  onChange={(event) => setBirthYear(event.target.value)}
                />
              </label>
              <label>
                <span>{t("drawer.editDeath")}</span>
                <input
                  type="number"
                  min="1"
                  max="9999"
                  value={deathYear}
                  onChange={(event) => setDeathYear(event.target.value)}
                />
              </label>
            </div>
            <div className="drawer-edit-actions">
              <button type="button" className="btn-secondary" onClick={() => setTab("overview")}>
                {t("drawer.cancel")}
              </button>
              <button type="submit" className="btn-primary" disabled={savingEdit}>
                {savingEdit ? t("drawer.saving") : t("drawer.save")}
              </button>
            </div>
          </form>
        )}
      </div>

      <ConfirmDialog
        open={pending !== null}
        title={pending?.kind === "unlink" ? t("drawer.unlinkConfirm") : t("drawer.deleteConfirm")}
        message={
          pending?.kind === "unlink"
            ? t("drawer.unlinkMessage", { label: pending.rel.label, name: pending.rel.name })
            : pending?.kind === "delete"
              ? t("drawer.deleteMessage", { name: node.label })
              : ""
        }
        confirmLabel={
          pending?.kind === "unlink"
            ? t("drawer.unlinkAction")
            : pending?.kind === "delete"
              ? t("drawer.delete")
              : undefined
        }
        danger
        onConfirm={() => {
          if (pending?.kind === "unlink") handleUnlinkRelationship(pending.rel);
          else if (pending?.kind === "delete") handleDeletePerson();
        }}
        onCancel={() => setPending(null)}
      />
    </aside>
  );
}

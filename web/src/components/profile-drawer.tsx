import { useEffect, useState } from "react";
import {
  deletePersonCanvas,
  fetchPersonPage,
  fetchPersonRelationships,
  PersonRelationship,
  removeRelationship,
  TreeNode,
  updatePersonCanvas,
} from "../lib/api";
import { relationLabel } from "../lib/tree-format";
import { ConfirmDialog } from "./dialog";
import { ErrorBanner } from "./error-banner";

interface ProfileDrawerProps {
  node: TreeNode | null;
  onClose: () => void;
  onOpenPersonPage: (personId: string) => void;
  onAddRelative: (targetPersonId: string, role: "father" | "mother" | "spouse" | "child") => void;
  onPersonUpdated?: () => void;
}

export function ProfileDrawer({
  node,
  onClose,
  onOpenPersonPage,
  onAddRelative,
  onPersonUpdated,
}: ProfileDrawerProps) {
  const [copied, setCopied] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const [relationships, setRelationships] = useState<PersonRelationship[]>([]);
  const [loadingRels, setLoadingRels] = useState(false);
  const [relActionBusy, setRelActionBusy] = useState<string | null>(null);

  // Edit form state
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

  async function loadRelationships(personId: string) {
    setLoadingRels(true);
    try {
      const rels = await fetchPersonRelationships(personId);
      setRelationships(rels);
    } catch (cause) {
      setRelationships([]);
      setLoadError(
        cause instanceof Error ? cause.message : "No se pudieron cargar las relaciones."
      );
    } finally {
      setLoadingRels(false);
    }
  }

  // Populate edit fields when node changes
  useEffect(() => {
    if (!node) return;
    setIsEditing(false);
    setEditError("");
    loadRelationships(node.person_id);

    // Initial best-effort parse from label e.g. "Surname, Given" or "Given Surname"
    const rawLabel = node.label.replace(/\//g, "").trim();
    if (rawLabel.includes(",")) {
      const parts = rawLabel.split(",");
      setSurname(parts[0].trim());
      setGivenName(parts.slice(1).join(" ").trim());
    } else {
      const parts = rawLabel.split(/\s+/);
      if (parts.length > 1) {
        setGivenName(parts.slice(0, -1).join(" "));
        setSurname(parts[parts.length - 1]);
      } else {
        setGivenName(rawLabel);
        setSurname("");
      }
    }

    setBirthYear(node.birth_year !== null ? String(node.birth_year) : "");
    setDeathYear(node.death_year !== null ? String(node.death_year) : "");
    setLiving(node.death_year !== null ? "no" : "unknown");

    // Fetch full page to get exact sex and living status
    fetchPersonPage(node.person_id)
      .then((pg) => {
        if (pg?.person) {
          if (pg.person.sex) setSex(pg.person.sex);
          if (pg.person.birth_year) setBirthYear(String(pg.person.birth_year));
          if (pg.person.death_year) setDeathYear(String(pg.person.death_year));
          if (pg.living) setLiving(pg.living.status);
        }
      })
      .catch((cause) => {
        setLoadError(
          cause instanceof Error ? cause.message : "No se pudo leer la ficha completa."
        );
      });
  }, [node]);

  if (!node) return null;

  function copyId() {
    if (node) {
      navigator.clipboard.writeText(node.person_id);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!node) return;
    if (!givenName.trim() && !surname.trim()) {
      setEditError("Ingresa al menos un nombre o apellido.");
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
      setIsEditing(false);
      if (onPersonUpdated) onPersonUpdated();
    } catch (err) {
      setEditError(err instanceof Error ? err.message : "Error guardando cambios.");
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
      setActionError(err instanceof Error ? err.message : "Error al desvincular parentesco.");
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
      setActionError(err instanceof Error ? err.message : "Error eliminando persona.");
    }
  }

  const lifespan =
    node.birth_year !== null || node.death_year !== null
      ? `${node.birth_year ?? "?"} - ${node.death_year ?? "Presente"}`
      : "Fechas no registradas";

  return (
    <aside className="profile-drawer" aria-label="person profile card">
      <div className="drawer-header">
        <div className="drawer-title-group">
          <span className="drawer-relation-tag">{relationLabel(node.relation) || "Pariente"}</span>
          <h3 className="drawer-name">{node.label}</h3>
        </div>
        <button type="button" className="btn-close-drawer" onClick={onClose} aria-label="Cerrar">
          ✕
        </button>
      </div>

      <div className="drawer-body">
        <ErrorBanner message={loadError} />
        <ErrorBanner message={actionError} />
        {/* Switcher: Details vs Edit */}
        <div style={{ display: "flex", gap: "6px", marginBottom: "12px" }}>
          <button
            type="button"
            className={`btn-tab-switch ${!isEditing ? "active" : ""}`}
            onClick={() => setIsEditing(false)}
            style={{
              flex: 1,
              padding: "6px",
              borderRadius: "4px",
              border: "1px solid #cbd5e1",
              background: !isEditing ? "#0f172a" : "#f8fafc",
              color: !isEditing ? "#ffffff" : "#475569",
              fontSize: "0.8rem",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            📋 Ficha & Familia
          </button>
          <button
            type="button"
            className={`btn-tab-switch ${isEditing ? "active" : ""}`}
            onClick={() => setIsEditing(true)}
            style={{
              flex: 1,
              padding: "6px",
              borderRadius: "4px",
              border: "1px solid #cbd5e1",
              background: isEditing ? "#0f172a" : "#f8fafc",
              color: isEditing ? "#ffffff" : "#475569",
              fontSize: "0.8rem",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            ✏️ Editar Datos
          </button>
        </div>

        {isEditing ? (
          /* Edit Form */
          <form onSubmit={handleSaveEdit} className="drawer-edit-form" style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
            {editError && <div className="error-banner" style={{ margin: "4px 0", padding: "6px 8px", fontSize: "0.8rem" }}>{editError}</div>}

            <label style={{ display: "flex", flexDirection: "column", fontSize: "0.8rem", fontWeight: 600, color: "#334155" }}>
              Nombre de Pila:
              <input
                type="text"
                required
                value={givenName}
                onChange={(e) => setGivenName(e.target.value)}
                placeholder="ej. Arnoldo"
                style={{ padding: "6px 8px", borderRadius: "4px", border: "1px solid #cbd5e1", marginTop: "2px" }}
              />
            </label>

            <label style={{ display: "flex", flexDirection: "column", fontSize: "0.8rem", fontWeight: 600, color: "#334155" }}>
              Apellidos:
              <input
                type="text"
                required
                value={surname}
                onChange={(e) => setSurname(e.target.value)}
                placeholder="ej. Miron"
                style={{ padding: "6px 8px", borderRadius: "4px", border: "1px solid #cbd5e1", marginTop: "2px" }}
              />
            </label>

            <div style={{ display: "flex", gap: "8px" }}>
              <label style={{ flex: 1, display: "flex", flexDirection: "column", fontSize: "0.8rem", fontWeight: 600, color: "#334155" }}>
                Sexo:
                <select
                  value={sex}
                  onChange={(e) => setSex(e.target.value)}
                  style={{ padding: "6px 8px", borderRadius: "4px", border: "1px solid #cbd5e1", marginTop: "2px" }}
                >
                  <option value="M">Masculino (M)</option>
                  <option value="F">Femenino (F)</option>
                  <option value="">No especificado</option>
                </select>
              </label>

              <label style={{ flex: 1, display: "flex", flexDirection: "column", fontSize: "0.8rem", fontWeight: 600, color: "#334155" }}>
                Estado:
                <select
                  value={living}
                  onChange={(e) => setLiving(e.target.value)}
                  style={{ padding: "6px 8px", borderRadius: "4px", border: "1px solid #cbd5e1", marginTop: "2px" }}
                >
                  <option value="yes">Vivo</option>
                  <option value="no">Fallecido</option>
                  <option value="unknown">Desconocido</option>
                </select>
              </label>
            </div>

            <div style={{ display: "flex", gap: "8px" }}>
              <label style={{ flex: 1, display: "flex", flexDirection: "column", fontSize: "0.8rem", fontWeight: 600, color: "#334155" }}>
                Año Nacimiento:
                <input
                  type="number"
                  min="1"
                  max="9999"
                  placeholder="ej. 1945"
                  value={birthYear}
                  onChange={(e) => setBirthYear(e.target.value)}
                  style={{ padding: "6px 8px", borderRadius: "4px", border: "1px solid #cbd5e1", marginTop: "2px" }}
                />
              </label>

              <label style={{ flex: 1, display: "flex", flexDirection: "column", fontSize: "0.8rem", fontWeight: 600, color: "#334155" }}>
                Año Defunción:
                <input
                  type="number"
                  min="1"
                  max="9999"
                  placeholder="ej. 2010"
                  value={deathYear}
                  onChange={(e) => setDeathYear(e.target.value)}
                  style={{ padding: "6px 8px", borderRadius: "4px", border: "1px solid #cbd5e1", marginTop: "2px" }}
                />
              </label>
            </div>

            <div style={{ display: "flex", gap: "8px", marginTop: "8px" }}>
              <button
                type="button"
                onClick={() => setIsEditing(false)}
                style={{
                  flex: 1,
                  padding: "8px",
                  borderRadius: "4px",
                  border: "1px solid #94a3b8",
                  background: "#f1f5f9",
                  color: "#334155",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={savingEdit}
                style={{
                  flex: 1,
                  padding: "8px",
                  borderRadius: "4px",
                  border: "none",
                  background: "#16a34a",
                  color: "#ffffff",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {savingEdit ? "Guardando..." : "💾 Guardar"}
              </button>
            </div>
          </form>
        ) : (
          /* View Mode */
          <>
            <div className="vitals-box">
              <div className="vital-item">
                <span className="vital-label">Período de Vida:</span>
                <span className="vital-value">{lifespan}</span>
              </div>
              <div className="vital-item">
                <span className="vital-label">Generación Relativa:</span>
                <span className="vital-value">
                  {node.generation === 0
                    ? "Persona Raíz (0)"
                    : node.generation > 0
                    ? `Antepasado (+${node.generation})`
                    : `Descendiente (${node.generation})`}
                </span>
              </div>
              <div className="vital-item">
                <span className="vital-label">ID de Registro:</span>
                <div className="id-row">
                  <code>{node.person_id}</code>
                  <button type="button" className="btn-copy" onClick={copyId}>
                    {copied ? "✓ Copiado" : "Copiar"}
                  </button>
                </div>
              </div>
            </div>

            {node.contested && (
              <div className="drawer-alert-contested">
                <strong>⚠️ Parentesco Disputado:</strong> Existen hipótesis en conflicto en el corpus documental.
              </div>
            )}

            {node.caveat && (
              <div className="drawer-caveat">
                <em>{node.caveat}</em>
              </div>
            )}

            {/* Existing Relationships List with Unlink Action */}
            <div className="drawer-section" style={{ marginTop: "14px" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "6px" }}>
                <h4 style={{ margin: 0 }}>Relaciones Familiares</h4>
                <button
                  type="button"
                  onClick={() => loadRelationships(node.person_id)}
                  style={{ background: "none", border: "none", cursor: "pointer", fontSize: "0.75rem", color: "#64748b" }}
                  title="Refrescar relaciones"
                >
                  🔄
                </button>
              </div>

              {loadingRels ? (
                <p style={{ fontSize: "0.8rem", color: "#64748b" }}>Cargando relaciones...</p>
              ) : relationships.length === 0 ? (
                <p style={{ fontSize: "0.8rem", color: "#94a3b8", fontStyle: "italic" }}>
                  Sin relaciones vinculadas aún.
                </p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                  {relationships.map((rel) => (
                    <div
                      key={`${rel.claim_id}-${rel.person_id}`}
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        padding: "6px 8px",
                        background: "#f8fafc",
                        border: "1px solid #e2e8f0",
                        borderRadius: "6px",
                        fontSize: "0.8rem",
                      }}
                    >
                      <div style={{ display: "flex", flexDirection: "column" }}>
                        <span style={{ fontWeight: 600, color: "#1e293b" }}>
                          <span
                            style={{
                              fontSize: "0.7rem",
                              fontWeight: 700,
                              background: rel.role === "spouse" ? "#fce7f3" : rel.role === "parent" ? "#e0e7ff" : "#fef3c7",
                              color: rel.role === "spouse" ? "#be185d" : rel.role === "parent" ? "#3730a3" : "#b45309",
                              padding: "2px 5px",
                              borderRadius: "4px",
                              marginRight: "6px",
                            }}
                          >
                            {rel.label}
                          </span>
                          {rel.name.replace(/\//g, "")}
                        </span>
                        {rel.lifespan && (
                          <span style={{ fontSize: "0.7rem", color: "#64748b", marginLeft: "2px" }}>
                            {rel.lifespan}
                          </span>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => setPending({ kind: "unlink", rel })}
                        disabled={relActionBusy === rel.claim_id}
                        title="Desvincular esta relación"
                        style={{
                          background: "#fee2e2",
                          color: "#b91c1c",
                          border: "1px solid #fca5a5",
                          borderRadius: "4px",
                          padding: "3px 6px",
                          fontSize: "0.7rem",
                          fontWeight: 700,
                          cursor: "pointer",
                        }}
                      >
                        {relActionBusy === rel.claim_id ? "..." : "✕ Desvincular"}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Quick Add Relative */}
            <div className="drawer-section">
              <h4>Vincular Nuevo Parentesco</h4>
              <div className="quick-rel-actions">
                <button
                  type="button"
                  className="btn-rel-action father"
                  onClick={() => onAddRelative(node.person_id, "father")}
                >
                  + Padre
                </button>
                <button
                  type="button"
                  className="btn-rel-action mother"
                  onClick={() => onAddRelative(node.person_id, "mother")}
                >
                  + Madre
                </button>
                <button
                  type="button"
                  className="btn-rel-action spouse"
                  onClick={() => onAddRelative(node.person_id, "spouse")}
                >
                  + Cónyuge
                </button>
                <button
                  type="button"
                  className="btn-rel-action child"
                  onClick={() => onAddRelative(node.person_id, "child")}
                >
                  + Hijo/a
                </button>
              </div>
            </div>

            {/* Full Profile & Danger Zone */}
            <div className="drawer-footer-actions" style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
              <button
                type="button"
                className="btn-full-profile"
                onClick={() => onOpenPersonPage(node.person_id)}
              >
                📖 Abrir Ficha Completa, Cronología & Cadena
              </button>

              <button
                type="button"
                onClick={() => setPending({ kind: "delete" })}
                style={{
                  background: "transparent",
                  color: "#dc2626",
                  border: "1px dashed #fca5a5",
                  borderRadius: "6px",
                  padding: "6px 8px",
                  fontSize: "0.75rem",
                  cursor: "pointer",
                  marginTop: "6px",
                }}
              >
                🗑️ Eliminar Persona del Árbol
              </button>
            </div>
          </>
        )}
      </div>

      <ConfirmDialog
        open={pending !== null}
        title={pending?.kind === "unlink" ? "Desvincular relación" : "Eliminar persona"}
        message={
          pending?.kind === "unlink"
            ? `¿Desvincular relación (${pending.rel.label}) con "${pending.rel.name}"?`
            : pending?.kind === "delete"
              ? `¿Eliminar a "${node.label}" del árbol genealógico? Esta acción retirará a la persona y sus relaciones en este árbol.`
              : ""
        }
        confirmLabel={pending?.kind === "unlink" ? "Desvincular" : "Eliminar"}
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

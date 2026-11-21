import { useEffect, useRef, useState } from "react";
import { Tree, TreeLink, TreeNode, createPersonCanvas, linkParentChildCanvas, linkSpouseCanvas } from "../lib/api";
import { relationLabel } from "../lib/tree-format";

interface TreeCanvasProps {
  tree: Tree;
  selectedPersonId: string | null;
  onSelectPerson: (personId: string) => void;
  onOpenChain?: (claimId: string) => void;
  onTreeMutated?: () => void;
}

interface RelativeModalState {
  isOpen: boolean;
  targetPersonId: string;
  targetPersonName: string;
  role: "father" | "mother" | "spouse" | "child";
}

interface LayoutNode {
  node: TreeNode;
  x: number;
  y: number;
  width: number;
  height: number;
}

export function TreeCanvas({
  tree,
  selectedPersonId,
  onSelectPerson,
  onOpenChain,
  onTreeMutated,
}: TreeCanvasProps) {
  // Pan and zoom state
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 120, y: 180 });
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });

  // Quick add relative modal
  const [modal, setModal] = useState<RelativeModalState>({
    isOpen: false,
    targetPersonId: "",
    targetPersonName: "",
    role: "father",
  });
  const [relGivenName, setRelGivenName] = useState("");
  const [relSurname, setRelSurname] = useState("");
  const [relBirthYear, setRelBirthYear] = useState<string>("");
  const [relDeathYear, setRelDeathYear] = useState<string>("");
  const [relLiving, setRelLiving] = useState<string>("yes");
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState("");

  const canvasRef = useRef<HTMLDivElement>(null);

  // Mouse wheel zoom
  useEffect(() => {
    const el = canvasRef.current;
    if (!el) return;
    const handleWheel = (e: WheelEvent) => {
      e.preventDefault();
      const zoomFactor = e.deltaY < 0 ? 1.1 : 0.9;
      setZoom((prev) => Math.max(0.3, Math.min(2.5, prev * zoomFactor)));
    };
    el.addEventListener("wheel", handleWheel, { passive: false });
    return () => el.removeEventListener("wheel", handleWheel);
  }, []);

  function handleMouseDown(e: React.MouseEvent) {
    if ((e.target as HTMLElement).closest(".tree-node-card") || (e.target as HTMLElement).closest(".canvas-controls")) {
      return;
    }
    setIsDragging(true);
    setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
  }

  function handleMouseMove(e: React.MouseEvent) {
    if (!isDragging) return;
    setPan({ x: e.clientX - dragStart.x, y: e.clientY - dragStart.y });
  }

  function handleMouseUp() {
    setIsDragging(false);
  }

  // Hierarchical generational positioning
  const CARD_WIDTH = 220;
  const CARD_HEIGHT = 100;
  const HORIZONTAL_GAP = 280;
  const VERTICAL_GAP = 140;

  // Group nodes by generation
  const generationGroups: Record<number, TreeNode[]> = {};
  tree.nodes.forEach((node) => {
    const gen = node.generation;
    if (!generationGroups[gen]) generationGroups[gen] = [];
    generationGroups[gen].push(node);
  });

  const sortedGens = Object.keys(generationGroups)
    .map(Number)
    .sort((a, b) => a - b);

  const layoutNodes: Record<string, LayoutNode> = {};

  sortedGens.forEach((gen) => {
    const nodesInGen = generationGroups[gen];
    const totalHeight = nodesInGen.length * VERTICAL_GAP;
    const startY = -(totalHeight / 2);

    nodesInGen.forEach((node, idx) => {
      layoutNodes[node.person_id] = {
        node,
        x: gen * HORIZONTAL_GAP,
        y: startY + idx * VERTICAL_GAP,
        width: CARD_WIDTH,
        height: CARD_HEIGHT,
      };
    });
  });

  function openAddModal(targetId: string, role: "father" | "mother" | "spouse" | "child") {
    const target = tree.nodes.find((n) => n.person_id === targetId);
    const targetName = target ? target.label : "Persona";
    const surnameGuess = target ? target.label.split(",")[0]?.trim() : "";

    setModal({
      isOpen: true,
      targetPersonId: targetId,
      targetPersonName: targetName,
      role,
    });
    setRelGivenName("");
    setRelSurname(surnameGuess);
    setRelBirthYear("");
    setRelDeathYear("");
    setRelLiving(role === "child" ? "yes" : "no");
    setSaveError("");
  }

  async function handleSaveRelative(e: React.FormEvent) {
    e.preventDefault();
    if (!relGivenName.trim() || !relSurname.trim()) {
      setSaveError("Nombre y Apellido son obligatorios.");
      return;
    }
    setIsSaving(true);
    setSaveError("");
    try {
      const sex = modal.role === "father" ? "M" : modal.role === "mother" ? "F" : undefined;
      const bYear = relBirthYear ? parseInt(relBirthYear, 10) : undefined;
      const dYear = relDeathYear ? parseInt(relDeathYear, 10) : undefined;

      const newPerson = await createPersonCanvas({
        given_name: relGivenName.trim(),
        surname: relSurname.trim(),
        sex,
        birth_year: bYear,
        death_year: dYear,
        living: relLiving,
      });

      if (modal.role === "father" || modal.role === "mother") {
        await linkParentChildCanvas({
          child_id: modal.targetPersonId,
          parent_id: newPerson.id,
        });
      } else if (modal.role === "child") {
        await linkParentChildCanvas({
          child_id: newPerson.id,
          parent_id: modal.targetPersonId,
        });
      } else if (modal.role === "spouse") {
        await linkSpouseCanvas({
          person_a_id: modal.targetPersonId,
          person_b_id: newPerson.id,
        });
      }

      setModal((prev) => ({ ...prev, isOpen: false }));
      if (onTreeMutated) onTreeMutated();
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Error creando pariente");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div
      className="visual-tree-container"
      ref={canvasRef}
      onMouseDown={handleMouseDown}
      onMouseMove={handleMouseMove}
      onMouseUp={handleMouseUp}
    >
      <div className="canvas-controls">
        <button type="button" onClick={() => setZoom((z) => Math.min(2.5, z + 0.15))} title="Acercar">
          🔍+
        </button>
        <button type="button" onClick={() => setZoom((z) => Math.max(0.3, z - 0.15))} title="Alejar">
          🔍-
        </button>
        <button
          type="button"
          onClick={() => {
            setZoom(1);
            setPan({ x: 120, y: 180 });
          }}
          title="Centrar Árbol"
        >
          🎯 Reset
        </button>
        <span className="zoom-indicator">{Math.round(zoom * 100)}%</span>
      </div>

      <div
        className="canvas-viewport"
        style={{
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
          transformOrigin: "0 0",
        }}
      >
        {/* SVG Connectors between nodes */}
        <svg className="canvas-connectors" style={{ overflow: "visible" }}>
          {tree.links.map((link: TreeLink) => {
            const child = layoutNodes[link.child_id];
            const parent = layoutNodes[link.parent_id];
            if (!child || !parent) return null;

            // Connect right side of child to left side of parent (or vice versa depending on gen)
            const x1 = child.x + child.width;
            const y1 = child.y + child.height / 2;
            const x2 = parent.x;
            const y2 = parent.y + parent.height / 2;
            const midX = (x1 + x2) / 2;

            const pathData = `M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`;

            return (
              <g key={`${link.child_id}-${link.parent_id}`}>
                <path
                  d={pathData}
                  className={`tree-connection-line ${link.dashed ? "dashed" : ""}`}
                  stroke={link.dashed ? "#9ca3af" : "#4b5563"}
                  strokeWidth={link.dashed ? "2" : "2.5"}
                  strokeDasharray={link.dashed ? "6,4" : "none"}
                  fill="none"
                />
                {link.evidence_count > 0 && (
                  <circle
                    cx={midX}
                    cy={(y1 + y2) / 2}
                    r="9"
                    fill="#2563eb"
                    className="connection-witness-bubble"
                    onClick={() => {
                      if (link.claim_ids.length > 0 && onOpenChain) {
                        onOpenChain(link.claim_ids[0]);
                      }
                    }}
                  />
                )}
              </g>
            );
          })}
        </svg>

        {/* HTML Node Cards */}
        {Object.values(layoutNodes).map(({ node, x, y, width, height }) => {
          const isSelected = selectedPersonId === node.person_id;
          const lifespan =
            node.birth_year !== null || node.death_year !== null
              ? `${node.birth_year ?? "?"} – ${node.death_year ?? ""}`
              : "";

          return (
            <div
              key={node.person_id}
              className={`tree-node-card ${isSelected ? "selected" : ""} ${
                node.contested ? "contested-node" : ""
              }`}
              style={{
                left: `${x}px`,
                top: `${y}px`,
                width: `${width}px`,
                minHeight: `${height}px`,
              }}
              onClick={() => onSelectPerson(node.person_id)}
            >
              <div className="card-top-bar">
                <span className="card-relation">{relationLabel(node.relation) || `Gen ${node.generation}`}</span>
                {node.contested && <span className="card-contested-tag" title="Parentesco disputado">⚠️</span>}
              </div>

              <div className="card-name" title={node.label}>
                {node.label}
              </div>

              {lifespan && <div className="card-lifespan">{lifespan}</div>}

              {/* Hover Quick Actions */}
              <div className="card-hover-actions">
                <button
                  type="button"
                  className="quick-btn"
                  title="Agregar Padre"
                  onClick={(e) => {
                    e.stopPropagation();
                    openAddModal(node.person_id, "father");
                  }}
                >
                  +Padre
                </button>
                <button
                  type="button"
                  className="quick-btn"
                  title="Agregar Madre"
                  onClick={(e) => {
                    e.stopPropagation();
                    openAddModal(node.person_id, "mother");
                  }}
                >
                  +Madre
                </button>
                <button
                  type="button"
                  className="quick-btn"
                  title="Agregar Cónyuge"
                  onClick={(e) => {
                    e.stopPropagation();
                    openAddModal(node.person_id, "spouse");
                  }}
                >
                  +Cónyuge
                </button>
                <button
                  type="button"
                  className="quick-btn"
                  title="Agregar Hijo/a"
                  onClick={(e) => {
                    e.stopPropagation();
                    openAddModal(node.person_id, "child");
                  }}
                >
                  +Hijo
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {/* Quick Add Relative Modal */}
      {modal.isOpen && (
        <div className="modal-backdrop">
          <div className="modal-dialog">
            <div className="modal-header">
              <h3>
                Agregar {modal.role === "father" ? "Padre" : modal.role === "mother" ? "Madre" : modal.role === "spouse" ? "Cónyuge" : "Hijo/a"} a{" "}
                <em>{modal.targetPersonName}</em>
              </h3>
              <button
                type="button"
                className="btn-close"
                onClick={() => setModal((prev) => ({ ...prev, isOpen: false }))}
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleSaveRelative} className="modal-form">
              {saveError && <div className="error-banner">{saveError}</div>}

              <div className="form-row">
                <label>
                  <span>Nombre(s):</span>
                  <input
                    type="text"
                    required
                    placeholder="ej. Juan Carlos"
                    value={relGivenName}
                    onChange={(e) => setRelGivenName(e.target.value)}
                  />
                </label>
                <label>
                  <span>Apellido(s):</span>
                  <input
                    type="text"
                    required
                    placeholder="ej. Mirón"
                    value={relSurname}
                    onChange={(e) => setRelSurname(e.target.value)}
                  />
                </label>
              </div>

              <div className="form-row">
                <label>
                  <span>Año Nacimiento:</span>
                  <input
                    type="number"
                    placeholder="1950"
                    value={relBirthYear}
                    onChange={(e) => setRelBirthYear(e.target.value)}
                  />
                </label>
                <label>
                  <span>Año Defunción:</span>
                  <input
                    type="number"
                    placeholder="2010"
                    value={relDeathYear}
                    onChange={(e) => setRelDeathYear(e.target.value)}
                  />
                </label>
              </div>

              <label>
                <span>¿Vive actualmente?:</span>
                <select value={relLiving} onChange={(e) => setRelLiving(e.target.value)}>
                  <option value="yes">Sí, con vida</option>
                  <option value="no">No, fallecido/a</option>
                  <option value="unknown">Desconocido</option>
                </select>
              </label>

              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setModal((prev) => ({ ...prev, isOpen: false }))}
                >
                  Cancelar
                </button>
                <button type="submit" className="btn-primary" disabled={isSaving}>
                  {isSaving ? "Guardando en Árbol..." : "Crear y Vincular"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

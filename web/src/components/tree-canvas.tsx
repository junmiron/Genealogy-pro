import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Tree, TreeLink, TreeNode } from "../lib/api";
import { useLocale } from "../lib/i18n";
import {
  clamp,
  fitTransform,
  layoutTree,
  MAX_TREE_ZOOM,
  MIN_TREE_ZOOM,
} from "../lib/tree-layout";
import { edgeLabel, labelsOf, relationGroup, relationLabel } from "../lib/tree-format";

interface TreeCanvasProps {
  tree: Tree;
  selectedPersonId: string | null;
  onSelectPerson: (personId: string) => void;
  onOpenChain?: (claimId: string) => void;
}

const FALLBACK_VIEWPORT = { width: 960, height: 600 };

function bandClass(link: TreeLink): string {
  const band = (link.band ?? "").toLowerCase().replaceAll("_", "-");
  return band === "" ? "band-unknown" : `band-${band}`;
}

export function TreeCanvas({
  tree,
  selectedPersonId,
  onSelectPerson,
  onOpenChain,
}: TreeCanvasProps) {
  const { t, locale } = useLocale();
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const canvasRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<{ x: number; y: number; panX: number; panY: number } | null>(null);
  const userAdjusted = useRef(false);

  const layout = useMemo(
    () => layoutTree(tree.nodes, tree.links, { rootId: tree.root_id }),
    [tree.nodes, tree.links, tree.root_id]
  );
  const labels = useMemo(() => labelsOf(tree.nodes), [tree.nodes]);

  const viewportSize = useCallback(() => {
    const element = canvasRef.current;
    if (element && element.clientWidth > 80 && element.clientHeight > 80) {
      return { width: element.clientWidth, height: element.clientHeight };
    }
    return FALLBACK_VIEWPORT;
  }, []);

  const fitTree = useCallback(() => {
    const next = fitTransform(layout.bounds, viewportSize());
    setZoom(next.zoom);
    setPan(next.pan);
    userAdjusted.current = false;
  }, [layout.bounds, viewportSize]);

  // Fit on load, when the tree changes, and on first real viewport measurement.
  useEffect(() => {
    userAdjusted.current = false;
    fitTree();
  }, [tree.root_id, tree.nodes.length, tree.generations, fitTree]);

  useEffect(() => {
    const element = canvasRef.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (!userAdjusted.current) fitTree();
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [fitTree]);

  // Wheel zoom around the pointer, only while the canvas has focus or pointer.
  useEffect(() => {
    const element = canvasRef.current;
    if (!element) return;
    const handleWheel = (event: WheelEvent) => {
      event.preventDefault();
      userAdjusted.current = true;
      const rect = element.getBoundingClientRect();
      const pointerX = event.clientX - rect.left;
      const pointerY = event.clientY - rect.top;
      const factor = event.deltaY < 0 ? 1.1 : 0.9;
      const nextZoom = clamp(zoom * factor, MIN_TREE_ZOOM, MAX_TREE_ZOOM);
      setPan({
        x: pointerX - ((pointerX - pan.x) / zoom) * nextZoom,
        y: pointerY - ((pointerY - pan.y) / zoom) * nextZoom,
      });
      setZoom(nextZoom);
    };
    element.addEventListener("wheel", handleWheel, { passive: false });
    return () => element.removeEventListener("wheel", handleWheel);
  }, [zoom, pan]);

  function zoomBy(factor: number) {
    userAdjusted.current = true;
    const { width, height } = viewportSize();
    const centerX = width / 2;
    const centerY = height / 2;
    const nextZoom = clamp(zoom * factor, MIN_TREE_ZOOM, MAX_TREE_ZOOM);
    setPan((current) => ({
      x: centerX - ((centerX - current.x) / zoom) * nextZoom,
      y: centerY - ((centerY - current.y) / zoom) * nextZoom,
    }));
    setZoom(nextZoom);
  }

  function handlePointerDown(event: React.PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    const target = event.target as HTMLElement;
    if (target.closest(".tree-node-card, .canvas-controls, .tree-legend, .witness-bubble")) {
      return;
    }
    event.currentTarget.setPointerCapture?.(event.pointerId);
    dragRef.current = { x: event.clientX, y: event.clientY, panX: pan.x, panY: pan.y };
    setIsDragging(true);
  }

  function handlePointerMove(event: React.PointerEvent<HTMLDivElement>) {
    const drag = dragRef.current;
    if (!drag) return;
    userAdjusted.current = true;
    setPan({
      x: drag.panX + (event.clientX - drag.x),
      y: drag.panY + (event.clientY - drag.y),
    });
  }

  function endDrag(event?: React.PointerEvent<HTMLDivElement>) {
    if (event?.currentTarget.hasPointerCapture?.(event.pointerId)) {
      event.currentTarget.releasePointerCapture?.(event.pointerId);
    }
    dragRef.current = null;
    setIsDragging(false);
  }

  return (
    <div
      ref={canvasRef}
      className={`visual-tree-container ${isDragging ? "is-dragging" : ""}`}
      role="region"
      aria-label={t("treeStudio.title")}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onPointerLeave={(event) => {
        if (dragRef.current) endDrag(event);
      }}
    >
      <div className="canvas-controls" role="toolbar" aria-label={t("treeStudio.resetView")}>
        <button
          type="button"
          onClick={() => zoomBy(1.15)}
          title={t("treeStudio.zoomIn")}
          aria-label={t("treeStudio.zoomIn")}
        >
          +
        </button>
        <button
          type="button"
          onClick={() => zoomBy(1 / 1.15)}
          title={t("treeStudio.zoomOut")}
          aria-label={t("treeStudio.zoomOut")}
        >
          −
        </button>
        <button
          type="button"
          className="canvas-fit-button"
          onClick={fitTree}
          title={t("treeStudio.resetView")}
          aria-label={t("treeStudio.resetView")}
        >
          {t("treeStudio.fit")}
        </button>
        <span className="zoom-indicator" aria-live="polite">
          {Math.round(zoom * 100)}%
        </span>
      </div>

      <div className="tree-legend" role="group" aria-label={t("treeStudio.legendLabel")}>
        <span className="legend-item">
          <span className="legend-swatch band-proven" /> {t("treeStudio.legendProven")}
        </span>
        <span className="legend-item">
          <span className="legend-swatch band-highly-likely" /> {t("treeStudio.legendLikely")}
        </span>
        <span className="legend-item">
          <span className="legend-swatch band-probable" /> {t("treeStudio.legendProbable")}
        </span>
        <span className="legend-item">
          <span className="legend-swatch band-possible" /> {t("treeStudio.legendPossible")}
        </span>
        <span className="legend-item">
          <span className="legend-swatch band-unsupported dashed" />{" "}
          {t("treeStudio.legendUnsupported")}
        </span>
        <span className="legend-item">
          <span className="legend-witness-dot">1</span> {t("treeStudio.legendWitness")}
        </span>
      </div>

      <div
        className="canvas-viewport"
        style={{
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
          transformOrigin: "0 0",
        }}
      >
        <svg
          className="canvas-connectors"
          width="1"
          height="1"
          style={{ overflow: "visible" }}
          aria-hidden="true"
        >
          {tree.links.map((link: TreeLink) => {
            const child = layout.positions[link.child_id];
            const parent = layout.positions[link.parent_id];
            if (!child || !parent) return null;

            const parentAbove = parent.y <= child.y;
            const x1 = parent.centerX;
            const y1 = parentAbove ? parent.y + parent.height : parent.y;
            const x2 = child.centerX;
            const y2 = parentAbove ? child.y : child.y + child.height;
            const middleY = (y1 + y2) / 2;
            const pathData = `M ${x1} ${y1} C ${x1} ${middleY}, ${x2} ${middleY}, ${x2} ${y2}`;
            const classes = [
              "tree-connection-line",
              bandClass(link),
              link.dashed ? "dashed" : "",
              link.conflict_reasons.length > 0 ? "contested" : "",
            ]
              .filter(Boolean)
              .join(" ");

            return (
              <path
                key={`${link.child_id}-${link.parent_id}`}
                d={pathData}
                className={classes}
                fill="none"
                vectorEffect="non-scaling-stroke"
              />
            );
          })}
        </svg>

        {tree.links.map((link: TreeLink) => {
          const child = layout.positions[link.child_id];
          const parent = layout.positions[link.parent_id];
          if (!child || !parent || link.claim_ids.length === 0) return null;
          const parentAbove = parent.y <= child.y;
          const y1 = parentAbove ? parent.y + parent.height : parent.y;
          const y2 = parentAbove ? child.y : child.y + child.height;
          const midX = (parent.centerX + child.centerX) / 2;
          const midY = (y1 + y2) / 2;
          return (
            <button
              key={`witness-${link.child_id}-${link.parent_id}`}
              type="button"
              className={`witness-bubble ${link.dashed ? "unsupported" : ""} ${
                link.evidence_count === 0 ? "zero" : ""
              }`}
              style={{ left: `${midX}px`, top: `${midY}px` }}
              title={`${edgeLabel(link, labels, locale)} — ${t("treeStudio.witnessTitle", {
                count: link.evidence_count,
              })}`}
              aria-label={`${edgeLabel(link, labels, locale)}. ${t("treeStudio.witnessTitle", {
                count: link.evidence_count,
              })}`}
              onClick={(event) => {
                event.stopPropagation();
                if (onOpenChain) onOpenChain(link.claim_ids[0]);
              }}
            >
              {link.evidence_count}
            </button>
          );
        })}

        {tree.nodes.map((node: TreeNode) => {
          const position = layout.positions[node.person_id];
          if (!position) return null;
          const isSelected = selectedPersonId === node.person_id;
          const isRoot = tree.root_id === node.person_id;
          const lifespan =
            node.birth_year !== null || node.death_year !== null
              ? `${node.birth_year ?? "?"} – ${node.death_year ?? ""}`
              : t("drawer.noDates");
          const relation = relationLabel(node.relation, locale) || relationLabel("self", locale);
          const name = `${node.label}, ${relation}${
            node.birth_year !== null || node.death_year !== null ? `, ${lifespan}` : ""
          }`;

          return (
            <button
              key={node.person_id}
              type="button"
              className={[
                "tree-node-card",
                `relation-${relationGroup(node.relation)}`,
                isSelected ? "selected" : "",
                isRoot ? "root-node" : "",
                node.contested ? "contested-node" : "",
              ]
                .filter(Boolean)
                .join(" ")}
              style={{
                left: `${position.x}px`,
                top: `${position.y}px`,
                width: `${position.width}px`,
                height: `${position.height}px`,
              }}
              aria-pressed={isSelected}
              aria-label={name}
              title={node.caveat ? `${node.label} — ${node.caveat}` : node.label}
              onClick={() => onSelectPerson(node.person_id)}
            >
              <span className="card-top-bar">
                <span className="card-relation">{relation}</span>
                <span className="card-top-tags">
                  {isRoot && <span className="card-focus-tag">{t("drawer.rootPerson")}</span>}
                  {node.contested && (
                    <span className="card-contested-tag" title={t("drawer.contestedTitle")}>
                      !
                    </span>
                  )}
                </span>
              </span>
              <span className="card-name" title={node.label}>
                {node.label}
              </span>
              <span className="card-lifespan">{lifespan}</span>
              {node.caveat && <span className="card-caveat">{node.caveat}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}

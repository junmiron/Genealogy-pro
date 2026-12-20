/** Pure layout math for the visual tree studio.
 *
 * The server decides which people and lines exist; this module only arranges them for reading.
 * Generations are vertical rows (ancestors above descendants). Within a row, nodes are ordered by
 * deterministic barycenter sweeps over the parent-child links, then spaced apart so cards never
 * overlap. The same input always produces the same positions.
 */

export interface LayoutNodeLike {
  person_id: string;
  generation: number;
}

export interface LayoutLinkLike {
  child_id: string;
  parent_id: string;
}

export interface TreeLayoutOptions {
  width?: number;
  height?: number;
  columnGap?: number;
  rowGap?: number;
  iterations?: number;
  rootId?: string;
}

export interface LayoutPosition {
  x: number;
  y: number;
  width: number;
  height: number;
  centerX: number;
}

export interface TreeBounds {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
  width: number;
  height: number;
}

export interface TreeLayout {
  positions: Record<string, LayoutPosition>;
  bounds: TreeBounds;
  width: number;
  height: number;
}

export interface ViewportSize {
  width: number;
  height: number;
}

export interface PanZoom {
  zoom: number;
  pan: { x: number; y: number };
}

export const TREE_CARD_WIDTH = 196;
export const TREE_CARD_HEIGHT = 96;
export const TREE_COLUMN_GAP = 208;
export const TREE_ROW_GAP = 160;

export const MIN_ZOOM = 0.3;
export const MAX_ZOOM = 2.2;

function clamp(value: number, lower: number, upper: number): number {
  return Math.min(upper, Math.max(lower, value));
}

export function layoutTree(
  nodes: LayoutNodeLike[],
  links: LayoutLinkLike[],
  options: TreeLayoutOptions = {}
): TreeLayout {
  const width = options.width ?? TREE_CARD_WIDTH;
  const height = options.height ?? TREE_CARD_HEIGHT;
  const columnGap = options.columnGap ?? TREE_COLUMN_GAP;
  const rowGap = options.rowGap ?? TREE_ROW_GAP;
  const iterations = options.iterations ?? 12;

  if (nodes.length === 0) {
    return {
      positions: {},
      bounds: { minX: 0, minY: 0, maxX: 0, maxY: 0, width: 0, height: 0 },
      width,
      height,
    };
  }

  const orderIndex = new Map<string, number>();
  nodes.forEach((node, index) => orderIndex.set(node.person_id, index));

  const groups = new Map<number, string[]>();
  for (const node of nodes) {
    const group = groups.get(node.generation) ?? [];
    group.push(node.person_id);
    groups.set(node.generation, group);
  }
  const generations = [...groups.keys()].sort((a, b) => a - b);
  const maxGeneration = generations[generations.length - 1];

  const neighbors = new Map<string, string[]>();
  for (const node of nodes) neighbors.set(node.person_id, []);
  for (const link of links) {
    if (!neighbors.has(link.child_id) || !neighbors.has(link.parent_id)) continue;
    neighbors.get(link.child_id)!.push(link.parent_id);
    neighbors.get(link.parent_id)!.push(link.child_id);
  }

  const centers = new Map<string, number>();
  for (const generation of generations) {
    const ids = groups.get(generation)!;
    const offset = (ids.length - 1) / 2;
    ids.forEach((id, index) => centers.set(id, (index - offset) * columnGap));
  }

  const sweepOrder = [...generations].sort((a, b) => b - a);
  for (let pass = 0; pass < iterations; pass += 1) {
    const ordered = pass % 2 === 0 ? sweepOrder : [...sweepOrder].reverse();
    for (const generation of ordered) {
      const ids = groups.get(generation)!;
      const desired = ids.map((id) => {
        const adjacent = neighbors.get(id) ?? [];
        const values = adjacent
          .map((other) => centers.get(other))
          .filter((value): value is number => value !== undefined);
        const fallback = centers.get(id) ?? 0;
        const average =
          values.length > 0
            ? values.reduce((sum, value) => sum + value, 0) / values.length
            : fallback;
        return average + (orderIndex.get(id) ?? 0) * 0.001;
      });
      const sortedIndexes = ids
        .map((_, index) => index)
        .sort((a, b) => desired[a] - desired[b] || (orderIndex.get(ids[a]) ?? 0) - (orderIndex.get(ids[b]) ?? 0));

      const resolved: number[] = [];
      for (let position = 0; position < sortedIndexes.length; position += 1) {
        const target = desired[sortedIndexes[position]];
        resolved.push(position === 0 ? target : Math.max(target, resolved[position - 1] + columnGap));
      }
      const targetMean = sortedIndexes.reduce((sum, index) => sum + desired[index], 0) / sortedIndexes.length;
      const resolvedMean = resolved.reduce((sum, value) => sum + value, 0) / resolved.length;
      const shift = targetMean - resolvedMean;
      sortedIndexes.forEach((originalIndex, position) => {
        centers.set(ids[originalIndex], resolved[position] + shift);
      });
    }
  }

  // Centre the whole drawing on the focal person so the selected card opens in the middle.
  const rootShift = options.rootId ? centers.get(options.rootId) ?? 0 : 0;
  if (rootShift !== 0) {
    for (const id of centers.keys()) centers.set(id, (centers.get(id) ?? 0) - rootShift);
  }

  const positions: Record<string, LayoutPosition> = {};
  let minX = Number.POSITIVE_INFINITY;
  let minY = Number.POSITIVE_INFINITY;
  let maxX = Number.NEGATIVE_INFINITY;
  let maxY = Number.NEGATIVE_INFINITY;

  for (const node of nodes) {
    const centerX = centers.get(node.person_id) ?? 0;
    const x = centerX - width / 2;
    const y = (maxGeneration - node.generation) * rowGap;
    positions[node.person_id] = { x, y, width, height, centerX };
    minX = Math.min(minX, x);
    minY = Math.min(minY, y);
    maxX = Math.max(maxX, x + width);
    maxY = Math.max(maxY, y + height);
  }

  if (!Number.isFinite(minX)) {
    // Defensive: nodes with no generation still get an origin instead of NaN.
    return layoutTree([], links, options);
  }

  return {
    positions,
    bounds: { minX, minY, maxX, maxY, width: maxX - minX, height: maxY - minY },
    width,
    height,
  };
}

/** Fit every laid-out card inside the viewport with padding. */
export function fitTransform(
  bounds: TreeBounds,
  viewport: ViewportSize,
  padding = 36
): PanZoom {
  const viewWidth = Math.max(1, viewport.width);
  const viewHeight = Math.max(1, viewport.height);
  if (bounds.width === 0 && bounds.height === 0) {
    return { zoom: 1, pan: { x: viewWidth / 2, y: viewHeight / 2 } };
  }
  const availableWidth = Math.max(1, viewWidth - padding * 2);
  const availableHeight = Math.max(1, viewHeight - padding * 2);
  const zoom = clamp(
    Math.min(availableWidth / Math.max(1, bounds.width), availableHeight / Math.max(1, bounds.height)),
    MIN_ZOOM,
    1.15
  );
  return {
    zoom,
    pan: {
      x: (viewWidth - bounds.width * zoom) / 2 - bounds.minX * zoom,
      y: (viewHeight - bounds.height * zoom) / 2 - bounds.minY * zoom,
    },
  };
}

export { clamp, MIN_ZOOM as MIN_TREE_ZOOM, MAX_ZOOM as MAX_TREE_ZOOM };

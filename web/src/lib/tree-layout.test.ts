import { describe, expect, it } from "vitest";

import {
  fitTransform,
  layoutTree,
  TREE_CARD_HEIGHT,
  TREE_CARD_WIDTH,
  type LayoutLinkLike,
  type LayoutNodeLike,
} from "./tree-layout";

const NODES: LayoutNodeLike[] = [
  { person_id: "root", generation: 0 },
  { person_id: "mother", generation: 1 },
  { person_id: "father", generation: 1 },
  { person_id: "child-a", generation: -1 },
  { person_id: "child-b", generation: -1 },
  { person_id: "grandfather", generation: 2 },
  { person_id: "cousin", generation: 0 },
];

const LINKS: LayoutLinkLike[] = [
  { child_id: "root", parent_id: "mother" },
  { child_id: "root", parent_id: "father" },
  { child_id: "cousin", parent_id: "mother" },
  { child_id: "cousin", parent_id: "father" },
  { child_id: "child-a", parent_id: "root" },
  { child_id: "child-b", parent_id: "root" },
  { child_id: "mother", parent_id: "grandfather" },
];

function overlaps(a: { x: number; y: number }, b: { x: number; y: number }, gap = 0): boolean {
  return Math.abs(a.x - b.x) < gap && Math.abs(a.y - b.y) < gap;
}

describe("layoutTree", () => {
  it("puts ancestors above descendants and keeps each generation on one row", () => {
    const layout = layoutTree(NODES, LINKS);
    expect(layout.positions.grandfather.y).toBeLessThan(layout.positions.mother.y);
    expect(layout.positions.mother.y).toBeLessThan(layout.positions.root.y);
    expect(layout.positions.root.y).toBeLessThan(layout.positions["child-a"].y);
    expect(layout.positions.root.y).toBe(layout.positions.cousin.y);
    expect(layout.positions.mother.y).toBe(layout.positions.father.y);
  });

  it("never overlaps cards in the same generation", () => {
    const layout = layoutTree(NODES, LINKS);
    const positions = Object.values(layout.positions);
    for (let i = 0; i < positions.length; i += 1) {
      for (let j = i + 1; j < positions.length; j += 1) {
        const a = positions[i];
        const b = positions[j];
        if (a.y === b.y) {
          expect(Math.abs(a.centerX - b.centerX)).toBeGreaterThanOrEqual(TREE_CARD_WIDTH);
        }
        expect(overlaps({ x: a.x, y: a.y }, { x: b.x, y: b.y })).toBe(false);
      }
    }
  });

  it("is deterministic for the same input", () => {
    expect(layoutTree(NODES, LINKS).positions).toEqual(layoutTree(NODES, LINKS).positions);
  });

  it("orders siblings near their shared parents", () => {
    const layout = layoutTree(
      [
        { person_id: "a", generation: 0 },
        { person_id: "b", generation: 0 },
        { person_id: "c", generation: 0 },
        { person_id: "p-a", generation: 1 },
        { person_id: "p-b", generation: 1 },
      ],
      [
        { child_id: "a", parent_id: "p-a" },
        { child_id: "b", parent_id: "p-a" },
        { child_id: "c", parent_id: "p-b" },
      ]
    );
    const distance = (left: string, right: string) =>
      Math.abs(layout.positions[left].centerX - layout.positions[right].centerX);
    expect(distance("a", "p-a")).toBeLessThan(distance("c", "p-a"));
    expect(distance("b", "p-a")).toBeLessThan(distance("c", "p-a"));
  });

  it("reports bounds that cover every card", () => {
    const layout = layoutTree(NODES, LINKS);
    for (const position of Object.values(layout.positions)) {
      expect(position.x).toBeGreaterThanOrEqual(layout.bounds.minX);
      expect(position.y).toBeGreaterThanOrEqual(layout.bounds.minY);
      expect(position.x + position.width).toBeLessThanOrEqual(layout.bounds.maxX);
      expect(position.y + position.height).toBeLessThanOrEqual(layout.bounds.maxY);
    }
    expect(layout.height).toBe(TREE_CARD_HEIGHT);
  });

  it("handles an empty tree", () => {
    const layout = layoutTree([], []);
    expect(layout.positions).toEqual({});
    expect(layout.bounds.width).toBe(0);
  });
});

describe("fitTransform", () => {
  it("fits the whole bounds inside the viewport with padding", () => {
    const layout = layoutTree(NODES, LINKS);
    const viewport = { width: 900, height: 600 };
    const { zoom, pan } = fitTransform(layout.bounds, viewport, 40);
    const left = layout.bounds.minX * zoom + pan.x;
    const top = layout.bounds.minY * zoom + pan.y;
    const right = layout.bounds.maxX * zoom + pan.x;
    const bottom = layout.bounds.maxY * zoom + pan.y;
    expect(left).toBeGreaterThanOrEqual(39);
    expect(top).toBeGreaterThanOrEqual(39);
    expect(right).toBeLessThanOrEqual(viewport.width - 39);
    expect(bottom).toBeLessThanOrEqual(viewport.height - 39);
  });

  it("clamps zoom so tiny or huge trees stay usable", () => {
    expect(fitTransform({ minX: 0, minY: 0, maxX: 10, maxY: 10, width: 10, height: 10 }, { width: 900, height: 600 }).zoom).toBeLessThanOrEqual(1.15);
    expect(fitTransform({ minX: 0, minY: 0, maxX: 20000, maxY: 10000, width: 20000, height: 10000 }, { width: 900, height: 600 }).zoom).toBeGreaterThanOrEqual(0.3);
  });
});

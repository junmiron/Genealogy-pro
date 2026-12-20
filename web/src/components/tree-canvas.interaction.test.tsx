import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Tree } from "../lib/api";
import { TreeCanvas } from "./tree-canvas";

afterEach(cleanup);

const TREE: Tree = {
  root_id: "PER-1",
  root_label: "Aurora Outeiro",
  generations: 3,
  band_floor: "HIGHLY_LIKELY",
  nodes: [
    {
      person_id: "PER-1",
      label: "Aurora Outeiro",
      generation: 0,
      relation: "self",
      birth_year: 1884,
      death_year: null,
      contested: false,
      caveat: "",
    },
    {
      person_id: "PER-2",
      label: "Jacinto Outeiro",
      generation: 1,
      relation: "parent",
      birth_year: 1850,
      death_year: 1910,
      contested: true,
      caveat: "two claims compete for the father slot",
    },
    {
      person_id: "PER-3",
      label: "Rosa Seoane",
      generation: 1,
      relation: "parent",
      birth_year: null,
      death_year: null,
      contested: false,
      caveat: "",
    },
  ],
  links: [
    {
      child_id: "PER-1",
      parent_id: "PER-2",
      slot: "father",
      band: "HIGHLY_LIKELY",
      score: 88,
      evidence_count: 2,
      claim_ids: ["CLM-1"],
      conflict_reasons: [],
      dashed: false,
    },
    {
      child_id: "PER-1",
      parent_id: "PER-3",
      slot: "mother",
      band: "POSSIBLE",
      score: 40,
      evidence_count: 0,
      claim_ids: ["CLM-2"],
      conflict_reasons: [],
      dashed: true,
    },
  ],
  unproven: [],
  truncated: false,
  omitted_nodes: 0,
  discovered_nodes: 3,
  retired_endpoints: [],
};

describe("TreeCanvas", () => {
  it("renders accessible person cards and reports selection without percentages", () => {
    const onSelect = vi.fn();
    const { container } = render(
      <TreeCanvas tree={TREE} selectedPersonId="PER-1" onSelectPerson={onSelect} />
    );

    const aurora = screen.getByRole("button", { name: /^Aurora Outeiro, / });
    expect(aurora).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: /^Jacinto Outeiro, / }));
    expect(onSelect).toHaveBeenCalledWith("PER-2");
    expect(container.textContent).not.toContain("% sure");
    expect(container.textContent).not.toContain("88%");
  });

  it("makes every witness count a labelled control that opens its chain", () => {
    const onOpenChain = vi.fn();
    render(
      <TreeCanvas
        tree={TREE}
        selectedPersonId={null}
        onSelectPerson={() => {}}
        onOpenChain={onOpenChain}
      />
    );

    const witness = screen.getByRole("button", { name: /2 documento/ });
    expect(witness).toHaveTextContent("2");
    fireEvent.click(witness);
    expect(onOpenChain).toHaveBeenCalledWith("CLM-1");
  });

  it("draws dashed unsupported links distinctly and explains the legend", () => {
    const { container } = render(
      <TreeCanvas tree={TREE} selectedPersonId={null} onSelectPerson={() => {}} />
    );

    expect(container.querySelectorAll(".tree-connection-line.dashed").length).toBe(1);
    expect(screen.getByRole("group", { name: /Leyenda del árbol/ })).toBeInTheDocument();
    expect(screen.getByText(/Sin evidencia \(punteado\)/)).toBeInTheDocument();
  });
});

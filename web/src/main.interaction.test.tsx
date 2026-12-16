/** The shell has exactly one person control, and its directory is the tree read, not coverage. */

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./lib/api")>();
  return {
    ...actual,
    fetchCoverage: vi.fn().mockResolvedValue({
      headline: "",
      total_people: 0,
      people_with_any_source: 0,
      people_with_authority_source: 0,
      people_with_gaps: 0,
      gaps: [],
    }),
    fetchTree: vi.fn().mockResolvedValue({
      root_id: "PER-1",
      root_label: "Aurora Núñez",
      generations: 4,
      band_floor: "possible",
      nodes: [
        {
          person_id: "PER-1",
          label: "Aurora Núñez",
          generation: 0,
          relation: "self",
          birth_year: 1884,
          death_year: null,
          contested: false,
          caveat: "",
        },
      ],
      links: [],
      unproven: [],
      truncated: false,
      omitted_nodes: 0,
      discovered_nodes: 1,
      retired_endpoints: [],
    }),
    fetchAiStatus: vi.fn().mockResolvedValue({
      backend: "none",
      base_url: "",
      available: false,
      reason: "off",
      guidance: null,
      note: null,
      models: [],
      off: [],
      cached: false,
    }),
    fetchWorkspaceTrees: vi.fn().mockResolvedValue([]),
  };
});

import * as api from "./lib/api";
import { App } from "./main";

afterEach(() => {
  cleanup();
  window.location.hash = "";
});

describe("App shell", () => {
  it("renders exactly one person control", async () => {
    render(<App />);
    const controls = await screen.findAllByRole("combobox", { name: "buscar persona" });
    expect(controls).toHaveLength(1);
  });

  it("feeds the person directory from the tree read, never from coverage", async () => {
    window.location.hash = "#/person/PER-1";
    render(<App />);

    await waitFor(() => expect(api.fetchTree).toHaveBeenCalled());
    expect(api.fetchCoverage).not.toHaveBeenCalled();
  });
});

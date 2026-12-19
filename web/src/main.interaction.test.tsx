/** The shell has exactly one person control, and its directory is the tree read, not coverage. */

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
    fetchSetupStatus: vi.fn().mockRejectedValue(new Error("setup unavailable")),
    saveSetupChoice: vi.fn(),
    saveCloudSetup: vi.fn(),
    startModelDownload: vi.fn(),
    cancelModelDownload: vi.fn(),
  };
});

import * as api from "./lib/api";
import { App } from "./main";

afterEach(() => {
  cleanup();
  window.location.hash = "";
  vi.clearAllMocks();
  vi.mocked(api.fetchSetupStatus).mockReset();
  vi.mocked(api.fetchSetupStatus).mockRejectedValue(new Error("setup unavailable"));
  vi.mocked(api.saveSetupChoice).mockReset();
});

describe("App shell", () => {
  it("renders exactly one person control", async () => {
    render(<App />);
    const controls = await screen.findAllByRole("combobox", { name: "buscar persona" });
    expect(controls).toHaveLength(1);
  });

  it("gates the workspace behind the first-run wizard until a choice is saved", async () => {
    const status = {
      setup_choice: null,
      needs_setup: true,
      library_dir: "C:\\Users\\Ada\\Documents\\Genealogy Pro",
      settings: {
        schema: 1,
        setup_choice: null,
        library_dir: "C:\\Users\\Ada\\Documents\\Genealogy Pro",
        cloud: { base_url: "", model: "", has_key: false },
        local: { model_id: null, context: null },
      },
      cloud: { base_url: "", model: "", has_key: false },
      local: { model_id: null, context: null },
      runtime: {
        state: "not_installed",
        backend: null,
        model_id: null,
        context: null,
        port: null,
        download_entry: null,
        bytes_received: 0,
        total_bytes: 0,
        reason: null,
        guidance: null,
      },
      hardware: {
        gpus: [],
        ram_bytes: 0,
        usable_vram_bytes: 0,
        usable_gpu: null,
        note: null,
      },
      models: [],
      recommendation: {
        default: null,
        alternatives: [],
        cpu_opt_in: null,
        context: 4096,
        cpu_opt_in_context: 4096,
        reason: null,
      },
    };
    vi.mocked(api.fetchSetupStatus).mockReset();
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(status);
    vi.mocked(api.saveSetupChoice).mockResolvedValue({
      ...status,
      setup_choice: "skip",
      needs_setup: false,
    });
    render(<App />);

    expect(await screen.findByRole("dialog", { name: "Configurar la IA" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "buscar persona" })).not.toBeInTheDocument();
    expect(
      await screen.findByText(/Tus datos genealógicos y documentos se guardan/)
    ).toBeInTheDocument();

    fireEvent.click(await screen.findByRole("button", { name: /Omitir por ahora/ }));
    await waitFor(() => expect(api.saveSetupChoice).toHaveBeenCalledWith("skip"));
    expect(
      await screen.findByRole("combobox", { name: "buscar persona" })
    ).toBeInTheDocument();
  });

  it("feeds the person directory from the tree read, never from coverage", async () => {
    window.location.hash = "#/person/PER-1";
    render(<App />);

    await waitFor(() => expect(api.fetchTree).toHaveBeenCalled());
    expect(api.fetchCoverage).not.toHaveBeenCalled();
  });
});

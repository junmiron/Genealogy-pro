/** A failed catalog read must show its error, not an empty source list. */

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    fetchAiStatus: vi.fn().mockResolvedValue({
      backend: "none",
      base_url: "",
      available: false,
      reason: "no server",
      guidance: null,
      note: null,
      models: [],
      off: [],
      cached: false,
    }),
    fetchPacksSources: vi.fn().mockRejectedValue(new Error("catálogo caído")),
  };
});

import { DeepResearchPanel } from "./deep-research-panel";
import { fetchAiStatus } from "../lib/api";

describe("DeepResearchPanel error state", () => {
  it("shows a failed catalog read instead of an empty list", async () => {
    render(<DeepResearchPanel personId="PER-1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("catálogo caído");
  });

  it("does not force a live AI probe on mount", async () => {
    render(<DeepResearchPanel personId="PER-1" />);
    await screen.findByRole("alert");
    expect(fetchAiStatus).not.toHaveBeenCalledWith(undefined, undefined, true);
  });
});

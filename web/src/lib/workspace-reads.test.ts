/** Shared reads dedupe through the store: two panels asking for the same resource make one call. */

import { describe, expect, it, vi } from "vitest";

import * as api from "./api";
import { createWorkspaceStore } from "./workspace-store";
import {
  AI_STATUS_KEY,
  coverageKey,
  PEOPLE_KEY,
  readAiStatus,
  readCoverage,
  readPeople,
} from "./workspace-reads";

describe("workspace reads", () => {
  it("fetches coverage once per key across callers", async () => {
    const coverage = vi.spyOn(api, "fetchCoverage").mockResolvedValue({
      headline: "",
      total_people: 0,
      people_with_any_source: 0,
      people_with_authority_source: 0,
      people_with_gaps: 0,
      gaps: [],
    });
    const store = createWorkspaceStore();

    await Promise.all([readCoverage(store), readCoverage(store)]);
    await readCoverage(store);

    expect(coverage).toHaveBeenCalledTimes(1);
    expect(store.getState().cache[coverageKey()]?.status).toBe("ready");
    coverage.mockRestore();
  });

  it("fetches the people directory once per key, never coverage", async () => {
    const people = vi
      .spyOn(api, "fetchPeopleDirectory")
      .mockResolvedValue([{ id: "PER-1", label: "Aurora Núñez" }]);
    const coverage = vi.spyOn(api, "fetchCoverage");
    const store = createWorkspaceStore();

    await Promise.all([readPeople(store), readPeople(store)]);
    await readPeople(store);

    expect(people).toHaveBeenCalledTimes(1);
    expect(coverage).not.toHaveBeenCalled();
    expect(store.getState().cache[PEOPLE_KEY]?.status).toBe("ready");
    people.mockRestore();
    coverage.mockRestore();
  });

  it("fetches AI status once per key", async () => {
    const status = vi.spyOn(api, "fetchAiStatus").mockResolvedValue({
      backend: "none",
      base_url: "",
      available: false,
      reason: "off",
      guidance: null,
      note: null,
      models: [],
      off: [],
      cached: false,
    });
    const store = createWorkspaceStore();

    await readAiStatus(store);
    await readAiStatus(store);

    expect(status).toHaveBeenCalledTimes(1);
    expect(store.getState().cache[AI_STATUS_KEY]?.status).toBe("ready");
    status.mockRestore();
  });
});

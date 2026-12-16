/** Tests for the workspace store: navigation, person context, invalidation, cache dedupe, eviction. */

import { describe, expect, it, vi } from "vitest";

import type { AiStatus } from "./api";
import {
  createWorkspaceStore,
  initialWorkspaceState,
  MAX_CACHE_ENTRIES,
  MAX_RECENT_PERSONS,
  workspaceReducer,
  type PersonRef,
} from "./workspace-store";

function person(id: string): PersonRef {
  return { id, label: `Person ${id}` };
}

function aiStatus(overrides: Partial<AiStatus> = {}): AiStatus {
  return {
    backend: "lmstudio",
    base_url: "http://127.0.0.1:1234/v1",
    available: true,
    reason: null,
    guidance: null,
    note: null,
    models: [],
    off: [],
    cached: false,
    ...overrides,
  };
}

describe("workspaceReducer", () => {
  it("navigates and treats the same route as no change", () => {
    const state = initialWorkspaceState();
    const next = workspaceReducer(state, {
      type: "navigate",
      route: { kind: "section", destination: "decisiones", section: "review" },
    });
    expect(next.route).toEqual({ kind: "section", destination: "decisiones", section: "review" });
    expect(
      workspaceReducer(next, {
        type: "navigate",
        route: { kind: "section", destination: "decisiones", section: "review" },
      })
    ).toBe(next);
  });

  it("selects a person and keeps recent persons unique and capped", () => {
    let state = initialWorkspaceState();
    for (let i = 0; i <= MAX_RECENT_PERSONS; i += 1) {
      state = workspaceReducer(state, { type: "selectPerson", person: person(`PER-${i}`) });
    }
    state = workspaceReducer(state, { type: "selectPerson", person: person("PER-3") });
    expect(state.person).toEqual(person("PER-3"));
    expect(state.recentPersons[0]).toEqual(person("PER-3"));
    expect(state.recentPersons).toHaveLength(MAX_RECENT_PERSONS);
    expect(state.recentPersons.filter((p) => p.id === "PER-3")).toHaveLength(1);
  });

  it("clears the person without touching recent persons", () => {
    const state = workspaceReducer(initialWorkspaceState(), {
      type: "selectPerson",
      person: person("PER-1"),
    });
    const cleared = workspaceReducer(state, { type: "clearPerson" });
    expect(cleared.person).toBeNull();
    expect(cleared.recentPersons).toHaveLength(1);
  });

  it("sets and clears the AI status", () => {
    const state = workspaceReducer(initialWorkspaceState(), {
      type: "setAiStatus",
      status: aiStatus(),
    });
    expect(state.aiStatus?.backend).toBe("lmstudio");
    expect(workspaceReducer(state, { type: "setAiStatus", status: null }).aiStatus).toBeNull();
  });

  it("invalidates only the cache keys under a prefix", () => {
    let state = initialWorkspaceState();
    for (const key of ["person:PER-1", "person:PER-2", "tree:active"]) {
      state = workspaceReducer(state, {
        type: "fetchStart",
        key,
        promise: Promise.resolve(),
      });
    }
    const next = workspaceReducer(state, { type: "invalidate", prefix: "person:" });
    expect(Object.keys(next.cache)).toEqual(["tree:active"]);
    expect(next.cacheOrder).toEqual(["tree:active"]);
  });

  it("returns the same state when a prefix matches nothing", () => {
    const state = initialWorkspaceState();
    expect(workspaceReducer(state, { type: "invalidate", prefix: "person:" })).toBe(state);
  });

  it("evicts the least recently used entry past the cap", () => {
    let state = initialWorkspaceState();
    for (let i = 0; i < MAX_CACHE_ENTRIES + 1; i += 1) {
      state = workspaceReducer(state, {
        type: "fetchSuccess",
        key: `resource:${i}`,
        data: i,
        fetchedAt: i,
      });
    }
    expect(Object.keys(state.cache)).toHaveLength(MAX_CACHE_ENTRIES);
    expect(state.cache["resource:0"]).toBeUndefined();
    expect(state.cache[`resource:${MAX_CACHE_ENTRIES}`]).toBeDefined();
  });
});

describe("createWorkspaceStore", () => {
  it("notifies subscribers on change and stops after unsubscribe", () => {
    const store = createWorkspaceStore();
    const listener = vi.fn();
    const unsubscribe = store.subscribe(listener);
    store.dispatch({ type: "selectPerson", person: person("PER-1") });
    expect(listener).toHaveBeenCalledTimes(1);
    unsubscribe();
    store.dispatch({ type: "clearPerson" });
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("runs one loader for concurrent reads of the same key", async () => {
    const store = createWorkspaceStore();
    let resolve!: (value: string) => void;
    const loader = vi.fn(
      () =>
        new Promise<string>((done) => {
          resolve = done;
        })
    );

    const first = store.fetchResource("person:PER-1", loader);
    const second = store.fetchResource("person:PER-1", loader);
    expect(loader).toHaveBeenCalledTimes(1);

    resolve("dossier");
    await expect(first).resolves.toBe("dossier");
    await expect(second).resolves.toBe("dossier");
    await expect(store.fetchResource("person:PER-1", loader)).resolves.toBe("dossier");
    expect(loader).toHaveBeenCalledTimes(1);
  });

  it("records a failed read and retries it on the next call", async () => {
    const store = createWorkspaceStore();
    const loader = vi
      .fn<() => Promise<string>>()
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce("ok");

    await expect(store.fetchResource("packs:sources", loader)).rejects.toThrow("offline");
    expect(store.getState().cache["packs:sources"]).toMatchObject({
      status: "error",
      error: "offline",
    });
    await expect(store.fetchResource("packs:sources", loader)).resolves.toBe("ok");
    expect(loader).toHaveBeenCalledTimes(2);
  });

  it("refetches a key after it is invalidated", async () => {
    const store = createWorkspaceStore();
    const loader = vi.fn<() => Promise<string>>().mockResolvedValueOnce("old").mockResolvedValueOnce("new");

    await expect(store.fetchResource("tree:active", loader)).resolves.toBe("old");
    store.dispatch({ type: "invalidate", prefix: "tree:" });
    await expect(store.fetchResource("tree:active", loader)).resolves.toBe("new");
    expect(loader).toHaveBeenCalledTimes(2);
  });
});

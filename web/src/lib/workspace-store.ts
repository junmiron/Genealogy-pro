/** Workspace state: the route, the shared person context, and one keyed server cache.
 *
 * The reducer is pure and the store is a plain observable, so navigation, invalidation and
 * cache behavior are tested without React. `use-workspace.ts` is the only React binding.
 */

import type { AiStatus } from "./api";

export type Destination = "arbol" | "investigacion" | "documentos" | "decisiones" | "estado";

export type Route =
  | { kind: "section"; destination: Destination; section: string }
  | { kind: "person"; personId: string }
  | { kind: "claim"; claimId: string };

export interface PersonRef {
  id: string;
  label: string;
}

export type CacheEntry =
  | { status: "loading"; promise: Promise<unknown> }
  | { status: "ready"; data: unknown; fetchedAt: number }
  | { status: "error"; error: string; fetchedAt: number };

export interface WorkspaceState {
  route: Route;
  person: PersonRef | null;
  recentPersons: PersonRef[];
  aiStatus: AiStatus | null;
  cache: Record<string, CacheEntry>;
  /** Least-recently-used first; eviction drops the head. */
  cacheOrder: string[];
}

export type WorkspaceAction =
  | { type: "navigate"; route: Route }
  | { type: "selectPerson"; person: PersonRef }
  | { type: "clearPerson" }
  | { type: "setAiStatus"; status: AiStatus | null }
  | { type: "invalidate"; prefix: string }
  | { type: "fetchStart"; key: string; promise: Promise<unknown> }
  | { type: "fetchSuccess"; key: string; data: unknown; fetchedAt: number }
  | { type: "fetchError"; key: string; error: string; fetchedAt: number };

export const DEFAULT_ROUTE: Route = { kind: "section", destination: "arbol", section: "tree" };
export const MAX_CACHE_ENTRIES = 100;
export const MAX_RECENT_PERSONS = 10;

export function initialWorkspaceState(
  overrides: Partial<WorkspaceState> = {}
): WorkspaceState {
  return {
    route: DEFAULT_ROUTE,
    person: null,
    recentPersons: [],
    aiStatus: null,
    cache: {},
    cacheOrder: [],
    ...overrides,
  };
}

export function sameRoute(a: Route, b: Route): boolean {
  if (a.kind === "section" && b.kind === "section") {
    return a.destination === b.destination && a.section === b.section;
  }
  if (a.kind === "person" && b.kind === "person") return a.personId === b.personId;
  if (a.kind === "claim" && b.kind === "claim") return a.claimId === b.claimId;
  return false;
}

function touch(order: string[], key: string): string[] {
  return [...order.filter((k) => k !== key), key];
}

export function workspaceReducer(
  state: WorkspaceState,
  action: WorkspaceAction
): WorkspaceState {
  switch (action.type) {
    case "navigate":
      if (sameRoute(state.route, action.route)) return state;
      return { ...state, route: action.route };
    case "selectPerson": {
      const recentPersons = [
        action.person,
        ...state.recentPersons.filter((p) => p.id !== action.person.id),
      ].slice(0, MAX_RECENT_PERSONS);
      return { ...state, person: action.person, recentPersons };
    }
    case "clearPerson":
      return { ...state, person: null };
    case "setAiStatus":
      return { ...state, aiStatus: action.status };
    case "invalidate": {
      const removed = Object.keys(state.cache).filter((k) => k.startsWith(action.prefix));
      if (removed.length === 0) return state;
      const cache = { ...state.cache };
      for (const key of removed) delete cache[key];
      return {
        ...state,
        cache,
        cacheOrder: state.cacheOrder.filter((k) => !removed.includes(k)),
      };
    }
    case "fetchStart":
      return {
        ...state,
        cache: { ...state.cache, [action.key]: { status: "loading", promise: action.promise } },
        cacheOrder: touch(state.cacheOrder, action.key),
      };
    case "fetchSuccess": {
      const cache: Record<string, CacheEntry> = {
        ...state.cache,
        [action.key]: { status: "ready", data: action.data, fetchedAt: action.fetchedAt },
      };
      const cacheOrder = touch(state.cacheOrder, action.key);
      while (cacheOrder.length > MAX_CACHE_ENTRIES) {
        const oldest = cacheOrder.shift();
        if (oldest !== undefined) delete cache[oldest];
      }
      return { ...state, cache, cacheOrder };
    }
    case "fetchError":
      return {
        ...state,
        cache: {
          ...state.cache,
          [action.key]: { status: "error", error: action.error, fetchedAt: action.fetchedAt },
        },
        cacheOrder: touch(state.cacheOrder, action.key),
      };
  }
}

export interface WorkspaceStore {
  getState(): WorkspaceState;
  subscribe(listener: () => void): () => void;
  dispatch(action: WorkspaceAction): void;
  /** Reads through the cache: an in-flight or cached key wins, otherwise runs the loader once. */
  fetchResource<T>(key: string, loader: () => Promise<T>): Promise<T>;
}

export function createWorkspaceStore(
  initial: WorkspaceState = initialWorkspaceState()
): WorkspaceStore {
  let state = initial;
  const listeners = new Set<() => void>();

  function dispatch(action: WorkspaceAction): void {
    const next = workspaceReducer(state, action);
    if (next === state) return;
    state = next;
    for (const listener of listeners) listener();
  }

  function getState(): WorkspaceState {
    return state;
  }

  function subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  }

  function fetchResource<T>(key: string, loader: () => Promise<T>): Promise<T> {
    const entry = state.cache[key];
    if (entry?.status === "loading") return entry.promise as Promise<T>;
    if (entry?.status === "ready") return Promise.resolve(entry.data as T);

    const promise = loader().then(
      (data) => {
        dispatch({ type: "fetchSuccess", key, data, fetchedAt: Date.now() });
        return data;
      },
      (error: unknown) => {
        const message = error instanceof Error ? error.message : String(error);
        dispatch({ type: "fetchError", key, error: message, fetchedAt: Date.now() });
        throw error;
      }
    );
    dispatch({ type: "fetchStart", key, promise });
    return promise;
  }

  return { getState, subscribe, dispatch, fetchResource };
}

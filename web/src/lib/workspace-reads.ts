/** Shared reads: one cache key per resource, so every panel asking for coverage or AI status
 *  shares one request instead of issuing its own. */

import { fetchAiStatus, fetchCoverage, type AiStatus, type Coverage } from "./api";
import type { WorkspaceStore } from "./workspace-store";

export const AI_STATUS_KEY = "ai-status";

export function coverageKey(limit = 100): string {
  return `coverage:${limit}`;
}

export function readCoverage(store: WorkspaceStore, limit = 100): Promise<Coverage> {
  return store.fetchResource(coverageKey(limit), () => fetchCoverage(limit));
}

export function readAiStatus(store: WorkspaceStore): Promise<AiStatus> {
  return store.fetchResource(AI_STATUS_KEY, () => fetchAiStatus());
}

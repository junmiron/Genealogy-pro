/** Shared reads: one cache key per resource, so every panel asking for coverage or AI status
 *  shares one request instead of issuing its own. */

import {
  fetchAiStatus,
  fetchCoverage,
  fetchPeopleDirectory,
  type AiStatus,
  type Coverage,
  type PersonDirectoryEntry,
} from "./api";
import type { WorkspaceStore } from "./workspace-store";

export const AI_STATUS_KEY = "ai-status";
export const PEOPLE_KEY = "people";

export function coverageKey(limit = 100): string {
  return `coverage:${limit}`;
}

export function readCoverage(store: WorkspaceStore, limit = 100): Promise<Coverage> {
  return store.fetchResource(coverageKey(limit), () => fetchCoverage(limit));
}

export function readAiStatus(store: WorkspaceStore): Promise<AiStatus> {
  return store.fetchResource(AI_STATUS_KEY, () => fetchAiStatus());
}

export function readPeople(store: WorkspaceStore): Promise<PersonDirectoryEntry[]> {
  return store.fetchResource(PEOPLE_KEY, () => fetchPeopleDirectory());
}

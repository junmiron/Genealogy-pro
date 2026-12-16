/** The React binding for the workspace store. The store itself stays framework-free. */

import { useSyncExternalStore } from "react";

import {
  createWorkspaceStore,
  type WorkspaceState,
  type WorkspaceStore,
} from "./workspace-store";

export const workspaceStore = createWorkspaceStore();

export function useWorkspace(store: WorkspaceStore = workspaceStore): WorkspaceState {
  return useSyncExternalStore(store.subscribe, store.getState, store.getState);
}

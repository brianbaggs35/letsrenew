import { getCurrentInstance, inject, provide } from "vue";
import type { Workspace } from "@/composables/useWorkspace";

const WORKSPACE = Symbol("workspace");

/** Makes the workspace available to every page below the app shell. */
export function provideWorkspace(workspace: Workspace) {
  provide(WORKSPACE, workspace);
}

/** The workspace provided by the app shell; pages use this instead of taking props. */
export function injectWorkspace(): Workspace {
  if (!getCurrentInstance()) throw new Error("injectWorkspace was used outside the app");
  const workspace = inject<Workspace>(WORKSPACE);
  if (!workspace) throw new Error("injectWorkspace was used outside the app");
  return workspace;
}

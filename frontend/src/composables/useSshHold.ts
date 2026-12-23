import { onScopeDispose, watch } from "vue";
import { useEventListener } from "@vueuse/core";
import { injectWorkspace } from "@/composables/workspace-context";
import type { Workspace } from "@/composables/useWorkspace";

/** How many open windows are using each machine's connection, per signed-in app. */
const holds = new WeakMap<Workspace, Map<number, number>>();

/**
 * Keeps a remote machine's SSH connection while a window that browses it is open, and closes it
 * when the last one does (or when the page is closed or left). `connectionId` returns the machine
 * being browsed, or null while the window is closed or looks at this machine.
 */
export function useSshHold(connectionId: () => number | null) {
  const workspace = injectWorkspace();
  const counts = holds.get(workspace) ?? new Map<number, number>();
  holds.set(workspace, counts);
  let held: number | null = null;

  function drop(id: number) {
    const left = (counts.get(id) ?? 1) - 1;
    if (left > 0) {
      counts.set(id, left);
      return;
    }
    counts.delete(id);
    workspace.releaseConnection(id);
  }

  function hold(next: number | null) {
    if (next === held) return;
    if (held !== null) drop(held);
    held = next;
    if (next !== null) counts.set(next, (counts.get(next) ?? 0) + 1);
  }

  watch(connectionId, hold, { immediate: true });
  onScopeDispose(() => hold(null));
  // A tab that is closed or reloaded takes its windows with it without unmounting them.
  useEventListener(window, "pagehide", () => {
    if (held !== null) workspace.releaseConnection(held);
  });
}

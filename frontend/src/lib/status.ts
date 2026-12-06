import type { Tone } from "@/components/shared/StatusBadge.vue";
import type { ComponentState } from "@/lib/types";

/** The colour of a component's badge: green when healthy, red when down, amber otherwise. */
export function componentTone(status: ComponentState): Tone {
  if (status === "operational") return "success";
  if (status === "down") return "danger";
  return "warning";
}

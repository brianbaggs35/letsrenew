import type { Component } from "vue";
import { Settings, ShieldCheck } from "@lucide/vue";

export type NavigationItem = { to: string; label: string; icon: Component };

/** The pages in the sidebar, in order. Add a page here and it appears in the menu. */
export const navigation: NavigationItem[] = [
  { to: "/certificates", label: "Certificates", icon: ShieldCheck },
  { to: "/settings", label: "Settings", icon: Settings },
];

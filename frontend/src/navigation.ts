import type { Component } from "vue";
import {
  Activity,
  Globe,
  LayoutDashboard,
  RefreshCw,
  Webhook,
  ScrollText,
  Settings,
  ShieldCheck,
} from "@lucide/vue";

export type NavigationItem = { to: string; label: string; icon: Component };

/** Whether a page is the current one; the home page only matches exactly. */
export function isCurrent(item: NavigationItem, path: string) {
  return item.to === "/" ? path === "/" : path.startsWith(item.to);
}

/** The pages in the sidebar, in order. Add a page here and it appears in the menu. */
export const navigation: NavigationItem[] = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/certificates", label: "Certificates", icon: ShieldCheck },
  { to: "/automations", label: "Automations", icon: RefreshCw },
  { to: "/hooks", label: "Hooks", icon: Webhook },
  { to: "/providers", label: "DNS Providers", icon: Globe },
  { to: "/logs", label: "Logs", icon: ScrollText },
  { to: "/status", label: "Status", icon: Activity },
  { to: "/settings", label: "Settings", icon: Settings },
];

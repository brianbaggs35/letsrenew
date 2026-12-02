import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ExpiryList from "@/components/dashboard/ExpiryList.vue";
import ProviderList from "@/components/providers/ProviderList.vue";
import { injectWorkspace } from "@/composables/workspace-context";
import { certificate, providers } from "./test-helpers";

describe("theme choice", () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    document.documentElement.classList.remove("dark");
  });

  it("starts from the saved choice", async () => {
    localStorage.setItem("letsrenew-theme", "dark");
    const { useTheme } = await import("@/composables/useTheme");
    useTheme();
    expect(document.documentElement.classList.contains("dark")).toBe(true);
  });

  it("falls back to the system preference when storage is blocked", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({ matches: true })),
    );
    const { useTheme } = await import("@/composables/useTheme");
    useTheme();
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("uses light when there is no preference to read", async () => {
    vi.stubGlobal("matchMedia", undefined);
    const { useTheme } = await import("@/composables/useTheme");
    useTheme();
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    vi.unstubAllGlobals();
  });

  it("still switches when the choice cannot be saved", async () => {
    const { useTheme } = await import("@/composables/useTheme");
    const { toggleTheme } = useTheme();
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    toggleTheme();
    await flushPromises();
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    vi.restoreAllMocks();
  });
});

describe("shared pieces", () => {
  it("refuses to inject the workspace outside the app", () => {
    expect(() => injectWorkspace()).toThrow("injectWorkspace was used outside the app");
  });

  it("orders the expiry list by days left, and treats a missing day count as expired", () => {
    const wrapper = mount(ExpiryList, {
      props: {
        certificates: [
          { ...certificate, id: 1, name: "later.example", days_left: 30 },
          { ...certificate, id: 2, name: "unknown.example", days_left: null },
        ],
      },
    });
    expect(wrapper.text().indexOf("unknown.example")).toBeLessThan(
      wrapper.text().indexOf("later.example"),
    );
  });

  it("shows a provider's enabled state as a badge", () => {
    const wrapper = mount(ProviderList, {
      props: { providers: [providers[0], { ...providers[1], enabled: false }] },
    });
    expect(wrapper.text()).toContain("Enabled");
    expect(wrapper.text()).toContain("Disabled");
  });
});

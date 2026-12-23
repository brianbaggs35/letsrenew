import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));
import ExpiryList from "@/components/dashboard/ExpiryList.vue";
import ProviderList from "@/components/providers/ProviderList.vue";
import { injectWorkspace } from "@/composables/workspace-context";
import type { Certificate } from "@/lib/types";
import {
  bodyOf,
  buttonWithText,
  certificate,
  field,
  installFetch,
  mountApp,
  nextStep,
  providers,
  remoteConnection,
  response,
  type Wrapper,
  uuid,
} from "./test-helpers";
import { toast } from "vue-sonner";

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
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    try {
      expect(() => injectWorkspace()).toThrow("injectWorkspace was used outside the app");
      expect(warn).not.toHaveBeenCalled();
    } finally {
      warn.mockRestore();
    }
  });

  it("refuses to inject when a component has no workspace provider", () => {
    const component = defineComponent({
      setup() {
        injectWorkspace();
        return () => h("div");
      },
    });
    expect(() => mount(component)).toThrow("injectWorkspace was used outside the app");
  });

  it("orders the expiry list by days left, and treats a missing day count as expired", () => {
    const wrapper = mount(ExpiryList, {
      props: {
        certificates: [
          { ...certificate, id: uuid(1), name: "later.example", days_left: 30 },
          { ...certificate, id: uuid(2), name: "unknown.example", days_left: null },
        ] as Certificate[],
      },
      global: {
        stubs: {
          RouterLink: { props: ["to"], template: '<a :href="to"><slot /></a>' },
        },
      },
    });
    expect(wrapper.text().indexOf("unknown.example")).toBeLessThan(
      wrapper.text().indexOf("later.example"),
    );
  });

  it("shows a provider's enabled state as a badge", () => {
    const wrapper = mount(ProviderList, {
      props: {
        providers: [providers[0], { ...providers[1], enabled: false }],
        installed: null,
        install: () => Promise.resolve(),
      },
    });
    expect(wrapper.text()).toContain("Enabled");
    expect(wrapper.text()).toContain("Disabled");
  });
});

describe("remaining branches in the pages", () => {
  it("says singular when one certificate needs attention", async () => {
    installFetch({
      "/api/certificates": [{ ...certificate, days_left: 5, expired: false }],
      "/api/providers": providers,
    });
    const wrapper = await mountApp("test-token", "/");
    expect(wrapper.text()).toContain("1 certificate needs attention");
    wrapper.unmount();
  });

  it("filters the certificate list by type", async () => {
    installFetch({
      "/api/certificates": [
        certificate,
        {
          ...certificate,
          id: uuid(2),
          name: "far.example",
          domains: ["far.example"],
          managed: false,
          location: "remote",
        },
      ],
      "/api/providers": providers,
    });
    const wrapper = await mountApp("test-token", "/certificates");
    const select = wrapper.findAll("select").find((item) => item.text().includes("All types"));
    await select?.setValue("remote");
    await flushPromises();
    expect(wrapper.findAll("tbody tr")).toHaveLength(1);
    expect(wrapper.text()).toContain("far.example");
    wrapper.unmount();
  });

  it("says a remote connection has not been tested yet", async () => {
    installFetch({
      "/api/certificates": [],
      "/api/providers": providers,
      "/api/remote-connections": [{ ...remoteConnection, id: 7, host_key_fingerprint: null }],
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    const importForm = wrapper.findAll("form")[1];
    await importForm.findAll("select")[0].setValue("remote");
    await flushPromises();
    expect(wrapper.text()).toContain("(not tested yet)");
    wrapper.unmount();
  });

  it("turns on the option to serve Let's Renew's own HTTPS", async () => {
    installFetch({ "/api/certificates": [], "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await wrapper.get("#issue-serve-app").trigger("click");
    await flushPromises();
    expect(wrapper.get("#issue-serve-app").attributes("aria-checked")).toBe("true");
    wrapper.unmount();
  });

  it("saves a changed local copy directory from the destination wizard", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [{ ...certificate, managed: true, serves_app: false }],
      "/api/providers": providers,
      "/api/remote-connections": [],
      [`POST /api/certificates/${uuid(1)}/destination`]: response({ status: "copied" }),
      [`PUT /api/certificates/${uuid(1)}/destination`]: response({ status: "copied" }),
    });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    await buttonWithText(wrapper, "Change copy destination")?.trigger("click");
    await field(wrapper, "Copy to directory").setValue("/copies/new");
    await nextStep(wrapper);
    await nextStep(wrapper);
    expect(bodyOf(fetchMock, `/api/certificates/${uuid(1)}/destination`).deploy_path).toBe(
      "/copies/new",
    );
    wrapper.unmount();
  });

  it("disables a DNS provider from its switch and says so", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [],
      "/api/providers": providers,
      "/api/remote-connections": [],
    });
    const wrapper = await mountApp("test-token", "/providers");
    await wrapper.get('button[aria-label="Enable IONOS"]').trigger("click");
    await flushPromises();
    expect(bodyOf(fetchMock, "/api/providers/1/enabled")).toEqual({ enabled: false });
    expect(toast.success).toHaveBeenCalledWith("DNS provider disabled.");
    wrapper.unmount();
  });

  it("asks for at most fifty certificates in one renewal", async () => {
    const many = Array.from({ length: 51 }, (_, index) => ({
      ...certificate,
      id: uuid(index + 1),
      name: `c${index + 1}.example`,
      domains: [`c${index + 1}.example`],
    }));
    installFetch({ "/api/certificates": many, "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/certificates/renew");
    for (const item of many) await tick(wrapper, item.id);
    await nextStep(wrapper);
    expect(wrapper.get('[role="alert"]').text()).toBe("Renew at most 50 certificates at a time.");
    wrapper.unmount();
  });

  it("names a refused certificate from the list when the server sends no name", async () => {
    installFetch({
      "/api/certificates": [certificate],
      "/api/providers": providers,
      "POST /api/certificates/renew-many": response({
        results: [
          { id: uuid(1), status: "failed", detail: "Not a managed certificate" },
          { id: uuid(99), status: "failed", detail: "Not a managed certificate" },
        ],
      }),
    });
    const wrapper = await mountApp("test-token", "/certificates/renew");
    await tick(wrapper, uuid(1));
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    const results = wrapper.get('[aria-label="Renewal results"]').text();
    expect(results).toContain("example.com");
    expect(results).toContain("Failed: Not a managed certificate");
    wrapper.unmount();
  });
});

async function tick(wrapper: Wrapper, id: string) {
  await wrapper.get(`#renew-${id}`).trigger("click");
  await flushPromises();
}

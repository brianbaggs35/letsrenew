import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { toast } from "vue-sonner";
import {
  bodyOf,
  field,
  installFetch,
  mountApp,
  providers,
  response,
  type Wrapper,
} from "./test-helpers";
import { installedVersion, isPackageName, normalizedPackage } from "./lib/plugins";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const PLUGINS = "/api/providers/plugins";

/** The install buttons for a package: one in the form, one in the row of each provider using it. */
const installButtons = (wrapper: Wrapper, name: string) =>
  wrapper.findAll(`button[aria-label="Install plugin ${name}"]`);

describe("package names", () => {
  it("are compared the way PyPI compares them", () => {
    expect(normalizedPackage(" Certbot_DNS.ionos ")).toBe("certbot-dns-ionos");
    expect(installedVersion({ "certbot-dns-ionos": "2.0" }, "certbot_dns_ionos")).toBe("2.0");
    expect(installedVersion({}, "certbot-dns-ionos")).toBeNull();
  });

  it("must be names and nothing else", () => {
    expect(isPackageName("certbot-dns-porkbun")).toBe(true);
    expect(isPackageName("--index-url=http://x")).toBe(false);
    expect(isPackageName("")).toBe(false);
  });
});

describe("the DNS Providers page", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("is in the menu, and opens from an old settings address", async () => {
    installFetch();
    const wrapper = await mountApp("test-token", "/settings/dns-providers");

    expect(wrapper.router.currentRoute.value.path).toBe("/providers");
    expect(wrapper.find('nav a[href="/providers"]').text()).toContain("DNS Providers");
    expect(wrapper.text()).toContain("Add a DNS provider");
    wrapper.unmount();
  });

  it("installs the plugin a new provider needs", async () => {
    let installed: Record<string, string> = {};
    const { fetchMock } = installFetch({
      [`GET ${PLUGINS}`]: () => response({ installed }),
      [`POST ${PLUGINS}`]: () => {
        installed = { "certbot-dns-ionos": "2.0.1" };
        return response({ package: "certbot-dns-ionos", version: "2.0.1" });
      },
    });
    const wrapper = await mountApp("test-token", "/providers");
    expect(wrapper.text()).toContain("Plugin not installed");

    await installButtons(wrapper, "certbot-dns-ionos")[0].trigger("click");
    await flushPromises();

    expect(bodyOf(fetchMock, PLUGINS)).toEqual({ package: "certbot-dns-ionos" });
    expect(toast.success).toHaveBeenCalledWith("certbot-dns-ionos is installed.");
    expect(wrapper.text()).toContain("Plugin installed (2.0.1)");
    expect(installButtons(wrapper, "certbot-dns-ionos")).toHaveLength(0);
    wrapper.unmount();
  });

  it("says why a plugin could not be installed and keeps the button", async () => {
    installFetch({
      "/api/providers": providers,
      [`POST ${PLUGINS}`]: () => response({ detail: "No such package" }, 502),
    });
    const wrapper = await mountApp("test-token", "/providers");

    // The row of a provider that already exists has its own button.
    await installButtons(wrapper, "certbot-dns-test")[0].trigger("click");
    await flushPromises();

    expect(toast.error).toHaveBeenCalledWith("No such package");
    expect(installButtons(wrapper, "certbot-dns-test")).toHaveLength(1);
    wrapper.unmount();
  });

  it("offers to install the package typed for another plugin", async () => {
    installFetch();
    const wrapper = await mountApp("test-token", "/providers");
    await field(wrapper, "Provider").setValue("");

    await field(wrapper, "Python package").setValue("--index-url=x");
    expect(wrapper.text()).not.toContain("Plugin not installed");
    await field(wrapper, "Python package").setValue("certbot-dns-porkbun");

    expect(installButtons(wrapper, "certbot-dns-porkbun")).toHaveLength(1);
    wrapper.unmount();
  });

  it("shows no plugin status when the server can't say", async () => {
    installFetch({ [`GET ${PLUGINS}`]: () => response({ detail: "Broken" }, 500) });
    const wrapper = await mountApp("test-token", "/providers");

    expect(toast.error).toHaveBeenCalledWith("Broken");
    expect(wrapper.text()).not.toContain("Plugin not installed");
    wrapper.unmount();
  });
});

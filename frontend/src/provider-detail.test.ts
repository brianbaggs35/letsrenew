import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { toast } from "vue-sonner";
import {
  buttonWithText,
  certificate,
  chooseInDialog,
  dialog,
  installFetch,
  mountApp,
  providers,
  response,
  uuid,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const data = {
  "/api/providers": providers,
  "/api/certificates": [certificate],
};

describe("a DNS provider's page", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("is opened from the list and shows the plugin, what is saved and who uses it", async () => {
    installFetch(data);
    const wrapper = await mountApp("test-token", "/providers");

    await wrapper.get('article a[href="/providers/1"]').trigger("click");
    await flushPromises();

    expect(wrapper.router.currentRoute.value.path).toBe("/providers/1");
    const text = wrapper.text();
    expect(text).toContain("by adding a DNS record through IONOS");
    expect(text).toContain("certbot-dns-ionos");
    expect(text).toContain("dns-ionos");
    expect(text).toContain("Saved, hidden");
    expect(text).toContain("https://api.example.test");
    expect(text).toContain("Option: propagation-seconds");
    expect(text).toContain("Plugin not installed");
    expect(wrapper.find(`a[href="/certificates/${uuid(1)}"]`).text()).toContain("example.com");
    // The menu still marks the section the page belongs to.
    expect(wrapper.find('nav a[href="/providers"]').attributes("aria-current")).toBe("page");
    wrapper.unmount();
  });

  it("says so when nothing is saved and no certificate uses it", async () => {
    installFetch(data);
    const wrapper = await mountApp("test-token", "/providers/2");

    expect(wrapper.text()).toContain("through its Certbot plugin");
    expect(wrapper.text()).toContain("Another Certbot DNS plugin");
    expect(wrapper.text()).toContain("No credentials or options are saved.");
    expect(wrapper.text()).toContain("No certificate uses this provider yet.");
    wrapper.unmount();
  });

  it("lists a custom plugin's saved keys and a setting that was not set", async () => {
    installFetch({
      "/api/providers": [
        { ...providers[0], configured_fields: ["dns_ionos_secret"], values: {}, options: {} },
        { ...providers[1], configured_fields: ["dns_test_token"] },
      ],
    });
    const wrapper = await mountApp("test-token", "/providers/1");
    expect(wrapper.text()).toContain("Not set");

    await wrapper.router.push("/providers/2");
    await flushPromises();

    expect(wrapper.text()).toContain("dns_test_token");
    wrapper.unmount();
  });

  it("installs the plugin from the page", async () => {
    let installed: Record<string, string> = {};
    installFetch({
      ...data,
      "GET /api/providers/plugins": () => response({ installed }),
      "POST /api/providers/plugins": () => {
        installed = { "certbot-dns-ionos": "3.0" };
        return response({ package: "certbot-dns-ionos", version: "3.0" });
      },
    });
    const wrapper = await mountApp("test-token", "/providers/1");

    await wrapper.get('button[aria-label="Install plugin certbot-dns-ionos"]').trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("Plugin installed (3.0)");
    wrapper.unmount();
  });

  it("edits and switches the provider off", async () => {
    const { fetchMock } = installFetch({
      ...data,
      "PUT /api/providers/1/enabled": { status: "updated" },
    });
    const wrapper = await mountApp("test-token", "/providers/1");

    await buttonWithText(wrapper, "Disable")!.trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("DNS provider disabled.");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/providers/1/enabled",
      expect.objectContaining({ method: "PUT", body: JSON.stringify({ enabled: false }) }),
    );

    await buttonWithText(wrapper, "Edit")!.trigger("click");
    await flushPromises();
    expect(dialog()?.textContent).toContain("Edit IONOS");
    wrapper.unmount();
  });

  it("stays on the page when the provider can't be deleted, and leaves when it can", async () => {
    let answer = response({ detail: "DNS provider is used by managed certificates" }, 409);
    installFetch({ ...data, "DELETE /api/providers/1": () => answer });
    const wrapper = await mountApp("test-token", "/providers/1");

    await buttonWithText(wrapper, "Delete")!.trigger("click");
    await chooseInDialog("Delete provider");
    expect(toast.error).toHaveBeenCalledWith("DNS provider is used by managed certificates");
    expect(wrapper.router.currentRoute.value.path).toBe("/providers/1");

    answer = response({ status: "deleted" });
    await buttonWithText(wrapper, "Delete")!.trigger("click");
    await chooseInDialog("Delete provider");
    expect(wrapper.router.currentRoute.value.path).toBe("/providers");
    wrapper.unmount();
  });

  it("says so for a provider that does not exist", async () => {
    installFetch(data);
    const wrapper = await mountApp("test-token", "/providers/99");

    expect(wrapper.text()).toContain("This DNS provider doesn't exist");
    wrapper.unmount();
  });
});

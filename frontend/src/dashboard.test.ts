import { flushPromises, mount } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import MeterBar from "./components/shared/MeterBar.vue";
import { certificate, installFetch, mountApp, providers, settings, uuid } from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const certificates = [
  { ...certificate, id: uuid(1), name: "soon.example", days_left: 5 },
  { ...certificate, id: uuid(2), name: "later.example", days_left: 80, managed: false },
  { ...certificate, id: uuid(3), name: "middle.example", days_left: 40 },
  { ...certificate, id: uuid(4), name: "gone.example", days_left: 0, expired: true },
  { ...certificate, id: uuid(5), name: "missing.example", days_left: null, expires_at: null },
];

describe("Dashboard", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("summarises the certificates and flags the ones that need attention", async () => {
    installFetch({ "/api/certificates": certificates, "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/");
    const stats = wrapper.get('section[aria-label="Certificate summary"]').text();
    expect(stats).toMatch(/5\s*Tracked certificates/);
    expect(stats).toMatch(/1\s*Expiring within 30 days/);
    expect(stats).toMatch(/1\s*Expired/);
    expect(stats).toMatch(/4\s*Auto-renewing/);
    expect(wrapper.get('[role="status"]').text()).toContain("3 certificates need attention");
    expect(wrapper.text()).toContain("Renews at14 days left");
    expect(wrapper.text()).toContain("Production");
  });

  it("lists the soonest expirations first, without certificates that can't be read", async () => {
    installFetch({ "/api/certificates": certificates });
    const wrapper = await mountApp("test-token", "/");
    const names = wrapper
      .findAll("ol li p.font-medium")
      .map((item) => item.text())
      .filter((text) => text.endsWith(".example"));
    expect(names).toEqual(["gone.example", "soon.example", "middle.example", "later.example"]);
    expect(wrapper.text()).toContain("renews automatically");
    const meter = wrapper.get('[aria-label="Time left on soon.example"]')
      .element as HTMLProgressElement;
    expect(meter.value).toBe(6);
  });

  it("lists the health breakdown as text", async () => {
    installFetch({ "/api/certificates": certificates });
    const wrapper = await mountApp("test-token", "/");
    const legend = wrapper.findAll("li").map((item) => item.text());
    for (const entry of [/Healthy\s*2/, /Expiring soon\s*1/, /Expired\s*1/, /Unavailable\s*1/]) {
      expect(legend.some((text) => entry.test(text))).toBe(true);
    }
  });

  it("guides a new install through its first steps", async () => {
    installFetch();
    const wrapper = await mountApp("test-token", "/");
    expect(wrapper.text()).toContain("3 steps left");
    expect(wrapper.text()).toContain("Nothing is expiring.");
    expect(wrapper.find('[role="status"]').exists()).toBe(false);
    expect(wrapper.text()).toContain("0 of 0");
    expect(wrapper.text()).not.toContain("NaN");

    const step = (title: string) =>
      wrapper.findAll("ol a").find((link) => link.text().includes(title));
    await step("Add a DNS provider")?.trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/settings/dns-providers");
  });

  it("ticks off the steps as they are done and hides the guide when finished", async () => {
    installFetch({
      "/api/providers": providers,
      "/api/settings": { ...settings, acme_email: "me@example.com", acme_staging: true },
    });
    const wrapper = await mountApp("test-token", "/");
    expect(wrapper.text()).toContain("1 step left");
    expect(wrapper.text()).toContain("Staging (test)");

    installFetch({
      "/api/certificates": [certificate],
      "/api/providers": providers,
      "/api/settings": { ...settings, acme_email: "me@example.com" },
    });
    const finished = await mountApp("test-token", "/");
    expect(finished.text()).not.toContain("Get started");
    expect(finished.find('[role="status"]').exists()).toBe(false);
    expect(toast.error).not.toHaveBeenCalled();
  });
});

describe("MeterBar", () => {
  it("keeps its value between 0 and 100", () => {
    const meter = (value: number) =>
      mount(MeterBar, { props: { value, label: "Meter", tone: "neutral" } }).get("progress")
        .element as HTMLProgressElement;
    expect(meter(-20).value).toBe(0);
    expect(meter(250).value).toBe(100);
    expect(meter(49.6).value).toBe(50);
  });
});

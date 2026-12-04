import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  bodyOf,
  nextStep,
  buttonWithText,
  certificate,
  chooseInDialog,
  field,
  go,
  installFetch,
  login,
  mountApp,
  providers,
  response,
  settings,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

describe("LetsRenew app", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("shows sign-in, reports invalid credentials, and logs in", async () => {
    const { handlers, fetchMock } = installFetch();
    handlers["/api/login"] = response({ detail: "Incorrect password" }, 401);
    const wrapper = await mountApp();
    expect(wrapper.text()).toContain("Welcome back");
    expect(wrapper.text()).toContain("make up");
    await login(wrapper);
    expect(wrapper.get('[role="alert"]').text()).toContain("Incorrect password");

    handlers["/api/login"] = { token: "test-token" };
    await login(wrapper);
    const requested = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(requested).toEqual(
      expect.arrayContaining(["/api/certificates", "/api/settings", "/api/remote-connections"]),
    );
    expect(wrapper.text()).toContain("Your certificates");
    expect(sessionStorage.getItem("letsrenew-token")).toBe("test-token");
    expect(wrapper.text()).toContain("No certificates tracked yet.");
  });

  it("loads certificates, shows expiration states, and supports renew and delete", async () => {
    installFetch({
      "/api/certificates": [
        certificate,
        { ...certificate, id: 2, name: "expired", days_left: 0, expired: true, managed: false },
        {
          ...certificate,
          id: 3,
          name: "missing",
          expires_at: null,
          days_left: null,
          expired: null,
          available: false,
        },
        { ...certificate, id: 4, name: "monitor", managed: false, days_left: 31 },
        { ...certificate, id: 5, name: "no domains", domains: [], days_left: 30 },
        { ...certificate, id: 6, name: "app", serves_app: true },
      ],
      "/api/providers": providers,
    });
    const wrapper = await mountApp("test-token");
    const text = wrapper.text();
    expect(text).toContain("45 days");
    expect(text).toContain("Expired");
    expect(text).toContain("Unavailable");
    expect(text).toContain("Monitor only");
    expect(text.match(/Serving Let's Renew/g)).toHaveLength(1);
    expect(wrapper.findAll('[data-status="expiring"]')).toHaveLength(1);
    expect(wrapper.findAll('[data-status="valid"]')).toHaveLength(3);

    const renewButtons = wrapper.findAll("button").filter((button) => button.text() === "Renew");
    await renewButtons[0].trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Renewal completed and files deployed.");

    await wrapper.get('button[aria-label="Stop tracking example.com"]').trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Stop tracking example.com?");
    await chooseInDialog("Cancel");
    expect(toast.success).not.toHaveBeenCalledWith("Certificate removed from tracking.");
    await wrapper.get('button[aria-label="Stop tracking example.com"]').trigger("click");
    await flushPromises();
    await chooseInDialog("Stop tracking");
    expect(toast.success).toHaveBeenCalledWith("Certificate removed from tracking.");
  });

  it("handles expired sessions and API error bodies that cannot be parsed", async () => {
    installFetch({
      "/api/certificates": () => ({
        ok: false,
        status: 401,
        json: async () => {
          throw new Error("not json");
        },
      }),
    });
    const wrapper = await mountApp("stale-token");
    expect(sessionStorage.getItem("letsrenew-token")).toBeNull();
    expect(toast.error).toHaveBeenCalledWith("Request failed (401)");
    expect(wrapper.text()).toContain("Welcome back");
  });

  it("navigates with the sidebar, marks the current page and sends unknown addresses home", async () => {
    installFetch();
    const wrapper = await mountApp("test-token", "/");
    expect(wrapper.router.currentRoute.value.path).toBe("/");
    expect(wrapper.get('[data-slot="sidebar-header"] img[alt=""]').attributes("src")).toBeTruthy();
    const nav = wrapper.get('[data-slot="sidebar-content"]');
    expect(nav.get('[aria-current="page"]').text()).toBe("Dashboard");
    expect(wrapper.get("header p").text()).toBe("Dashboard");

    await nav.get('a[href^="/settings"]').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/settings/letsencrypt");
    expect(nav.get('[aria-current="page"]').text()).toBe("Settings");
    expect(wrapper.get("header p").text()).toBe("Settings");

    await go(wrapper, "/nowhere/at/all");
    expect(wrapper.router.currentRoute.value.path).toBe("/");
    await go(wrapper, "/certificates");
    expect(nav.get('[aria-current="page"]').text()).toBe("Certificates");
    await wrapper.get('a[href="/"]').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/");
  });

  it("collapses and expands the menu", async () => {
    installFetch();
    const wrapper = await mountApp("test-token");
    const sidebar = () => wrapper.get('[data-slot="sidebar"]');
    const before = sidebar().attributes("data-state");
    await wrapper.get('button[aria-label="Collapse or expand the menu"]').trigger("click");
    expect(sidebar().attributes("data-state")).not.toBe(before);
    await wrapper.get('button[aria-label="Collapse or expand the menu"]').trigger("click");
    expect(sidebar().attributes("data-state")).toBe(before);
  });

  it("issues a certificate and imports one", async () => {
    const { fetchMock } = installFetch({ "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await field(wrapper, "Copy to directory").setValue("/deploy/example.com");
    await nextStep(wrapper);
    await field(wrapper, "Certificate name").setValue("example.com");
    await field(wrapper, "Domains").setValue("example.com, www.example.com");
    await field(wrapper, "Account email").setValue("admin@example.com");
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await nextStep(wrapper);
    expect(toast.success).toHaveBeenCalledWith("Certificate issued and deployed.");
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates");
    expect(bodyOf(fetchMock, "/api/certificates/issue")).toEqual({
      name: "example.com",
      domains: ["example.com", "www.example.com"],
      email: "admin@example.com",
      provider_id: 1,
      location: "local",
      deploy_path: "/deploy/example.com",
      serve_app: false,
      remote_connection_id: null,
      remote_deploy_path: null,
    });

    await go(wrapper, "/certificates/new");
    await wrapper.get("#issue-serve-app").trigger("click");
    expect(field(wrapper, "Copy to directory").attributes("disabled")).toBeDefined();
    await nextStep(wrapper);
    await field(wrapper, "Certificate name").setValue("example.com");
    await field(wrapper, "Domains").setValue("example.com");
    await field(wrapper, "Account email").setValue("admin@example.com");
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await nextStep(wrapper);
    expect(bodyOf(fetchMock, "/api/certificates/issue").serve_app).toBe(true);

    await go(wrapper, "/certificates/new");
    await field(wrapper, "Label").setValue("Imported");
    await field(wrapper, "Certificate file path").setValue("/certs/fullchain.pem");
    await field(wrapper, "Private key file path").setValue("/certs/privkey.pem");
    await wrapper.findAll("form")[1].trigger("submit");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Certificate added for expiration monitoring.");
    expect(bodyOf(fetchMock, "/api/certificates/import")).toEqual({
      name: "Imported",
      location: "local",
      cert_path: "/certs/fullchain.pem",
      key_path: "/certs/privkey.pem",
      remote_connection_id: null,
    });

    await go(wrapper, "/certificates/new");
    await field(wrapper, "Label").setValue("Imported");
    await field(wrapper, "Certificate file path").setValue("/certs/fullchain.pem");
    await wrapper.findAll("form")[1].trigger("submit");
    await flushPromises();
    expect(bodyOf(fetchMock, "/api/certificates/import").key_path).toBeNull();
  });

  it("uses the account email from the settings when none is entered", async () => {
    const { fetchMock } = installFetch({
      "/api/providers": providers,
      "/api/settings": { ...settings, acme_email: "saved@example.com" },
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Leave empty to use saved@example.com from Settings.");
    expect(field(wrapper, "Account email").attributes("required")).toBeUndefined();
    await field(wrapper, "Certificate name").setValue("a.example");
    await field(wrapper, "Domains").setValue("a.example");
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await nextStep(wrapper);
    expect(bodyOf(fetchMock, "/api/certificates/issue")).not.toHaveProperty("email");
  });

  it("reports issue, import and action failures", async () => {
    const { handlers } = installFetch({ "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/certificates/new");
    const failNext = (method: string, path: string, detail: string) => {
      handlers[`${method} ${path}`] = () => Promise.reject(detail);
    };
    const lastError = () => vi.mocked(toast.error).mock.calls.at(-1)?.[0];
    await nextStep(wrapper);
    await field(wrapper, "Certificate name").setValue("example.com");
    await field(wrapper, "Domains").setValue("example.com");
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);

    failNext("POST", "/api/certificates/issue", "issue failed");
    await nextStep(wrapper);
    expect(lastError()).toBe("issue failed");

    handlers["POST /api/certificates/issue"] = response({ detail: "issue error" }, 502);
    await nextStep(wrapper);
    expect(lastError()).toBe("issue error");

    failNext("POST", "/api/certificates/import", "import failed");
    await wrapper.findAll("form")[1].trigger("submit");
    await flushPromises();
    expect(lastError()).toBe("import failed");

    handlers["POST /api/certificates/import"] = response({ detail: "import error" }, 502);
    await wrapper.findAll("form")[1].trigger("submit");
    await flushPromises();
    expect(lastError()).toBe("import error");
  });

  it("shows the empty provider hint and handles non-Error failures and sign out", async () => {
    const { handlers } = installFetch();
    handlers["/api/login"] = () => Promise.reject("login failed");
    const wrapper = await mountApp();
    await login(wrapper);
    expect(wrapper.text()).toContain("login failed");

    handlers["/api/certificates"] = () => Promise.reject("load failed");
    await mountApp("test-token");
    expect(toast.error).toHaveBeenCalledWith("load failed");

    handlers["/api/certificates"] = [];
    const signedIn = await mountApp("test-token", "/certificates/new");
    await nextStep(signedIn);
    await nextStep(signedIn);
    expect(signedIn.text()).toContain("Enter the certificate name, such as example.com.");
    await field(signedIn, "Certificate name").setValue("example.com");
    await field(signedIn, "Domains").setValue("example.com");
    await nextStep(signedIn);
    expect(signedIn.text()).toContain(
      "Add and enable a DNS provider in the DNS providers tab first.",
    );
    await nextStep(signedIn);
    expect(signedIn.text()).toContain("Choose an enabled DNS provider to verify the domains.");
    await buttonWithText(signedIn, "Sign out")?.trigger("click");
    expect(sessionStorage.getItem("letsrenew-token")).toBeNull();
    expect(signedIn.text()).toContain("Welcome back");
  });

  it("toggles the dark theme and remembers the choice", async () => {
    installFetch();
    localStorage.clear();
    const wrapper = await mountApp();
    const toggle = () => wrapper.get('button[aria-label^="Switch to the"]');
    const before = document.documentElement.classList.contains("dark");
    await toggle().trigger("click");
    expect(document.documentElement.classList.contains("dark")).toBe(!before);
    expect(localStorage.getItem("letsrenew-theme")).toBe(before ? "light" : "dark");
    await toggle().trigger("click");
    expect(document.documentElement.classList.contains("dark")).toBe(before);

    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    await toggle().trigger("click");
    expect(document.documentElement.classList.contains("dark")).toBe(!before);
    vi.restoreAllMocks();
  });

  it("mounts the production entry point", async () => {
    installFetch();
    document.body.innerHTML = '<div id="app"></div>';
    await import("./main");
    await flushPromises();
    expect(document.querySelector("#app")?.textContent).toContain("Welcome back");
  });
});

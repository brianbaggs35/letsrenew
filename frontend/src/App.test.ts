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
  remoteConnection,
  response,
  renewalAutomation,
  settings,
  uuid,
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
    expect(wrapper.text()).toContain("username and password");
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

  it("signs in with a passkey when browser WebAuthn is available", async () => {
    const originalCredentials = navigator.credentials;
    const byte = new Uint8Array([1, 2, 3]).buffer;
    const { fetchMock } = installFetch({
      "POST /api/passkeys/authentication/options": {
        challenge: "AQ",
        rpId: "localhost",
        timeout: 60000,
        userVerification: "required",
      },
      "POST /api/passkeys/authentication/verify": { token: "passkey-session" },
    });
    Object.defineProperty(navigator, "credentials", {
      configurable: true,
      value: {
        create: vi.fn(),
        get: vi.fn().mockResolvedValue({
          id: "passkey-id",
          rawId: byte,
          type: "public-key",
          authenticatorAttachment: "platform",
          response: {
            clientDataJSON: byte,
            authenticatorData: byte,
            signature: byte,
            userHandle: null,
          },
        }),
      },
    });
    vi.stubGlobal("PublicKeyCredential", class {});
    try {
      const wrapper = await mountApp();
      expect(wrapper.text()).toContain("Sign in with a passkey");
      await wrapper.get('button[aria-label="Sign in with a passkey"]').trigger("click");
      await flushPromises();
      expect(wrapper.text()).toContain("Your certificates");
    } finally {
      Object.defineProperty(navigator, "credentials", {
        configurable: true,
        value: originalCredentials,
      });
      vi.unstubAllGlobals();
    }
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/passkeys/authentication/verify",
      expect.objectContaining({ method: "POST" }),
    );
    expect(sessionStorage.getItem("letsrenew-token")).toBe("passkey-session");
  });

  it("loads certificates, shows expiration states, and supports renew and delete", async () => {
    installFetch({
      "/api/certificates": [
        certificate,
        {
          ...certificate,
          id: uuid(2),
          name: "expired",
          days_left: 0,
          expired: true,
          managed: false,
        },
        {
          ...certificate,
          id: 3,
          name: "missing",
          expires_at: null,
          days_left: null,
          expired: null,
          available: false,
        },
        { ...certificate, id: uuid(4), name: "monitor", managed: false, days_left: 31 },
        { ...certificate, id: uuid(5), name: "no domains", domains: [], days_left: 30 },
        { ...certificate, id: uuid(6), name: "app", serves_app: true },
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
    await go(wrapper, "/certificates/7");
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates");
    await go(wrapper, `/certificates/${uuid(1)}`);
    expect(wrapper.router.currentRoute.value.path).toBe(`/certificates/${uuid(1)}`);
    await go(wrapper, "/certificates");
    expect(nav.get('[aria-current="page"]').text()).toBe("Certificates");
    await wrapper.get('a[href="/"]').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/");
  });

  it("lists managed renewals and saves an optional post-renew copy workflow", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [
        certificate,
        { ...certificate, id: uuid(2), name: "watch.example", managed: false },
      ],
      "/api/automations": [renewalAutomation],
      "/api/providers": providers,
    });
    const wrapper = await mountApp("test-token", "/automations");

    expect(wrapper.get('[data-slot="sidebar-content"] [aria-current="page"]').text()).toBe(
      "Automations",
    );
    expect(wrapper.text()).toContain("example.com");
    expect(wrapper.text()).not.toContain("watch.example");

    await wrapper.get('button[aria-label="Configure workflow for example.com"]').trigger("click");
    await field(wrapper, "Copy to directory").setValue("/opt/renewed-certs");
    await nextStep(wrapper);
    await buttonWithText(wrapper, "Save and copy")?.trigger("click");
    await flushPromises();

    expect(bodyOf(fetchMock, `/api/certificates/${uuid(1)}/destination`)).toEqual({
      location: "local",
      deploy_path: "/opt/renewed-certs",
      remote_connection_id: null,
      remote_deploy_path: null,
    });
  });

  it("configures a remote copy workflow for a managed renewal", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate],
      "/api/automations": [renewalAutomation],
      "/api/providers": providers,
      "/api/remote-connections": [{ ...remoteConnection, host_key_fingerprint: "SHA256:trusted" }],
    });
    const wrapper = await mountApp("test-token", "/automations");

    await wrapper.get('button[aria-label="Configure workflow for example.com"]').trigger("click");
    await field(wrapper, "Certificate type").setValue("remote");
    await field(wrapper, "Remote connection").setValue("7");
    await field(wrapper, "Directory on the remote machine").setValue("/etc/ssl/example");
    await nextStep(wrapper);
    await buttonWithText(wrapper, "Save and copy")?.trigger("click");
    await flushPromises();

    expect(bodyOf(fetchMock, `/api/certificates/${uuid(1)}/destination`)).toEqual({
      location: "remote",
      deploy_path: null,
      remote_connection_id: 7,
      remote_deploy_path: "/etc/ssl/example",
    });
  });

  it("pauses and removes an automation without removing its certificate", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [{ ...certificate, automation_id: uuid(10), automation_enabled: true }],
      "/api/automations": [renewalAutomation],
    });
    const wrapper = await mountApp("test-token", "/automations");

    await wrapper.get('button[aria-label="Pause example.com"]').trigger("click");
    await flushPromises();
    expect(bodyOf(fetchMock, `/api/automations/${uuid(10)}`)).toEqual({ enabled: false });

    await wrapper.get('button[aria-label="Remove automation for example.com"]').trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Remove automation for example.com?");
    await chooseInDialog("Remove automation");
    expect(
      fetchMock.mock.calls.some(
        (call) =>
          String(call[0]) === `/api/automations/${uuid(10)}` && call[1]?.method === "DELETE",
      ),
    ).toBe(true);
    expect(
      fetchMock.mock.calls.some(
        (call) =>
          String(call[0]) === `/api/certificates/${uuid(1)}` && call[1]?.method === "DELETE",
      ),
    ).toBe(false);
  });

  it("sets up a renewal automation from a managed certificate detail page", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [{ ...certificate, automation_id: null, automation_enabled: false }],
    });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);

    await buttonWithText(wrapper, "Set up renewal automation")?.trigger("click");
    await flushPromises();

    expect(
      fetchMock.mock.calls.some(
        (call) =>
          String(call[0]) === `/api/certificates/${uuid(1)}/automation` &&
          call[1]?.method === "POST",
      ),
    ).toBe(true);
  });

  it("links an active certificate automation to its management page", async () => {
    installFetch({
      "/api/certificates": [{ ...certificate, automation_id: uuid(10), automation_enabled: true }],
      "/api/automations": [renewalAutomation],
    });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);

    const manageLink = wrapper
      .findAll(`a[href="/automations/${uuid(10)}"]`)
      .find((link) => link.text() === "Manage automation");
    await manageLink?.trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe(`/automations/${uuid(10)}`);
    expect(wrapper.get("h1").text()).toBe("example.com");
  });

  it("creates a managed renewal from the Automations wizard", async () => {
    const { fetchMock } = installFetch({ "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/automations/new");

    await nextStep(wrapper);
    await field(wrapper, "Certificate name").setValue("renew.example");
    await field(wrapper, "Domains").setValue("renew.example");
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await nextStep(wrapper);

    expect(bodyOf(fetchMock, "/api/automations")).toMatchObject({
      name: "renew.example",
      domains: ["renew.example"],
      provider_id: 1,
      location: "local",
      deploy_path: "/deploy",
    });
    expect(wrapper.router.currentRoute.value.path).toBe("/automations");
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
      "Add and enable a DNS provider on the DNS Providers page first.",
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

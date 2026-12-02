import { mount, flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App.vue";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const providers = [
  { id: 1, name: "IONOS", plugin: "ionos", package: "certbot-dns-ionos", has_credentials: true },
  {
    id: 2,
    name: "No credentials",
    plugin: "test",
    package: "certbot-dns-test",
    has_credentials: false,
  },
];
const certificate = {
  id: 1,
  name: "example.com",
  domains: ["example.com"],
  cert_path: "/cert/example.pem",
  expires_at: "2026-12-01T00:00:00Z",
  days_left: 45,
  expired: false,
  available: true,
  managed: true,
  deploy_path: "/deploy",
  serves_app: false,
};
const catalog = [
  { name: "IONOS", plugin: "ionos", package: "certbot-dns-ionos" },
  { name: "Cloudflare", plugin: "cloudflare", package: "certbot-dns-cloudflare" },
];

function response(data: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => data,
  };
}

function installFetch(overrides: Record<string, unknown> = {}) {
  const handlers: Record<string, unknown> = {
    "/api/certificates": [],
    "/api/providers": [],
    "/api/providers/catalog": catalog,
    "/api/login": { token: "test-token" },
    ...overrides,
  };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const method = init?.method ?? "GET";
    const result = handlers[`${method} ${url.pathname}`] ?? handlers[url.pathname];
    if (result instanceof Error) throw result;
    if (typeof result === "function") return (result as () => unknown)();
    if (
      result &&
      typeof result === "object" &&
      "ok" in result &&
      "status" in result &&
      "json" in result
    ) {
      return result;
    }
    return response(result);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, handlers };
}

async function mountApp(token?: string) {
  if (token) sessionStorage.setItem("letsrenew-token", token);
  const wrapper = mount(App, { attachTo: document.body });
  await flushPromises();
  return wrapper;
}

type Wrapper = Awaited<ReturnType<typeof mountApp>>;

async function login(wrapper: Wrapper) {
  await wrapper.get('input[type="password"]').setValue("correct");
  await wrapper.get("form").trigger("submit");
  await flushPromises();
}

/** The control that the label starting with this text belongs to. */
function field(wrapper: Wrapper, label: string) {
  const match = wrapper.findAll("label").find((candidate) => candidate.text().startsWith(label));
  return wrapper.get(`[id="${match?.attributes("for")}"]`);
}

const buttonWithText = (wrapper: Wrapper, text: string) =>
  wrapper.findAll("button").find((button) => button.text() === text);

async function openProviders(wrapper: Wrapper) {
  await buttonWithText(wrapper, "DNS providers")?.trigger("click");
  await flushPromises();
}

async function openCertificates(wrapper: Wrapper) {
  await buttonWithText(wrapper, "Certificates")?.trigger("click");
  await flushPromises();
}

async function chooseInDialog(text: string) {
  const button = [...document.body.querySelectorAll("button")].find(
    (candidate) => candidate.textContent?.trim() === text,
  );
  button?.click();
  await flushPromises();
}

function bodyOf(fetchMock: ReturnType<typeof installFetch>["fetchMock"], path: string) {
  const call = fetchMock.mock.calls
    .filter((entry) => String(entry[0]) === path && entry[1]?.body)
    .at(-1);
  return JSON.parse(String(call?.[1]?.body));
}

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
    expect(fetchMock.mock.calls.map((call) => String(call[0]))).toContain("/api/certificates");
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

    const stats = wrapper.get('section[aria-label="Certificate summary"]').text();
    expect(stats).toMatch(/6\s*Tracked certificates/);
    expect(stats).toMatch(/1\s*Expiring within 30 days/);
    expect(stats).toMatch(/1\s*Expired/);
    expect(stats).toMatch(/4\s*Auto-renewing/);

    const renewButtons = wrapper.findAll("button").filter((button) => button.text() === "Renew");
    await renewButtons[0].trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Renewal completed and files deployed.");

    await wrapper.findAll('button[aria-label="Remove from tracking"]')[0].trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Stop tracking example.com?");
    await chooseInDialog("Cancel");
    expect(toast.success).not.toHaveBeenCalledWith("Certificate removed from tracking.");
    await wrapper.findAll('button[aria-label="Remove from tracking"]')[0].trigger("click");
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

  it("configures a preset provider and reports invalid JSON", async () => {
    installFetch();
    const wrapper = await mountApp("test-token");
    await openProviders(wrapper);
    const preset = field(wrapper, "Provider preset");
    await preset.setValue("cloudflare");
    expect((field(wrapper, "Configuration name").element as HTMLInputElement).value).toBe(
      "Cloudflare",
    );
    expect((field(wrapper, "Python package").element as HTMLInputElement).value).toBe(
      "certbot-dns-cloudflare",
    );
    await preset.setValue("");
    expect((field(wrapper, "Configuration name").element as HTMLInputElement).value).toBe(
      "Cloudflare",
    );

    await field(wrapper, "Credentials JSON").setValue("{invalid");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.text()).toContain("Enter valid JSON");
    await field(wrapper, "Credentials JSON").setValue("{}");
    await field(wrapper, "Plugin options JSON").setValue("nope");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.text()).toContain("Enter valid JSON");
  });

  it("saves a provider, issues a certificate, and imports one", async () => {
    const { fetchMock } = installFetch({ "/api/providers": providers });
    const wrapper = await mountApp("test-token");
    await openProviders(wrapper);
    await field(wrapper, "Credentials JSON").setValue('{"dns_ionos_secret":"secret"}');
    await field(wrapper, "Plugin options JSON").setValue("{}");
    await field(wrapper, "Configuration name").setValue("Test IONOS");
    await field(wrapper, "Plugin identifier").setValue("custom-ionos");
    await field(wrapper, "Python package").setValue("certbot-dns-custom-ionos");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith(
      "DNS provider saved. Credentials are encrypted in the database.",
    );
    expect(bodyOf(fetchMock, "/api/providers")).toMatchObject({
      name: "Test IONOS",
      plugin: "custom-ionos",
      credentials: { dns_ionos_secret: "secret" },
      options: {},
    });

    await openCertificates(wrapper);
    await field(wrapper, "Certificate name").setValue("example.com");
    await field(wrapper, "Domains").setValue("example.com, www.example.com");
    await field(wrapper, "Account email").setValue("admin@example.com");
    await field(wrapper, "DNS provider").setValue("1");
    await field(wrapper, "Deployment directory").setValue("/deploy/example.com");
    const issueForm = wrapper.findAll("form")[0];
    await issueForm.trigger("submit");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Certificate issued and deployed.");
    expect(bodyOf(fetchMock, "/api/certificates/issue")).toEqual({
      name: "example.com",
      domains: ["example.com", "www.example.com"],
      email: "admin@example.com",
      provider_id: 1,
      deploy_path: "/deploy/example.com",
      serve_app: false,
    });

    await wrapper.get("#issue-serve-app").trigger("click");
    expect(field(wrapper, "Deployment directory").attributes("disabled")).toBeDefined();
    await issueForm.trigger("submit");
    await flushPromises();
    expect(bodyOf(fetchMock, "/api/certificates/issue").serve_app).toBe(true);

    await field(wrapper, "Label").setValue("Imported");
    await field(wrapper, "Certificate file path").setValue("/certs/fullchain.pem");
    await field(wrapper, "Private key file path").setValue("/certs/privkey.pem");
    await wrapper.findAll("form")[1].trigger("submit");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Certificate added for expiration monitoring.");
    expect(bodyOf(fetchMock, "/api/certificates/import")).toEqual({
      name: "Imported",
      cert_path: "/certs/fullchain.pem",
      key_path: "/certs/privkey.pem",
    });

    await field(wrapper, "Private key file path").setValue("");
    await wrapper.findAll("form")[1].trigger("submit");
    await flushPromises();
    expect(bodyOf(fetchMock, "/api/certificates/import").key_path).toBeNull();
  });

  it("reports issue, import, provider, and action failures", async () => {
    const { handlers } = installFetch({ "/api/providers": providers });
    const wrapper = await mountApp("test-token");
    const failNext = (method: string, path: string, detail: string) => {
      handlers[`${method} ${path}`] = () => Promise.reject(detail);
    };
    const lastError = () => vi.mocked(toast.error).mock.calls.at(-1)?.[0];

    await openProviders(wrapper);
    failNext("POST", "/api/providers", "provider failed");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(lastError()).toBe("provider failed");

    await openCertificates(wrapper);
    failNext("POST", "/api/certificates/issue", "issue failed");
    await wrapper.findAll("form")[0].trigger("submit");
    await flushPromises();
    expect(lastError()).toBe("issue failed");

    handlers["POST /api/certificates/issue"] = response({ detail: "issue error" }, 502);
    await wrapper.findAll("form")[0].trigger("submit");
    await flushPromises();
    expect(lastError()).toBe("issue error");

    failNext("POST", "/api/certificates/import", "import failed");
    await wrapper.findAll("form")[1].trigger("submit");
    await flushPromises();
    expect(lastError()).toBe("import failed");

    handlers["POST /api/certificates/import"] = response({ detail: "import error" }, 502);
    await wrapper.findAll("form")[1].trigger("submit");
    await flushPromises();
    expect(lastError()).toBe("import error");

    await openProviders(wrapper);
    handlers["DELETE /api/providers/1"] = () => Promise.reject("delete failed");
    await wrapper.findAll('button[aria-label="Delete provider"]')[0].trigger("click");
    await flushPromises();
    await chooseInDialog("Delete provider");
    expect(lastError()).toBe("delete failed");
    handlers["DELETE /api/providers/1"] = response({ detail: "delete error" }, 502);
    await wrapper.findAll('button[aria-label="Delete provider"]')[0].trigger("click");
    await flushPromises();
    await chooseInDialog("Delete provider");
    expect(lastError()).toBe("delete error");
    handlers["DELETE /api/providers/1"] = {};
    await wrapper.findAll('button[aria-label="Delete provider"]')[0].trigger("click");
    await flushPromises();
    await chooseInDialog("Delete provider");
    expect(toast.success).toHaveBeenCalledWith("Provider removed.");
  });

  it("handles non-Error login and loading failures, provider lists, and sign out", async () => {
    const { handlers } = installFetch();
    handlers["/api/login"] = () => Promise.reject("login failed");
    const wrapper = await mountApp();
    await login(wrapper);
    expect(wrapper.text()).toContain("login failed");

    handlers["/api/certificates"] = () => Promise.reject("load failed");
    await mountApp("test-token");
    expect(toast.error).toHaveBeenCalledWith("load failed");
    handlers["/api/certificates"] = [];
    handlers["/api/providers"] = providers;
    const providerView = await mountApp("test-token");
    await openProviders(providerView);
    expect(providerView.text()).toContain("IONOS");
    expect(providerView.text()).toContain("No credentials");
    await buttonWithText(providerView, "Sign out")?.trigger("click");
    expect(sessionStorage.getItem("letsrenew-token")).toBeNull();
    expect(providerView.text()).toContain("Welcome back");
  });

  it("shows an empty provider list and explains why issuing needs one", async () => {
    installFetch();
    const wrapper = await mountApp("test-token");
    expect(wrapper.text()).toContain("Add DNS credentials in the DNS providers tab first.");
    expect(buttonWithText(wrapper, "Issue certificate")?.attributes("disabled")).toBeDefined();
    await openProviders(wrapper);
    expect(wrapper.text()).toContain("No DNS providers configured.");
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

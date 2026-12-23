import { flushPromises, mount } from "@vue/test-utils";
import { createMemoryHistory } from "vue-router";
import { vi } from "vitest";
import App from "./App.vue";
import { createAppRouter } from "./router";
import type { Provider } from "@/lib/types";

/** A certificate or automation id: a UUID made from a small number, so tests can name them. */
export const uuid = (number: number) =>
  `00000000-0000-4000-8000-${String(number).padStart(12, "0")}`;

export const providers: Provider[] = [
  {
    id: 1,
    name: "IONOS",
    plugin: "ionos",
    package: "certbot-dns-ionos",
    enabled: true,
    has_credentials: true,
    configured_fields: ["dns_ionos_prefix", "dns_ionos_secret", "dns_ionos_endpoint"],
    values: { dns_ionos_endpoint: "https://api.example.test" },
    options: { "propagation-seconds": "60" },
  },
  {
    id: 2,
    name: "No credentials",
    plugin: "test",
    package: "certbot-dns-test",
    enabled: true,
    has_credentials: false,
    configured_fields: [],
    values: {},
    options: {},
  },
];

export const certificate = {
  id: uuid(1),
  name: "example.com",
  domains: ["example.com"],
  cert_path: "/cert/example.pem",
  key_path: "/cert/example.key",
  provider_id: 1,
  created_at: "2026-09-02T00:00:00Z",
  issued_at: "2026-09-02T00:00:00Z",
  expires_at: "2026-12-01T00:00:00Z",
  issuer: "Let's Encrypt",
  days_left: 45,
  expired: false,
  available: true,
  managed: true,
  deploy_path: "/deploy",
  serves_app: false,
  location: "local",
  remote_connection_id: null,
  remote_connection_name: null,
  remote_deploy_path: null,
};

export const renewalAutomation = {
  id: uuid(10),
  certificate_id: certificate.id,
  enabled: true,
  created_at: certificate.created_at,
  certificate: { ...certificate, automation_id: uuid(10), automation_enabled: true },
};

export const catalog = [
  {
    name: "IONOS",
    plugin: "ionos",
    package: "certbot-dns-ionos",
    fields: [
      { key: "dns_ionos_prefix", label: "API key prefix", secret: true, optional: false },
      { key: "dns_ionos_secret", label: "API key secret", secret: true, optional: false },
      { key: "dns_ionos_endpoint", label: "API endpoint", secret: false, optional: true },
    ],
  },
  {
    name: "Cloudflare",
    plugin: "cloudflare",
    package: "certbot-dns-cloudflare",
    fields: [
      { key: "dns_cloudflare_api_token", label: "API token", secret: true, optional: false },
    ],
  },
  {
    name: "Google Cloud DNS",
    plugin: "google",
    package: "certbot-dns-google",
    fields: [
      { key: "service_account_json", label: "Service account JSON", secret: true, optional: false },
    ],
  },
];

export const settings = {
  acme_email: "",
  acme_staging: false,
  renew_before_days: 14,
  remote_certificate_directory: "/etc/letsencrypt/live",
  allow_remote_commands: false,
  hook_timeout_seconds: 30,
};

export const remoteConnection = {
  id: 7,
  name: "Web 1",
  host: "web1.example.com",
  port: 2222,
  username: "deploy",
  auth_method: "key",
  key_path: "/keys/id_ed25519",
  has_password: false,
  has_private_key: true,
  has_passphrase: true,
  host_key_type: null,
  host_key_fingerprint: null,
};

export function response(data: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: () => Promise.resolve(data) };
}

function requestPath(input: RequestInfo | URL) {
  if (typeof input === "string") return input;
  return input instanceof URL ? input.href : input.url;
}

export function installFetch(overrides: Record<string, unknown> = {}) {
  const handlers: Record<string, unknown> = {
    "/api/certificates": [],
    "/api/automations": [],
    "/api/providers": [],
    "/api/providers/catalog": catalog,
    "/api/providers/plugins": { installed: {} },
    "/api/settings": settings,
    "/api/remote-connections": [],
    "/api/ssh-keys": { directory: "/ssh-keys", files: [], encrypted: [] },
    "/api/logs": { logs: [], has_more: false },
    "/api/login": { token: "test-token" },
    "/api/setup/status": { state: "complete" },
    ...overrides,
  };
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(requestPath(input), "http://localhost");
    const method = init?.method ?? "GET";
    // A certificate page asks for its hooks; most tests don't care, so the answer is "none".
    const noHooks = /^\/api\/certificates\/[0-9a-f-]+\/hooks$/.test(url.pathname) ? [] : undefined;
    const result = handlers[`${method} ${url.pathname}`] ?? handlers[url.pathname] ?? noHooks;
    if (result instanceof Error) return Promise.reject(result);
    if (typeof result === "function") return Promise.resolve((result as () => unknown)());
    if (
      result &&
      typeof result === "object" &&
      "ok" in result &&
      "status" in result &&
      "json" in result
    ) {
      return Promise.resolve(result);
    }
    return Promise.resolve(response(result));
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, handlers };
}

export async function mountApp(token?: string, path = "/certificates") {
  if (token) sessionStorage.setItem("letsrenew-token", token);
  const router = createAppRouter(createMemoryHistory());
  await router.push(path);
  await router.isReady();
  const wrapper = mount(App, { attachTo: document.body, global: { plugins: [router] } });
  await flushPromises();
  return Object.assign(wrapper, { router });
}

export type Wrapper = Awaited<ReturnType<typeof mountApp>>;

export async function login(wrapper: Wrapper) {
  await wrapper.get('input[autocomplete="username"]').setValue("admin");
  await wrapper.get('input[type="password"]').setValue("correct");
  await wrapper.get("form").trigger("submit");
  await flushPromises();
}

/** The control that the label starting with this text belongs to. */
export function field(wrapper: Wrapper, label: string) {
  const match = wrapper.findAll("label").find((candidate) => candidate.text().startsWith(label));
  return wrapper.get(`[id="${match?.attributes("for")}"]`);
}

export const buttonWithText = (wrapper: Wrapper, text: string) =>
  wrapper.findAll("button").find((button) => button.text() === text);

export async function go(wrapper: Wrapper, path: string) {
  await wrapper.router.push(path);
  await flushPromises();
}

/** Moves a wizard to its next step by submitting its form, as Next or Enter does. */
export async function nextStep(wrapper: Wrapper) {
  await wrapper.findAll("form")[0].trigger("submit");
  await flushPromises();
}

export async function chooseInDialog(text: string) {
  const button = [
    ...document.body.querySelectorAll<HTMLButtonElement>('[role="alertdialog"] button'),
  ].find((candidate) => candidate.textContent?.trim() === text);
  button?.click();
  await flushPromises();
}

export function bodyOf(fetchMock: ReturnType<typeof installFetch>["fetchMock"], path: string) {
  const calls = fetchMock.mock.calls;
  for (let index = calls.length - 1; index >= 0; index--) {
    const call = calls[index];
    if (requestPath(call[0]) === path && call[1]?.body) {
      if (typeof call[1].body !== "string") {
        throw new TypeError(`Request body for ${path} was not a string`);
      }
      return JSON.parse(call[1].body);
    }
  }
  throw new Error(`No request body found for ${path}`);
}

/** The open dialog, and what is in it. A dialog is drawn outside the page, so it is found in the document. */
export const dialog = () => document.body.querySelector<HTMLElement>('[role="dialog"]');
export const dialogButton = (text: string) =>
  [...(dialog()?.querySelectorAll<HTMLButtonElement>("button") ?? [])].find(
    (button) => button.textContent?.trim() === text,
  );
export const dialogField = (label: string) => {
  const match = [...(dialog()?.querySelectorAll("label") ?? [])].find((item) =>
    item.textContent?.trim().startsWith(label),
  );
  return dialog()?.querySelector<HTMLInputElement>(`[id="${match?.getAttribute("for")}"]`);
};

export async function fillDialogField(label: string, value: string) {
  const control = dialogField(label);
  if (!control) throw new Error(`No field ${label}`);
  control.value = value;
  control.dispatchEvent(
    new Event(control.tagName === "SELECT" ? "change" : "input", { bubbles: true }),
  );
  await flushPromises();
}

export async function pressDialogButton(text: string) {
  dialogButton(text)?.click();
  await flushPromises();
}

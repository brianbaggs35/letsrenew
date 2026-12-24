import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "./fixtures";
import type {
  CatalogItem,
  Certificate,
  DeployHook,
  DiscoveryResult,
  LogEntry,
  Provider,
  RemoteConnection,
  RenewalAutomation,
  RenewResult,
  Settings,
} from "../src/lib/types";

const password = process.env.E2E_PASSWORD ?? "e2e-test-password";

/** Certificates and automations are named by UUID; the specs name them by a small number. */
const uuid = (number: number) => `00000000-0000-4000-8000-${String(number).padStart(12, "0")}`;

function certificate(
  number: number,
  name: string,
  overrides: Partial<Certificate> = {},
): Certificate {
  return {
    id: uuid(number),
    name,
    domains: [name],
    cert_path: `/certificates/${name}/fullchain.pem`,
    key_path: `/certificates/${name}/privkey.pem`,
    provider_id: 1,
    created_at: "2026-09-01T00:00:00Z",
    issued_at: "2026-09-01T00:00:00Z",
    expires_at: "2026-12-30T00:00:00Z",
    issuer: "Let's Encrypt",
    days_left: 27,
    expired: false,
    available: true,
    managed: true,
    deploy_path: "/deploy",
    serves_app: false,
    location: "local",
    remote_connection_id: null,
    remote_connection_name: null,
    remote_deploy_path: null,
    ...overrides,
  };
}

const provider: Provider = {
  id: 1,
  name: "IONOS",
  plugin: "ionos",
  package: "certbot-dns-ionos",
  enabled: true,
  has_credentials: true,
  configured_fields: ["dns_ionos_prefix", "dns_ionos_secret"],
  values: {},
  options: {},
};

const catalog: CatalogItem[] = [
  {
    name: "IONOS",
    plugin: "ionos",
    package: "certbot-dns-ionos",
    fields: [
      { key: "dns_ionos_prefix", label: "API key prefix", secret: true, optional: false },
      { key: "dns_ionos_secret", label: "API key secret", secret: true, optional: false },
    ],
  },
];

const settings: Settings = {
  acme_email: "admin@example.com",
  acme_staging: false,
  renew_before_days: 14,
  remote_certificate_directory: "/etc/letsencrypt/live",
  allow_remote_commands: false,
  hook_timeout_seconds: 30,
};

function remoteConnection(overrides: Partial<RemoteConnection> = {}): RemoteConnection {
  return {
    id: 7,
    name: "Web 1",
    host: "web1.example.com",
    port: 22,
    username: "deploy",
    auth_method: "key",
    key_path: null,
    has_password: false,
    has_private_key: true,
    has_passphrase: false,
    host_key_type: null,
    host_key_fingerprint: "SHA256:trusted-host-key",
    ...overrides,
  };
}

type MockOptions = {
  certificates?: Certificate[];
  automations?: RenewalAutomation[];
  providers?: Provider[];
  catalog?: CatalogItem[];
  settings?: Settings;
  remoteConnections?: RemoteConnection[];
  renewResults?: RenewResult[];
  hooks?: DeployHook[];
  logs?: LogEntry[];
  keyFiles?: string[];
  discovery?: DiscoveryResult;
  renewDelayMs?: number;
  issueDelayMs?: number;
  remoteTestDelayMs?: number;
  failFirstLogin?: boolean;
  failFirstProviderSave?: boolean;
  failFirstDestinationSave?: boolean;
  settingsSaveDelayMs?: number;
};

type ApiRequest = { method: string; path: string; body: string | null };

async function mockApi(page: Page, options: MockOptions = {}) {
  let certificates = (options.certificates ?? []).map((item) => ({
    ...item,
    automation_id: item.managed ? (item.automation_id ?? item.id) : null,
    automation_enabled: item.managed ? (item.automation_enabled ?? true) : false,
  }));
  let automations =
    options.automations ??
    certificates
      .filter((item) => item.managed)
      .map((item) => ({
        id: item.automation_id ?? item.id,
        certificate_id: item.id,
        enabled: item.automation_enabled ?? true,
        created_at: item.created_at,
        certificate: item,
      }));
  const providers = options.providers ?? [];
  const providerCatalog = options.catalog ?? catalog;
  let remoteConnections = options.remoteConnections ?? [];
  let workspaceSettings = options.settings ?? settings;
  let hooks = options.hooks ?? [];
  const requests: ApiRequest[] = [];
  let loginAttempts = 0;
  let providerSaveAttempts = 0;
  let installedPlugins: Record<string, string> = {};
  let destinationSaveAttempts = 0;

  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const body = request.postData();
    requests.push({ method, path, body });

    if (path === "/api/login") {
      if (options.failFirstLogin && loginAttempts === 0) {
        loginAttempts += 1;
        await route.fulfill({
          status: 401,
          contentType: "application/json",
          body: "not-json",
        });
      } else {
        loginAttempts += 1;
        await route.fulfill({ json: { token: "playwright-test-token" } });
      }
    } else if (method === "GET" && path === "/api/certificates") {
      await route.fulfill({ json: certificates });
    } else if (method === "GET" && path === "/api/automations") {
      await route.fulfill({ json: automations });
    } else if (method === "POST" && path === "/api/automations") {
      const input = JSON.parse(body ?? "{}") as Partial<Certificate> & {
        name: string;
        domains: string[];
      };
      const number = certificates.length + 1;
      const id = uuid(number);
      const created = certificate(number, input.name, {
        domains: input.domains,
        provider_id: input.provider_id ?? 1,
        deploy_path: input.deploy_path ?? null,
        managed: true,
        automation_id: id,
        automation_enabled: true,
      });
      certificates = [...certificates, created];
      const automation: RenewalAutomation = {
        id,
        certificate_id: id,
        enabled: true,
        created_at: created.created_at,
        certificate: created,
      };
      automations = [...automations, automation];
      await route.fulfill({ status: 201, json: automation });
    } else if (method === "POST" && /^\/api\/certificates\/[0-9a-f-]+\/automation$/.test(path)) {
      const certificateId = path.split("/")[3];
      const automation = automations.find((item) => item.certificate_id === certificateId);
      if (automation) {
        automation.enabled = true;
        automation.certificate.automation_enabled = true;
      } else {
        const tracked = certificates.find((item) => item.id === certificateId);
        if (tracked) {
          const created: RenewalAutomation = {
            id: uuid(200 + automations.length + 1),
            certificate_id: certificateId,
            enabled: true,
            created_at: tracked.created_at,
            certificate: { ...tracked, automation_enabled: true },
          };
          automations = [...automations, created];
          certificates = certificates.map((item) =>
            item.id === certificateId
              ? { ...item, automation_id: created.id, automation_enabled: true }
              : item,
          );
        }
      }
      await route.fulfill({ status: 201, json: automations.at(-1) });
    } else if (method === "PUT" && /^\/api\/automations\/[0-9a-f-]+$/.test(path)) {
      const id = path.split("/").at(-1);
      const { enabled } = JSON.parse(body ?? "{}") as { enabled: boolean };
      automations = automations.map((item) =>
        item.id === id
          ? {
              ...item,
              enabled,
              certificate: { ...item.certificate, automation_enabled: enabled },
            }
          : item,
      );
      certificates = certificates.map((item) =>
        item.automation_id === id ? { ...item, automation_enabled: enabled } : item,
      );
      await route.fulfill({ json: automations.find((item) => item.id === id) });
    } else if (method === "DELETE" && /^\/api\/automations\/[0-9a-f-]+$/.test(path)) {
      const id = path.split("/").at(-1);
      automations = automations.filter((item) => item.id !== id);
      certificates = certificates.map((item) =>
        item.automation_id === id
          ? { ...item, automation_id: null, automation_enabled: false }
          : item,
      );
      await route.fulfill({ json: { status: "deleted" } });
    } else if (method === "GET" && path === "/api/providers/plugins") {
      await route.fulfill({ json: { installed: installedPlugins } });
    } else if (method === "POST" && path === "/api/providers/plugins") {
      const { package: name } = JSON.parse(body ?? "{}") as { package: string };
      installedPlugins = { ...installedPlugins, [name]: "1.0.0" };
      await route.fulfill({ json: { package: name, version: "1.0.0" } });
    } else if (method === "GET" && path === "/api/providers") {
      await route.fulfill({ json: providers });
    } else if (method === "GET" && path === "/api/providers/catalog") {
      await route.fulfill({ json: providerCatalog });
    } else if (method === "GET" && path === "/api/logs") {
      const query = new URL(request.url()).searchParams;
      const shown = (options.logs ?? []).filter(
        (entry) =>
          (!query.get("certificate") || entry.certificate === query.get("certificate")) &&
          (!query.get("level") || entry.level === query.get("level")),
      );
      await route.fulfill({ json: { logs: shown, has_more: false } });
    } else if (method === "GET" && path.startsWith("/api/logs/")) {
      const found = (options.logs ?? []).find((entry) => path === `/api/logs/${entry.id}`);
      await (found
        ? route.fulfill({ json: found })
        : route.fulfill({ status: 404, json: { detail: "Log entry not found" } }));
    } else if (method === "GET" && path === "/api/settings") {
      await route.fulfill({ json: workspaceSettings });
    } else if (method === "GET" && path === "/api/remote-connections") {
      await route.fulfill({ json: remoteConnections });
    } else if (method === "POST" && path === "/api/certificates/inspect") {
      await route.fulfill({
        json: {
          name: "test.example",
          domains: ["test.example", "www.test.example"],
          issued_at: "2026-09-01T00:00:00Z",
          expires_at: "2026-12-30T00:00:00Z",
          issuer: "Let's Encrypt",
        },
      });
    } else if (method === "GET" && path.startsWith("/api/progress/")) {
      await route.fulfill({
        json: {
          certificate: "issue.example",
          stage: "certbot",
          completed: 0,
          lines: [
            "Requesting a certificate for issue.example and www.issue.example",
            "Waiting 60 seconds for DNS changes to propagate",
          ],
        },
      });
    } else if (method === "POST" && path === "/api/certificates/issue") {
      if (options.issueDelayMs) {
        await new Promise((resolve) => setTimeout(resolve, options.issueDelayMs));
      }
      await route.fulfill({ status: 202, json: { status: "issued" } });
    } else if (method === "POST" && path === "/api/certificates/renew-many") {
      if (options.renewDelayMs) {
        await new Promise((resolve) => setTimeout(resolve, options.renewDelayMs));
      }
      await route.fulfill({ json: { results: options.renewResults ?? [] } });
    } else if (method === "PUT" && /^\/api\/certificates\/[0-9a-f-]+\/destination$/.test(path)) {
      if (options.failFirstDestinationSave && destinationSaveAttempts === 0) {
        destinationSaveAttempts += 1;
        await route.fulfill({
          status: 500,
          json: { detail: "Copy destination could not be saved." },
        });
        return;
      }
      destinationSaveAttempts += 1;
      const id = path.split("/")[3];
      const destination = JSON.parse(body ?? "{}") as Partial<Certificate>;
      certificates = certificates.map((item) =>
        item.id === id ? { ...item, ...destination } : item,
      );
      await route.fulfill({ json: {} });
    } else if (method === "PUT" && path === "/api/settings") {
      if (options.settingsSaveDelayMs) {
        await new Promise((resolve) => setTimeout(resolve, options.settingsSaveDelayMs));
      }
      workspaceSettings = JSON.parse(body ?? "{}") as Settings;
      await route.fulfill({ json: {} });
    } else if (method === "GET" && /^\/api\/certificates\/[0-9a-f-]+\/hooks$/.test(path)) {
      await route.fulfill({ json: hooks });
    } else if (method === "POST" && /^\/api\/certificates\/[0-9a-f-]+\/hooks$/.test(path)) {
      const input = JSON.parse(body ?? "{}") as Partial<DeployHook>;
      const created = {
        ...input,
        id: Math.max(0, ...hooks.map((item) => item.id)) + 1,
        certificate_id: path.split("/")[3],
        remote_connection_name: input.remote_connection_id ? "Web 1" : null,
        created_at: "2026-12-01T00:00:00Z",
        last_run_at: null,
        last_status: null,
        last_detail: null,
        other_certificates: 0,
      } as DeployHook;
      hooks = [...hooks, created];
      await route.fulfill({ status: 201, json: created });
    } else if (method === "GET" && path === "/api/hooks") {
      await route.fulfill({
        json: hooks.map((item) => ({
          ...item,
          certificates: item.certificate_id
            ? [{ id: item.certificate_id, name: "test.example" }]
            : [],
        })),
      });
    } else if (method === "POST" && path === "/api/hooks") {
      const input = JSON.parse(body ?? "{}") as Partial<DeployHook>;
      const created = {
        ...input,
        id: Math.max(0, ...hooks.map((item) => item.id)) + 1,
        certificate_id: "",
        remote_connection_name: null,
        created_at: "2026-12-01T00:00:00Z",
        certificates: [],
      } as unknown as DeployHook;
      hooks = [...hooks, created];
      await route.fulfill({ status: 201, json: created });
    } else if (method === "PUT" && /^\/api\/hooks\/\d+\/certificates$/.test(path)) {
      const id = Number(path.split("/")[3]);
      const ids = (JSON.parse(body ?? "{}") as { certificate_ids: string[] }).certificate_ids;
      hooks = hooks.map((item) =>
        item.id === id ? { ...item, certificate_id: ids[0] ?? "" } : item,
      );
      await route.fulfill({ json: { id, certificates: [] } });
    } else if (
      method === "POST" &&
      /^\/api\/certificates\/[0-9a-f-]+\/hooks\/\d+\/run$/.test(path)
    ) {
      const id = Number(path.split("/")[5]);
      const detail = "Linked 2 files in /etc/letsencrypt/live/test.example";
      hooks = hooks.map((item) =>
        item.id === id
          ? { ...item, last_status: "ok", last_run_at: "2026-12-02T00:00:00Z", last_detail: detail }
          : item,
      );
      await route.fulfill({ json: { id, name: "hook", status: "ok", detail } });
    } else if (
      method === "DELETE" &&
      /^\/api\/(certificates\/[0-9a-f-]+\/)?hooks\/\d+$/.test(path)
    ) {
      const id = Number(path.split("/").at(-1));
      hooks = hooks.filter((item) => item.id !== id);
      await route.fulfill({ json: { status: "deleted" } });
    } else if (method === "POST" && path === "/api/certificates/discover") {
      await route.fulfill({
        json: options.discovery ?? {
          path: "/certificates",
          certificates: [],
          unchecked_directories: 0,
        },
      });
    } else if (method === "POST" && path === "/api/certificates/import-many") {
      const input = JSON.parse(body ?? "{}") as { certificates: { name: string }[] };
      await route.fulfill({
        json: {
          results: input.certificates.map((item) => ({
            name: item.name,
            status: "imported",
            detail: "",
          })),
        },
      });
    } else if (method === "PUT" && /^\/api\/providers\/\d+$/.test(path)) {
      await route.fulfill({ json: { status: "updated" } });
    } else if (method === "POST" && path === "/api/providers") {
      if (options.failFirstProviderSave && providerSaveAttempts === 0) {
        providerSaveAttempts += 1;
        await route.fulfill({
          status: 500,
          json: { detail: "DNS provider could not be saved." },
        });
        return;
      }
      providerSaveAttempts += 1;
      await route.fulfill({ json: {} });
    } else if (method === "DELETE" && /^\/api\/certificates\/[0-9a-f-]+$/.test(path)) {
      const id = path.split("/").at(-1);
      certificates = certificates.filter((item) => item.id !== id);
      await route.fulfill({ json: {} });
    } else if (method === "GET" && path === "/api/ssh-keys") {
      await route.fulfill({
        json: { directory: "/ssh-keys", files: options.keyFiles ?? [], encrypted: [] },
      });
    } else if (method === "POST" && path === "/api/remote-connections") {
      const created = JSON.parse(body ?? "{}") as RemoteConnection;
      remoteConnections = [...remoteConnections, remoteConnection({ ...created, id: 21 })];
      await route.fulfill({ json: { id: 21 } });
    } else if (method === "PUT" && /^\/api\/remote-connections\/\d+$/.test(path)) {
      const id = Number(path.split("/").at(-1));
      const update = JSON.parse(body ?? "{}") as Pick<
        RemoteConnection,
        "name" | "host" | "port" | "username" | "auth_method" | "key_path"
      >;
      remoteConnections = remoteConnections.map((item) =>
        item.id === id ? { ...item, ...update } : item,
      );
      await route.fulfill({ json: {} });
    } else if (method === "POST" && /^\/api\/remote-connections\/\d+\/test$/.test(path)) {
      if (options.remoteTestDelayMs) {
        await new Promise((resolve) => setTimeout(resolve, options.remoteTestDelayMs));
      }
      const id = Number(path.split("/")[3]);
      const { trust_fingerprint: fingerprint } = JSON.parse(body ?? "{}") as {
        trust_fingerprint: string | null;
      };
      if (fingerprint) {
        remoteConnections = remoteConnections.map((item) =>
          item.id === id
            ? {
                ...item,
                host_key_type: "ssh-ed25519",
                host_key_fingerprint: fingerprint,
              }
            : item,
        );
        await route.fulfill({ json: { status: "ok" } });
      } else {
        await route.fulfill({
          json: {
            status: "untrusted_host_key",
            key_type: "ssh-ed25519",
            fingerprint: "SHA256:new-host-key",
          },
        });
      }
    } else if (method === "DELETE" && /^\/api\/remote-connections\/\d+\/host-key$/.test(path)) {
      const id = Number(path.split("/")[3]);
      remoteConnections = remoteConnections.map((item) =>
        item.id === id ? { ...item, host_key_type: null, host_key_fingerprint: null } : item,
      );
      await route.fulfill({ json: {} });
    } else {
      await route.fulfill({ json: {} });
    }
  });

  return requests;
}

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Admin password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your certificates at a glance." })).toBeVisible();
}

/** Closes the progress window that stays up after issuing or renewing. */
async function closeProgress(page: Page) {
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
}

test("issue a managed certificate through the full wizard", async ({ page }) => {
  const requests = await mockApi(page, { providers: [provider] });
  await signIn(page);
  await page.goto("/#/certificates/new");

  await page.getByRole("button", { name: "Next", exact: true }).click();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Enter the certificate name, such as example.com.")).toBeVisible();
  await page.getByLabel("Certificate name").fill("issue.example");
  await page.getByLabel("Domains").fill("issue.example, www.issue.example");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(
    page.getByText("Choose an enabled DNS provider to verify the domains."),
  ).toBeVisible();
  await page.getByLabel("DNS provider").selectOption("1");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("admin@example.com")).toBeVisible();
  await page.getByRole("button", { name: "Issue certificate" }).click();

  await expect(page).toHaveURL(/#\/certificates$/);
  await expect(page.getByText("Certificate issued and deployed.").first()).toBeVisible();
  const issueRequest = requests.find((request) => request.path === "/api/certificates/issue");
  expect(issueRequest?.method).toBe("POST");
  expect(JSON.parse(issueRequest?.body ?? "{}")).toMatchObject({
    name: "issue.example",
    domains: ["issue.example", "www.issue.example"],
    provider_id: 1,
    location: "local",
    deploy_path: "/deploy",
  });
});

test("create and manage an automation, then set it up from its certificate", async ({ page }) => {
  const requests = await mockApi(page, { providers: [provider] });
  await signIn(page);
  await page.goto("/#/automations/new");

  const wizard = page.locator("form").first();
  await wizard.getByRole("button", { name: "Next", exact: true }).click();
  await wizard.getByRole("button", { name: "Next", exact: true }).click();
  await wizard.getByLabel("Certificate name").fill("automation.example");
  await wizard.getByLabel("Domains").fill("automation.example");
  await wizard.getByRole("button", { name: "Next", exact: true }).click();
  await wizard.getByLabel("DNS provider").selectOption("1");
  await wizard.getByRole("button", { name: "Next", exact: true }).click();
  await wizard.getByRole("button", { name: "Create automation" }).click();

  await expect(page).toHaveURL(/#\/automations$/);
  await closeProgress(page);
  await expect(page.getByText("Renewal automation created and certificate issued.")).toBeVisible();
  const row = page.getByRole("row").filter({ hasText: "automation.example" });
  await expect(row.getByText("Active")).toBeVisible();
  await row.getByRole("button", { name: "Pause automation.example" }).click();
  await expect(row.getByText("Paused", { exact: true })).toBeVisible();
  await row.getByRole("button", { name: "Resume automation.example" }).click();
  await expect(row.getByText("Active")).toBeVisible();

  await row.getByRole("button", { name: "Remove automation for automation.example" }).click();
  const removeDialog = page.getByRole("alertdialog");
  await expect(removeDialog).toContainText("certificate and its files will remain tracked");
  await removeDialog.getByRole("button", { name: "Remove automation" }).click();
  await expect(page.getByText("No renewal automations yet.")).toBeVisible();

  await page.goto(`/#/certificates/${uuid(1)}`);
  await page.getByRole("button", { name: "Set up renewal automation" }).click();
  await expect(page.getByText("Renewal automation enabled.").first()).toBeVisible();
  await page.goto("/#/automations");
  await expect(page.getByRole("row").filter({ hasText: "automation.example" })).toContainText(
    "Active",
  );

  expect(
    requests
      .filter((request) => request.path === "/api/automations")
      .map((request) => request.method),
  ).toContain("POST");
  expect(
    requests
      .filter((request) => request.path === `/api/automations/${uuid(1)}`)
      .map((request) => request.method),
  ).toEqual(["PUT", "PUT", "DELETE"]);
  expect(
    requests.some(
      (request) =>
        request.path === `/api/certificates/${uuid(1)}/automation` && request.method === "POST",
    ),
  ).toBe(true);
});

test("configure a remote post-renew copy from the Automations page", async ({ page }) => {
  const requests = await mockApi(page, {
    certificates: [certificate(7, "remote-copy.example")],
    remoteConnections: [remoteConnection()],
  });
  await signIn(page);
  await page.goto("/#/automations");

  await page.getByRole("button", { name: "Configure workflow for remote-copy.example" }).click();
  await page.getByLabel("Certificate type").selectOption("remote");
  await page.getByLabel("Remote connection").selectOption("7");
  await page.getByLabel("Directory on the remote machine").fill("/etc/ssl/remote-copy");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("/etc/ssl/remote-copy")).toBeVisible();
  await page.getByRole("button", { name: "Save and copy" }).click();
  await expect(
    page.getByText("Copy destination saved and the certificate copied there."),
  ).toBeVisible();

  const request = requests.find(
    (item) => item.path === `/api/certificates/${uuid(7)}/destination` && item.method === "PUT",
  );
  expect(JSON.parse(request?.body ?? "{}")).toEqual({
    location: "remote",
    deploy_path: null,
    remote_connection_id: 7,
    remote_deploy_path: "/etc/ssl/remote-copy",
  });
});

test("issue remote and app-serving certificates with the matching destinations", async ({
  page,
}) => {
  const requests = await mockApi(page, {
    providers: [provider],
    remoteConnections: [remoteConnection()],
  });
  await signIn(page);
  const wizard = page.locator("form").first();

  await page.goto("/#/certificates/new");
  await wizard.getByLabel("Certificate type").selectOption("remote");
  await wizard.getByLabel("Remote connection").selectOption("7");
  await wizard.getByLabel("Directory on the remote machine").fill("/etc/ssl/remote.example");
  await wizard.getByRole("button", { name: "Next", exact: true }).click();
  await wizard.getByLabel("Certificate name").fill("remote.example");
  await wizard.getByLabel("Domains").fill("remote.example");
  await wizard.getByLabel("Account email").fill("ops@example.com");
  await wizard.getByRole("button", { name: "Next", exact: true }).click();
  await wizard.getByLabel("DNS provider").selectOption("1");
  await wizard.getByRole("button", { name: "Next", exact: true }).click();
  await expect(wizard.getByText("Web 1")).toBeVisible();
  await expect(wizard.getByText("/etc/ssl/remote.example")).toBeVisible();
  await wizard.getByRole("button", { name: "Issue certificate" }).click();
  await expect(page).toHaveURL(/#\/certificates$/);
  await closeProgress(page);

  await page.goto("/#/certificates/new");
  const localWizard = page.locator("form").first();
  const serveApp = localWizard.getByRole("checkbox", {
    name: "Use this certificate for Let's Renew's own HTTPS",
  });
  await serveApp.check();
  await expect(localWizard.getByLabel("Copy to directory")).toBeDisabled();
  await localWizard.getByRole("button", { name: "Next", exact: true }).click();
  await localWizard.getByLabel("Certificate name").fill("app.example");
  await localWizard.getByLabel("Domains").fill("app.example");
  await localWizard.getByRole("button", { name: "Next", exact: true }).click();
  await localWizard.getByLabel("DNS provider").selectOption("1");
  await localWizard.getByRole("button", { name: "Next", exact: true }).click();
  await expect(localWizard.getByText("Used for Let's Renew's own HTTPS")).toBeVisible();
  await localWizard.getByRole("button", { name: "Issue certificate" }).click();
  await expect(page).toHaveURL(/#\/certificates$/);

  const issued = requests.filter((request) => request.path === "/api/certificates/issue");
  expect(issued).toHaveLength(2);
  expect(JSON.parse(issued[0].body ?? "{}")).toMatchObject({
    name: "remote.example",
    email: "ops@example.com",
    location: "remote",
    deploy_path: null,
    serve_app: false,
    remote_connection_id: 7,
    remote_deploy_path: "/etc/ssl/remote.example",
  });
  expect(JSON.parse(issued[1].body ?? "{}")).toMatchObject({
    name: "app.example",
    location: "local",
    deploy_path: "/deploy",
    serve_app: true,
    remote_connection_id: null,
    remote_deploy_path: null,
  });
});

test("renew managed certificates and show each result independently", async ({ page }) => {
  const results: RenewResult[] = [
    { id: uuid(1), status: "renewed", detail: "" },
    { id: uuid(2), name: "second.example", status: "failed", detail: "DNS verification failed" },
  ];
  const requests = await mockApi(page, {
    certificates: [certificate(1, "first.example"), certificate(2, "second.example")],
    providers: [provider, { ...provider, id: 2, name: "Disabled", enabled: false }],
    renewResults: results,
    renewDelayMs: 150,
  });
  await signIn(page);
  await page.goto("/#/certificates/renew");

  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Choose at least one certificate to renew.")).toBeVisible();
  await page.getByRole("checkbox", { name: /first\.example/ }).check();
  const secondCertificate = page.getByRole("checkbox", { name: /second\.example/ });
  await secondCertificate.check();
  await secondCertificate.uncheck();
  await expect(secondCertificate).not.toBeChecked();
  await secondCertificate.check();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(
    page.getByText("Choose an enabled DNS provider to verify the certificates."),
  ).toBeVisible();
  await expect(page.getByRole("option", { name: "Disabled" })).toHaveCount(0);
  await page.getByLabel("DNS provider").selectOption("1");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("first.example, second.example")).toBeVisible();
  await page.getByRole("button", { name: "Back" }).click();
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page.getByRole("checkbox", { name: /first\.example/ })).toBeChecked();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await page.getByRole("button", { name: "Renew 2 certificates" }).click();
  await expect(page.getByRole("dialog")).toContainText("Renewing 2 certificates");
  await closeProgress(page);
  await expect(page.getByRole("region", { name: "Renewal results" })).toContainText("Renewed");
  await expect(page.getByRole("region", { name: "Renewal results" })).toContainText(
    "Failed: DNS verification failed",
  );
  await expect(
    requests.find((request) => request.path === "/api/certificates/renew-many")?.body,
  ).toContain(`"certificate_ids":["${uuid(1)}","${uuid(2)}"]`);
  await expect(
    requests.find((request) => request.path === "/api/certificates/renew-many")?.body,
  ).toContain('"provider_id":1');

  await page.getByRole("button", { name: "Renew more" }).click();
  await expect(page.getByText("Step 1 of 3: Certificates")).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /first\.example/ })).not.toBeChecked();
});

test("change a managed certificate's local and remote copy destination", async ({ page }) => {
  const requests = await mockApi(page, {
    certificates: [certificate(1, "copy.example", { deploy_path: "/srv/certificates" })],
    providers: [provider],
    remoteConnections: [remoteConnection()],
    failFirstDestinationSave: true,
  });
  await signIn(page);
  await page.goto(`/#/certificates/${uuid(1)}`);

  await page.getByRole("button", { name: "Change copy destination" }).click();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.locator("form").getByText("/srv/certificates")).toBeVisible();
  await page.getByRole("button", { name: "Back" }).click();

  await page.getByLabel("Certificate type").selectOption("remote");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(
    page.getByText("Choose a remote connection and a directory on that machine."),
  ).toBeVisible();
  await page.getByLabel("Remote connection").selectOption("7");
  await page.getByLabel("Directory on the remote machine").fill("/etc/ssl/copy.example");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Web 1")).toBeVisible();
  await expect(page.getByText("/etc/ssl/copy.example")).toBeVisible();
  await page.getByRole("button", { name: "Save and copy" }).click();

  await expect(page.getByText("Copy destination could not be saved.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save and copy" })).toBeEnabled();
  await page.getByRole("button", { name: "Save and copy" }).click();
  await expect(
    page.getByText("Copy destination saved and the certificate copied there."),
  ).toBeVisible();
  const request = requests.find((item) => item.path === `/api/certificates/${uuid(1)}/destination`);
  expect(request?.method).toBe("PUT");
  expect(JSON.parse(request?.body ?? "{}")).toEqual({
    location: "remote",
    deploy_path: null,
    remote_connection_id: 7,
    remote_deploy_path: "/etc/ssl/copy.example",
  });
});

test("edit a remote password connection and verify its host key before trusting it", async ({
  page,
}) => {
  const connection = remoteConnection({
    auth_method: "password",
    has_password: true,
    has_private_key: false,
    host_key_fingerprint: null,
    host_key_type: null,
  });
  const requests = await mockApi(page, {
    remoteConnections: [connection],
    remoteTestDelayMs: 150,
  });
  await signIn(page);
  await page.goto("/#/settings/remote-connections");

  await page.getByRole("button", { name: "Edit Web 1" }).click();
  await expect(page.getByRole("heading", { name: "Edit Web 1" })).toBeVisible();
  await expect(page.getByLabel("Password")).toBeVisible();
  await expect(page.getByText("Saved. Leave empty to keep it.")).toBeVisible();
  await page.getByLabel("Host").fill("web2.example.com");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(
    page.getByText("Remote connection saved. Its secrets are encrypted in the database."),
  ).toBeVisible();

  const row = page.locator("article").filter({ hasText: "Web 1" });
  await row.getByRole("button", { name: "Test connection" }).click();
  await expect(row.getByRole("button", { name: "Testing…" })).toBeVisible();
  const trustDialog = page.getByRole("alertdialog");
  await expect(trustDialog).toContainText("Trust the host key of Web 1?");
  await expect(trustDialog).toContainText("SHA256:new-host-key");
  await trustDialog.getByRole("button", { name: "Trust and connect" }).click();
  await expect(page.getByText("Host key trusted")).toBeVisible();
  await expect(
    page.getByText("Connected: the login and SFTP both work, and the host key is trusted."),
  ).toBeVisible();

  await page.getByRole("button", { name: "Forget the host key of Web 1" }).click();
  await expect(
    page.getByText("Host key forgotten. Test the connection to trust it again."),
  ).toBeVisible();
  const testRequests = requests.filter(
    (request) => request.path === "/api/remote-connections/7/test",
  );
  expect(testRequests).toHaveLength(2);
  expect(testRequests[0].body).toContain('"trust_fingerprint":null');
  expect(testRequests[1].body).toContain('"trust_fingerprint":"SHA256:new-host-key"');
  expect(requests.some((request) => request.path === "/api/remote-connections/7/host-key")).toBe(
    true,
  );
});

test("import existing local and trusted remote certificates for monitoring", async ({ page }) => {
  const requests = await mockApi(page, { remoteConnections: [remoteConnection()] });
  await signIn(page);
  await page.goto("/#/certificates/new");

  const importForm = page.locator("form").filter({ has: page.getByLabel("Label") });
  await page.getByLabel("Label").fill("local-watch");
  await page.getByLabel("Certificate file path").fill("/etc/ssl/local/fullchain.pem");
  await page.getByLabel("Private key file path").fill("/etc/ssl/local/privkey.pem");
  await page.getByRole("button", { name: "Add certificate", exact: true }).click();
  await expect(page).toHaveURL(/#\/certificates$/);

  await page.goto("/#/certificates/new");
  await page.getByLabel("Label").fill("remote-watch");
  await importForm.getByLabel("Certificate type").selectOption("remote");
  await page.getByLabel("Remote connection").selectOption("7");
  await page
    .getByLabel("Certificate path on the remote machine")
    .fill("/etc/ssl/remote/fullchain.pem");
  await page.getByRole("button", { name: "Add certificate", exact: true }).click();
  await expect(page).toHaveURL(/#\/certificates$/);

  const imports = requests.filter((request) => request.path === "/api/certificates/import");
  expect(imports).toHaveLength(2);
  expect(JSON.parse(imports[0].body ?? "{}")).toMatchObject({
    name: "local-watch",
    location: "local",
    cert_path: "/etc/ssl/local/fullchain.pem",
    key_path: "/etc/ssl/local/privkey.pem",
    remote_connection_id: null,
  });
  expect(JSON.parse(imports[1].body ?? "{}")).toMatchObject({
    name: "remote-watch",
    location: "remote",
    cert_path: "/etc/ssl/remote/fullchain.pem",
    key_path: null,
    remote_connection_id: 7,
  });
});

test("an added certificate is only watched, and renewal is set up from its page", async ({
  page,
}) => {
  const watched = certificate(1, "test.example", {
    managed: false,
    domains: [],
    cert_path: "/certificates/live/test/fullchain.pem",
    key_path: "/certificates/live/test/privkey.pem",
  });
  const requests = await mockApi(page, { providers: [provider], certificates: [watched] });
  await signIn(page);

  // Adding an existing certificate neither inspects nor issues anything.
  await page.goto("/#/certificates/new");
  const existingForm = page.locator("form").nth(1);
  await existingForm.getByLabel("Label").fill("test.example");
  await existingForm
    .getByLabel("Certificate file path")
    .fill("/certificates/live/test/fullchain.pem");
  await existingForm
    .getByLabel("Private key file path")
    .fill("/certificates/live/test/privkey.pem");
  await expect(existingForm.getByRole("button", { name: "Set up automatic renewal" })).toHaveCount(
    0,
  );
  await existingForm.getByRole("button", { name: "Add certificate", exact: true }).click();
  await expect(page).toHaveURL(/#\/certificates$/);
  expect(requests.map((request) => request.path)).not.toContain("/api/certificates/inspect");
  expect(requests.map((request) => request.path)).not.toContain("/api/certificates/issue");

  // Afterwards, on its page, renewal can be set up and the key it was added with is shown.
  await page.goto(`/#/certificates/${watched.id}`);
  await page.getByRole("link", { name: "Set up automatic renewal" }).click();
  const adoptionForm = page.locator("form").first();
  await expect(adoptionForm.getByLabel("Existing certificate file")).toHaveValue(
    "/certificates/live/test/fullchain.pem",
  );
  await expect(adoptionForm.getByLabel("Existing private key file")).toHaveValue(
    "/certificates/live/test/privkey.pem",
  );
  await adoptionForm.getByLabel("Copy to directory").fill("/deploy/test.example");
  await adoptionForm.getByRole("button", { name: "Next", exact: true }).click();
  await expect(adoptionForm.getByLabel("Certificate name")).toHaveValue("test.example");
  await expect(adoptionForm.getByLabel("Domains")).toHaveValue("test.example\nwww.test.example");
  await adoptionForm.getByRole("button", { name: "Next", exact: true }).click();
  await adoptionForm.getByRole("button", { name: "Next", exact: true }).click();
  await adoptionForm.getByLabel("DNS provider").selectOption("1");
  await adoptionForm.getByRole("button", { name: "Next", exact: true }).click();
  await expect(
    adoptionForm.getByText(
      "LetsRenew will obtain a new certificate and keep renewing it automatically.",
    ),
  ).toBeVisible();
  await adoptionForm.getByRole("button", { name: "Issue and set up renewal" }).click();

  await expect(page).toHaveURL(/#\/certificates$/);
  const inspection = requests.find((request) => request.path === "/api/certificates/inspect");
  expect(JSON.parse(inspection?.body ?? "{}")).toMatchObject({
    cert_path: "/certificates/live/test/fullchain.pem",
    location: "local",
  });
  const issue = requests.find((request) => request.path === "/api/certificates/issue");
  expect(JSON.parse(issue?.body ?? "{}")).toMatchObject({
    name: "test.example",
    domains: ["test.example", "www.test.example"],
    provider_id: 1,
    location: "local",
    deploy_path: "/deploy/test.example",
  });
});

test("renewal can be set up without issuing a new certificate", async ({ page }) => {
  const watched = certificate(1, "test.example", {
    managed: false,
    domains: [],
    cert_path: "/certificates/live/test/fullchain.pem",
    key_path: "/certificates/live/test/privkey.pem",
  });
  const requests = await mockApi(page, { providers: [provider], certificates: [watched] });
  await signIn(page);

  await page.goto(`/#/certificates/${watched.id}`);
  await page.getByRole("link", { name: "Set up automatic renewal" }).click();
  const form = page.locator("form").first();
  for (let step = 0; step < 2; step++) {
    await form.getByRole("button", { name: "Next", exact: true }).click();
  }
  await form.getByLabel("DNS provider").selectOption("1");
  await form.getByRole("button", { name: "Next", exact: true }).click();
  await expect(form.getByText("keeps your existing certificate")).toBeVisible();
  await form.getByRole("button", { name: "Set up automatic renewal only" }).click();

  await expect(page).toHaveURL(/#\/certificates$/);
  const paths = requests.map((request) => request.path);
  expect(paths).toContain(`/api/certificates/${watched.id}/renewal-only`);
  expect(paths).not.toContain("/api/certificates/issue");
});

test("a DNS plugin can be installed from the DNS Providers page", async ({ page }) => {
  const requests = await mockApi(page, { providers: [provider] });
  await signIn(page);
  await page.goto("/#/providers");
  const saved = page.locator("article").filter({ hasText: provider.name });
  await expect(saved.getByText("Plugin not installed")).toBeVisible();

  await saved.getByRole("button", { name: `Install plugin ${provider.package}` }).click();

  await expect(saved.getByText("Plugin installed (1.0.0)")).toBeVisible();
  const install = requests.find(
    (request) => request.path === "/api/providers/plugins" && request.method === "POST",
  );
  expect(JSON.parse(install?.body ?? "{}")).toEqual({ package: provider.package });
});

test("validate custom DNS provider JSON and retry after a save failure", async ({ page }) => {
  const requests = await mockApi(page, { failFirstProviderSave: true });
  await signIn(page);
  await page.goto("/#/providers");
  await page.getByLabel("Provider", { exact: true }).selectOption("");
  await page.getByLabel("Configuration name").fill("Custom DNS");
  await page.getByLabel("Plugin identifier").fill("certbot-dns-custom");
  await page.getByLabel("Python package").fill("certbot-dns-custom");
  await page.getByLabel("Credentials JSON").fill("{");
  await page.getByLabel("Plugin options JSON").fill("not json");
  await page.getByRole("button", { name: "Save encrypted credentials" }).click();
  await expect(page.getByText("Enter valid JSON, for example {}.")).toHaveCount(2);
  expect(
    requests.some((request) => request.path === "/api/providers" && request.method === "POST"),
  ).toBe(false);

  await page.getByLabel("Credentials JSON").fill('{"dns_custom_token":"secret"}');
  await page.getByLabel("Plugin options JSON").fill('{"propagation-seconds":"30"}');
  await page.getByRole("button", { name: "Save encrypted credentials" }).click();
  await expect(page.getByText("DNS provider could not be saved.")).toBeVisible();
  await expect(page.getByLabel("Credentials JSON")).toHaveValue('{"dns_custom_token":"secret"}');
  await expect(page.getByLabel("Plugin options JSON")).toHaveValue('{"propagation-seconds":"30"}');
  await page.getByRole("button", { name: "Save encrypted credentials" }).click();
  await expect(
    page.getByText("DNS provider saved. Credentials are encrypted in the database."),
  ).toBeVisible();
  const save = requests.find(
    (request) => request.path === "/api/providers" && request.method === "POST",
  );
  expect(JSON.parse(save?.body ?? "{}")).toMatchObject({
    name: "Custom DNS",
    plugin: "certbot-dns-custom",
    package: "certbot-dns-custom",
    credentials: { dns_custom_token: "secret" },
    options: { "propagation-seconds": "30" },
  });
});

test("edit a DNS provider's credentials without ever seeing the saved ones", async ({ page }) => {
  const requests = await mockApi(page, { providers: [provider] });
  await signIn(page);
  await page.goto("/#/providers");
  await expect(page.getByLabel("API key prefix")).toHaveAttribute("type", "password");
  await expect(page.getByLabel("API key secret")).toHaveAttribute("type", "password");

  await page.getByRole("button", { name: "Edit IONOS" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Edit IONOS" })).toBeVisible();
  await expect(dialog.getByLabel("API key prefix")).toHaveAttribute("type", "password");
  await expect(dialog.getByLabel("API key prefix")).toHaveValue("");
  await expect(dialog.getByLabel("API key secret")).toHaveValue("");
  await expect(dialog.getByText("Saved. Leave empty to keep it.")).toHaveCount(2);
  const results = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
  expect(results.violations).toEqual([]);

  await dialog.getByLabel("API key secret").fill("replacement-secret");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(
    page.getByText("DNS provider updated. Credentials are encrypted in the database."),
  ).toBeVisible();
  await expect(dialog).toBeHidden();
  const saved = requests.find((item) => item.method === "PUT" && item.path === "/api/providers/1");
  expect(JSON.parse(saved?.body ?? "{}")).toEqual({
    name: "IONOS",
    credentials: { dns_ionos_secret: "replacement-secret" },
    options: {},
  });
});

for (const scheme of ["light", "dark"] as const) {
  test(`the DNS provider editor fits a phone in the ${scheme} theme`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width: 320, height: 640 });
    await mockApi(page, { providers: [provider] });
    await signIn(page);
    await page.goto("/#/providers");
    await page.getByRole("button", { name: "Edit IONOS" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    const box = await dialog.boundingBox();
    expect(box?.x).toBeGreaterThanOrEqual(0);
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(320);
    await dialog.getByRole("button", { name: "Save changes" }).scrollIntoViewIfNeeded();
    await expect(dialog.getByRole("button", { name: "Save changes" })).toBeInViewport();
    const results = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(results.violations).toEqual([]);
  });
}

test("sign-in errors recover and signing out clears the session", async ({ page }) => {
  await mockApi(page, { failFirstLogin: true });
  await page.goto("/");
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Admin password").fill("incorrect");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Request failed (401)");
  await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeEnabled();

  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Admin password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your certificates at a glance." })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem("letsrenew-token"))).toBeNull();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
});

test("theme follows the system preference until a choice is saved", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(page.getByRole("button", { name: "Switch to the light theme" })).toBeVisible();

  await page.getByRole("button", { name: "Switch to the light theme" }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await expect(page.getByRole("button", { name: "Switch to the dark theme" })).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  test(`toasts are ${scheme} in the ${scheme} theme`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await mockApi(page, { remoteConnections: [remoteConnection()] });
    await signIn(page);
    await page.goto("/#/settings/remote-connections");
    await page.getByRole("button", { name: "Edit Web 1" }).click();
    await page.getByRole("button", { name: "Save changes" }).click();
    const toast = page
      .locator("[data-sonner-toast]")
      .filter({ hasText: "Remote connection saved" });
    await expect(toast).toBeVisible();
    await expect(page.locator("[data-sonner-toaster]")).toHaveAttribute(
      "data-sonner-theme",
      scheme,
    );
    // A dark toast has a dark background: its lightness is well below the page text's.
    const lightness = await toast.evaluate((element) => {
      const [red, green, blue] = getComputedStyle(element)
        .backgroundColor.match(/[\d.]+/g)!
        .slice(0, 3)
        .map(Number);
      return (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255;
    });
    if (scheme === "dark") expect(lightness).toBeLessThan(0.4);
    else expect(lightness).toBeGreaterThan(0.6);
  });
}

test("dashboard and details distinguish monitored remote and app-serving certificates", async ({
  page,
}) => {
  const remoteMonitored = certificate(3, "remote-watch.example", {
    domains: [],
    cert_path: "/etc/ssl/remote-watch/fullchain.pem",
    key_path: null,
    issued_at: null,
    expires_at: null,
    issuer: null,
    days_left: null,
    expired: null,
    available: false,
    managed: false,
    deploy_path: null,
    location: "remote",
    remote_connection_id: 7,
    remote_connection_name: "Web 1",
    remote_deploy_path: null,
  });
  const appServing = certificate(4, "app-serving.example", {
    days_left: 45,
    serves_app: true,
    domains: [],
  });
  await mockApi(page, {
    certificates: [remoteMonitored, appServing],
    providers: [provider],
    remoteConnections: [remoteConnection()],
  });
  await signIn(page);
  await expect(page.getByRole("status")).toContainText("1 certificate needs attention");
  await expect(page.getByRole("heading", { name: "Get started" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "app-serving.example" })).toBeVisible();

  await page.goto(`/#/certificates/${uuid(3)}`);
  await expect(
    page.getByText("The certificate could not be read, so its dates are unknown."),
  ).toBeVisible();
  await expect(page.getByText("Certificate file (on the remote machine)")).toBeVisible();
  await expect(
    page.getByText("Not recorded for certificates that were added to be watched."),
  ).toBeVisible();
  await expect(page.getByText("Monitored only: Let's Renew does not renew it")).toBeVisible();
  await page.getByRole("button", { name: "Check now" }).click();
  await expect(page.getByText("Certificate checked.")).toBeVisible();

  await page.goto(`/#/certificates/${uuid(4)}`);
  await expect(page.getByText("Serving Let's Renew")).toBeVisible();
  await expect(page.getByRole("button", { name: "Renew now" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Change copy destination" })).toHaveCount(0);
  await page.getByRole("button", { name: "Stop tracking" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Stop tracking" }).click();
  await expect(page).toHaveURL(/#\/certificates$/);
  await expect(page.getByText("Certificate removed from tracking.")).toBeVisible();
  await page.goto(`/#/certificates/${uuid(999)}`);
  await expect(page.getByText("This certificate is not tracked, or it was removed.")).toBeVisible();
});

test("certificate filters combine search, status, renewal and sort options", async ({ page }) => {
  const certificates = [
    certificate(1, "alpha.example", {
      days_left: 60,
      expires_at: "2027-01-30T00:00:00Z",
      issued_at: "2026-09-01T00:00:00Z",
    }),
    certificate(2, "bravo.example", {
      expired: true,
      days_left: 0,
      expires_at: null,
      issued_at: "2026-10-01T00:00:00Z",
      managed: false,
    }),
    certificate(3, "charlie.example", {
      domains: [],
      location: "remote",
      remote_connection_name: "Web 1",
      remote_connection_id: 7,
      days_left: null,
      expired: null,
      expires_at: null,
      issued_at: null,
      issuer: null,
      key_path: null,
      managed: false,
    }),
  ];
  await mockApi(page, { certificates, remoteConnections: [remoteConnection()] });
  await signIn(page);
  await page.goto("/#/certificates");

  const table = page.getByRole("table");
  await page.getByLabel("Sort by").selectOption("issued");
  await expect(table.getByRole("link").nth(0)).toHaveText("bravo.example");
  await expect(table.getByRole("link").nth(2)).toHaveText("charlie.example");
  await page.getByLabel("Sort by").selectOption("name");
  await expect(table.getByRole("link").nth(0)).toHaveText("alpha.example");

  await page.getByLabel("Type").selectOption("remote");
  await page.getByLabel("Status").selectOption("unavailable");
  await page.getByLabel("Renewal").selectOption("monitor");
  await page.getByLabel("Search").fill("web 1");
  await expect(table.getByRole("link", { name: "charlie.example" })).toBeVisible();
  await page.getByLabel("Search").fill("not-present");
  await expect(page.getByText("No certificates match these filters.")).toBeVisible();
  await page.getByRole("search").getByRole("button", { name: "Clear filters" }).click();
  await expect(page.getByText("Showing 3 of 3 certificates")).toBeVisible();
});

test("renew one certificate successfully", async ({ page }) => {
  const requests = await mockApi(page, {
    certificates: [certificate(1, "solo.example")],
    providers: [provider],
    renewResults: [{ id: uuid(1), name: "solo.example", status: "renewed", detail: "" }],
  });
  await signIn(page);
  await page.goto("/#/certificates/renew");
  await page.getByRole("checkbox", { name: /solo\.example/ }).check();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await page.getByLabel("DNS provider").selectOption("1");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await page.getByRole("button", { name: "Renew 1 certificate" }).click();
  await expect(page.getByText("1 certificates renewed and deployed.")).toBeVisible();
  expect(
    requests.find((request) => request.path === "/api/certificates/renew-many")?.body,
  ).toContain(`"certificate_ids":["${uuid(1)}"]`);
});

test("explain how to proceed when no DNS provider is enabled for renewal", async ({ page }) => {
  await mockApi(page, {
    certificates: [certificate(2, "no-provider.example")],
  });
  await signIn(page);
  await page.goto("/#/certificates/renew");
  await page.getByRole("checkbox", { name: /no-provider\.example/ }).check();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(
    page.getByText("Add and enable a DNS provider on the DNS Providers page first."),
  ).toBeVisible();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(
    page.getByText("Choose an enabled DNS provider to verify the certificates."),
  ).toBeVisible();
});

test("enforce the 50-certificate renewal batch limit", async ({ page }) => {
  const certificates = Array.from({ length: 51 }, (_, index) =>
    certificate(index + 1, `batch-${index + 1}.example`),
  );
  await mockApi(page, { certificates });
  await signIn(page);
  await page.goto("/#/certificates/renew");

  // `all()` doesn't wait, so the list has to be there before it is read.
  await expect(page.getByRole("checkbox")).toHaveCount(51);
  for (const checkbox of await page.getByRole("checkbox").all()) await checkbox.check();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Renew at most 50 certificates at a time.")).toBeVisible();
});

test("save and reload Let's Encrypt settings while showing the pending state", async ({ page }) => {
  await mockApi(page, {
    settings: { ...settings, acme_email: "" },
    settingsSaveDelayMs: 150,
  });
  await signIn(page);
  await page.goto("/#/settings/letsencrypt");
  await page.getByLabel("Account email").fill("ops@example.com");
  await page.getByLabel("Renew this many days before expiry").fill("14");
  await page.getByRole("switch", { name: "Use the staging environment" }).click();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByRole("button", { name: "Saving…" })).toBeVisible();
  await expect(page.getByText("Settings saved.")).toBeVisible();

  await page.reload();
  await expect(page.getByLabel("Account email")).toHaveValue("ops@example.com");
  await expect(page.getByLabel("Renew this many days before expiry")).toHaveValue("14");
  await expect(page.getByRole("switch", { name: "Use the staging environment" })).toBeChecked();
});

test("add a symlink hook to a managed certificate, run it and remove it", async ({ page }) => {
  const requests = await mockApi(page, {
    certificates: [certificate(1, "test.example")],
    remoteConnections: [remoteConnection()],
  });
  await signIn(page);
  await page.goto(`/#/certificates/${uuid(1)}`);
  await expect(page.getByText("No hooks yet.")).toBeVisible();

  await page.getByRole("button", { name: "Add hook" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Add a hook" })).toBeVisible();
  await dialog.getByRole("button", { name: "Save hook" }).click();
  await expect(dialog.getByText("Give the hook a name.")).toBeVisible();

  await dialog.getByLabel("Name").fill("Link into Certbot");
  await dialog.getByLabel("What it does").selectOption("symlink");
  await dialog.getByLabel("Where", { exact: true }).selectOption("7");
  await dialog
    .getByLabel("Directory that holds the links")
    .fill("/etc/letsencrypt/live/test.example");
  await dialog.getByLabel("Directory the links point to").fill("/srv/letsrenew/test.example");
  const results = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
  expect(results.violations).toEqual([]);
  await dialog.getByRole("button", { name: "Save hook" }).click();

  const hook = page.locator("article").filter({ hasText: "Link into Certbot" });
  await expect(hook.getByText("Not run yet")).toBeVisible();
  const saved = requests.find((item) => item.method === "POST" && item.path.endsWith("/hooks"));
  expect(JSON.parse(saved?.body ?? "{}")).toMatchObject({
    kind: "symlink",
    remote_connection_id: 7,
    directory: "/etc/letsencrypt/live/test.example",
    link_target_directory: "/srv/letsrenew/test.example",
  });

  await hook.getByRole("button", { name: "Run Link into Certbot now" }).click();
  await expect(hook.getByText("Worked")).toBeVisible();

  await hook.getByRole("button", { name: "Stop using Link into Certbot" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Stop using hook" }).click();
  await expect(page.getByText("No hooks yet.")).toBeVisible();
});

test("make a hook on the Hooks page, choose its certificates and delete it", async ({ page }) => {
  const requests = await mockApi(page, {
    certificates: [certificate(1, "test.example")],
    remoteConnections: [remoteConnection()],
  });
  await signIn(page);
  await page.getByRole("link", { name: "Hooks", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Steps that run after a certificate renews." }),
  ).toBeVisible();
  await expect(page.getByText("No hooks yet.")).toBeVisible();

  await page.getByRole("button", { name: "New hook" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Stage on the host");
  await dialog.getByLabel("Directory that receives the files").fill("/deploy/test.example");
  await dialog.getByRole("button", { name: "Save hook" }).click();

  // A new hook does nothing until a certificate uses it, so the page asks which ones straight away.
  await expect(
    dialog.getByRole("heading", { name: "Certificates that use Stage on the host" }),
  ).toBeVisible();
  const results = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
  expect(results.violations).toEqual([]);
  await dialog.getByRole("checkbox", { name: "Use on test.example" }).click();
  await dialog.getByRole("button", { name: "Save" }).click();
  const chosen = requests.find(
    (item) => item.method === "PUT" && item.path.endsWith("/certificates"),
  );
  expect(JSON.parse(chosen?.body ?? "{}")).toEqual({ certificate_ids: [uuid(1)] });

  const hook = page.locator("article").filter({ hasText: "Stage on the host" });
  await expect(hook.getByRole("link", { name: "test.example" })).toBeVisible();
  await expect(dialog).toBeHidden();
  // A toast fades in with partly see-through text, which is not a fault of the page under test.
  const pageResults = await new AxeBuilder({ page }).exclude("[data-sonner-toaster]").analyze();
  expect(pageResults.violations).toEqual([]);

  await hook.getByRole("button", { name: "Delete Stage on the host" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete hook" }).click();
  await expect(page.getByText("No hooks yet.")).toBeVisible();
});

test("manage an automation on its own page: pause, change the copy, read its events and remove it", async ({
  page,
}) => {
  await mockApi(page, {
    certificates: [certificate(1, "test.example")],
    logs: [
      {
        id: 1,
        certificate: "test.example",
        level: "info",
        message: "Certbot renewed the certificate",
        detail: null,
        created_at: "2026-12-05T10:30:00Z",
      },
    ],
  });
  await signIn(page);
  await page.goto(`/#/certificates/${uuid(1)}`);
  await page.getByRole("link", { name: "Manage automation" }).click();

  await expect(page).toHaveURL(new RegExp(`#/automations/${uuid(1)}$`));
  await expect(page.getByRole("heading", { name: "test.example", level: 1 })).toBeVisible();
  await expect(page.getByText("Certbot renewed the certificate")).toBeVisible();
  await expect(page.getByText("14 days or fewer are left")).toBeVisible();
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations).toEqual([]);

  await page.getByRole("button", { name: "Pause automation" }).click();
  await expect(page.getByText("Paused: no renewal is scheduled")).toBeVisible();
  await page.getByRole("button", { name: "Resume automation" }).click();
  await expect(page.getByText("14 days or fewer are left")).toBeVisible();

  await page.getByRole("button", { name: "Change copy destination" }).click();
  await expect(page.getByRole("heading", { name: "Change copy destination" })).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("heading", { name: "Change copy destination" })).toBeHidden();

  await page.getByRole("button", { name: "Remove automation" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Remove automation" }).click();
  await expect(page).toHaveURL(/#\/automations$/);
  await expect(page.getByText("No renewal automations yet.")).toBeVisible();
});

test("open an automation from the Manage link on the Automations list", async ({ page }) => {
  await mockApi(page, { certificates: [certificate(1, "test.example")] });
  await signIn(page);
  await page.goto("/#/automations");
  await page.getByRole("link", { name: "Manage automation for test.example" }).click();
  await expect(page).toHaveURL(new RegExp(`#/automations/${uuid(1)}$`));
  await expect(page.getByRole("link", { name: "Automations", exact: true }).first()).toBeVisible();
  await page.goto(`/#/automations/${uuid(99)}`);
  await expect(page.getByText("This automation doesn't exist or was removed.")).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  test(`an automation with long names fits a phone in the ${scheme} theme`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width: 320, height: 800 });
    const name = `${"long-name-".repeat(8)}.example`;
    await mockApi(page, {
      certificates: [certificate(1, name, { domains: [name, `www.${name}`] })],
      logs: [
        {
          id: 1,
          certificate: name,
          level: "error",
          message: "z".repeat(300),
          detail: null,
          created_at: "2026-12-05T10:30:00Z",
        },
      ],
    });
    await signIn(page);
    await page.goto(`/#/automations/${uuid(1)}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText("z".repeat(300))).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(results.violations).toEqual([]);
  });
}

test("switch on remote commands in the deployment settings", async ({ page }) => {
  await mockApi(page);
  await signIn(page);
  await page.goto("/#/settings/deployment");
  await expect(page.getByLabel("Certificate directory on remote machines")).toHaveValue(
    "/etc/letsencrypt/live",
  );
  await page
    .getByRole("switch", { name: "Allow hooks to run commands on remote machines" })
    .click();
  await page.getByLabel("Seconds a command may run").fill("60");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved.")).toBeVisible();

  await page.reload();
  await expect(
    page.getByRole("switch", { name: "Allow hooks to run commands on remote machines" }),
  ).toBeChecked();
  await expect(page.getByLabel("Seconds a command may run")).toHaveValue("60");
});

test("scan a folder for existing certificates and track them together", async ({ page }) => {
  const requests = await mockApi(page, {
    discovery: {
      path: "/certificates/live",
      certificates: ["a.example", "b.example"].map((name) => ({
        name,
        domains: [name],
        issued_at: "2026-09-01T00:00:00Z",
        expires_at: "2026-12-30T00:00:00Z",
        issuer: "Let's Encrypt",
        cert_path: `/certificates/live/${name}/fullchain.pem`,
        key_path: `/certificates/live/${name}/privkey.pem`,
        letsencrypt: true,
      })),
      unchecked_directories: 0,
    },
  });
  await signIn(page);
  await page.goto("/#/certificates/new");
  await page.getByRole("button", { name: "Scan a folder for certificates" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Scan", exact: true }).click();
  await expect(dialog.getByText("2 found")).toBeVisible();
  const results = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
  expect(results.violations).toEqual([]);

  await dialog.getByRole("checkbox", { name: "Track b.example" }).click();
  await dialog.getByRole("button", { name: "Add 1 selected" }).click();
  await expect(page).toHaveURL(/#\/certificates$/);
  const imported = requests.find((item) => item.path === "/api/certificates/import-many");
  expect(JSON.parse(imported?.body ?? "{}").certificates).toEqual([
    {
      name: "a.example",
      cert_path: "/certificates/live/a.example/fullchain.pem",
      key_path: "/certificates/live/a.example/privkey.pem",
      location: "local",
      remote_connection_id: null,
    },
  ]);
});

test("a long unbroken pasted key stays inside its form on a phone", async ({ page }) => {
  await mockApi(page);
  await page.setViewportSize({ width: 390, height: 900 });
  await signIn(page);
  await page.goto("/#/settings/remote-connections");
  const key = page.getByLabel("Private key", { exact: true });
  await key.fill(
    `-----BEGIN OPENSSH PRIVATE KEY-----\n${"A".repeat(3000)}\n-----END OPENSSH PRIVATE KEY-----`,
  );

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  const card = await key.locator("xpath=ancestor::form").boundingBox();
  const field = await key.boundingBox();
  expect(field?.width).toBeLessThanOrEqual((card?.width ?? 0) + 1);
  expect((field?.x ?? 0) + (field?.width ?? 0)).toBeLessThanOrEqual(
    (card?.x ?? 0) + (card?.width ?? 0) + 1,
  );
  const save = page.getByRole("button", { name: "Save remote connection" });
  await save.scrollIntoViewIfNeeded();
  await expect(save).toBeInViewport({ ratio: 1 });
});

const logEntries: LogEntry[] = [
  {
    id: 3,
    certificate: "test.example",
    level: "error",
    message: "Certbot could not renew the certificate",
    detail: `Challenge failed ${"x".repeat(400)}`,
    created_at: "2026-12-05T10:30:00Z",
  },
  {
    id: 2,
    certificate: "other.example",
    level: "info",
    message: "Copied the certificate to /deploy/other",
    detail: null,
    created_at: "2026-12-05T09:00:00Z",
  },
];

test("read what happened to each certificate on the Logs page", async ({ page }) => {
  await mockApi(page, {
    certificates: [certificate(1, "test.example"), certificate(2, "other.example")],
    logs: logEntries,
  });
  await signIn(page);
  await page.getByRole("link", { name: "Logs", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Logs", level: 1 })).toBeVisible();
  await expect(page.getByText("Certbot could not renew the certificate")).toBeVisible();
  await expect(page.getByText("Copied the certificate to /deploy/other")).toBeVisible();

  await page.getByLabel("Level", { exact: true }).selectOption("error");
  await expect(page.getByText("Copied the certificate to /deploy/other")).toBeHidden();
  await expect(page).toHaveURL(/#\/logs\?level=error/);
  await page.getByLabel("Level", { exact: true }).selectOption("");
  await page.getByLabel("Certificate", { exact: true }).selectOption("other.example");
  await expect(page.getByText("Certbot could not renew the certificate")).toBeHidden();
  await expect(page.getByText("Copied the certificate to /deploy/other")).toBeVisible();

  await page.goto(`/#/certificates/${uuid(1)}`);
  await page.getByRole("link", { name: "View logs" }).click();
  await expect(page).toHaveURL(/#\/logs\?certificate=test\.example/);
  await expect(page.getByText("Certbot could not renew the certificate")).toBeVisible();
  await expect(page.getByText("Copied the certificate to /deploy/other")).toBeHidden();
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations).toEqual([]);
});

for (const scheme of ["light", "dark"] as const) {
  test(`open a log on its own page and copy it, on a phone in the ${scheme} theme`, async ({
    page,
    context,
  }) => {
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await mockApi(page, {
      certificates: [certificate(1, "test.example")],
      logs: [{ ...logEntries[0], detail: `Requesting a certificate\n${"y".repeat(3000)}` }],
    });
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width: 320, height: 800 });
    await signIn(page);
    await page.goto("/#/logs");
    // Anywhere on the card opens the event, not only the words of the link.
    const card = page.getByRole("list", { name: "Log events" }).getByRole("listitem");
    await card.click({ position: { x: 12, y: 12 } });

    await expect(page).toHaveURL(/#\/logs\/3$/);
    await expect(
      page.getByRole("heading", { name: "Certbot could not renew the certificate", level: 1 }),
    ).toBeVisible();
    const output = page.getByRole("region", { name: "Log output" });
    await expect(output).toContainText("Requesting a certificate");
    await page.getByRole("button", { name: "Copy" }).click();
    await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    expect(copied).toBe(await output.textContent());

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(results.violations).toEqual([]);
  });
}

test("a long log message stays inside the page on a phone", async ({ page }) => {
  await mockApi(page, {
    certificates: [certificate(1, "test.example")],
    logs: [{ ...logEntries[0], detail: "y".repeat(3000) }],
  });
  await page.setViewportSize({ width: 320, height: 800 });
  await signIn(page);
  await page.goto("/#/logs");
  await expect(page.getByText("Certbot could not renew the certificate")).toBeVisible();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  const card = await page.getByRole("list", { name: "Log events" }).boundingBox();
  const details = await page.getByText(/^y{3000}$/).boundingBox();
  expect((details?.x ?? 0) + (details?.width ?? 0)).toBeLessThanOrEqual(
    (card?.x ?? 0) + (card?.width ?? 0) + 1,
  );
});

test("choose a private key file from the mounted key folder", async ({ page }) => {
  const requests = await mockApi(page, {
    keyFiles: ["/ssh-keys/id_ed25519", "/ssh-keys/web/id_rsa"],
  });
  await page.setViewportSize({ width: 390, height: 900 });
  await signIn(page);
  await page.goto("/#/settings/remote-connections");
  await expect(page.getByText("Private keys found in /ssh-keys")).toBeVisible();

  await page.getByLabel("Name", { exact: true }).fill("Host key file");
  await page.getByLabel("Host", { exact: true }).fill("host.example.com");
  await page.getByLabel("Username").fill("deploy");
  await page.getByLabel("Key file").selectOption("/ssh-keys/web/id_rsa");
  const results = await new AxeBuilder({ page }).include("form").analyze();
  expect(results.violations).toEqual([]);
  await page.getByRole("button", { name: "Save remote connection" }).click();
  await expect(
    page.getByText("Remote connection saved. Its secrets are encrypted in the database."),
  ).toBeVisible();

  const saved = requests.find(
    (request) => request.method === "POST" && request.path === "/api/remote-connections",
  );
  expect(JSON.parse(saved?.body ?? "{}")).toMatchObject({
    auth_method: "key",
    key_path: "/ssh-keys/web/id_rsa",
  });
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

test("explain how to mount SSH keys when none are found", async ({ page }) => {
  await mockApi(page);
  await signIn(page);
  await page.goto("/#/settings/remote-connections");
  await expect(page.getByText("No private keys found in /ssh-keys")).toBeVisible();
  await expect(page.getByText(/SSH_KEYS_HOST_PATH/)).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  test(`a DNS provider's page fits a phone and is accessible in the ${scheme} theme`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width: 320, height: 900 });
    await mockApi(page, {
      providers: [provider],
      certificates: [certificate(1, "a-rather-long-certificate-name.internal.example.com")],
    });
    await signIn(page);
    await page.goto("/#/providers");
    await page.getByRole("link", { name: provider.name, exact: true }).click();

    await expect(page).toHaveURL(/#\/providers\/1$/);
    await expect(page.getByRole("heading", { level: 1, name: provider.name })).toBeVisible();
    await expect(page.getByText("Saved, hidden")).toHaveCount(2);
    await expect(page.getByRole("link", { name: /a-rather-long-certificate-name/ })).toBeVisible();
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width).toBeLessThanOrEqual(320);
    const results = await new AxeBuilder({ page }).analyze();
    expect(results.violations).toEqual([]);
  });
}

for (const scheme of ["light", "dark"] as const) {
  test(`issuing shows what is happening, on a phone in the ${scheme} theme`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
    await page.setViewportSize({ width: 320, height: 640 });
    await mockApi(page, { providers: [provider], issueDelayMs: 4000 });
    await signIn(page);
    await page.goto("/#/certificates/new");
    const wizard = page.locator("form").first();
    await wizard.getByRole("button", { name: "Next", exact: true }).click();
    await wizard.getByLabel("Certificate name").fill("issue.example");
    await wizard.getByLabel("Domains").fill("issue.example, www.issue.example");
    await wizard.getByRole("button", { name: "Next", exact: true }).click();
    await wizard.getByLabel("DNS provider").selectOption("1");
    await wizard.getByRole("button", { name: "Next", exact: true }).click();
    await wizard.getByRole("button", { name: "Issue certificate" }).click();

    const window = page.getByRole("dialog", { name: "Issuing issue.example" });
    await expect(window.getByRole("progressbar", { name: "Progress" })).toBeVisible();
    await expect(window.getByRole("log", { name: "Latest output" })).toContainText(
      "Waiting 60 seconds for DNS changes to propagate",
    );
    await expect(window.locator('[aria-current="step"]')).toContainText("Verify the domains");
    // Measured once it has stopped zooming in.
    await window.evaluate((element) =>
      Promise.all(element.getAnimations().map((animation) => animation.finished)),
    );
    const box = await window.boundingBox();
    expect(box?.x).toBeGreaterThanOrEqual(0);
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(320);
    const results = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(results.violations).toEqual([]);

    const finished = page.getByRole("dialog", { name: "Finished" });
    await expect(finished).toBeVisible();
    await finished.getByRole("button", { name: "Close" }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
  });
}

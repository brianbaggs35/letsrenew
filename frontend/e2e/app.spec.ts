import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "./fixtures";

const password = process.env.E2E_PASSWORD ?? "e2e-test-password";

async function signIn(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Admin password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your certificates at a glance." })).toBeVisible();
}

/** Opens a page from the menu, which is behind the menu button on a phone. */
async function openFromMenu(page: Page, name: string) {
  const link = page.getByRole("link", { name, exact: true });
  if (!(await link.isVisible())) {
    await page.getByRole("button", { name: "Collapse or expand the menu" }).click();
  }
  await link.click();
}

async function expectNoViolations(page: Page, scope?: string) {
  const builder = new AxeBuilder({ page });
  const results = await (scope ? builder.include(scope) : builder).analyze();
  expect(results.violations).toEqual([]);
}

test("admin signs in and can add and delete an encrypted DNS provider", async ({ page }) => {
  await signIn(page);
  await expect(page.getByText("Nothing is expiring.")).toBeVisible();
  await openFromMenu(page, "Certificates");
  await expect(page.getByText("No certificates tracked yet.")).toBeVisible();

  await openFromMenu(page, "Settings");
  await page.getByRole("tab", { name: "DNS providers" }).click();
  await page.getByLabel("Provider", { exact: true }).selectOption("ionos");
  await page.getByLabel("API key prefix").fill("test");
  await page.getByLabel("API key secret").fill("secret");
  await page.getByRole("button", { name: "Save encrypted credentials" }).click();

  await expect(
    page.getByText("DNS provider saved. Credentials are encrypted in the database.").first(),
  ).toBeVisible();
  const provider = page.locator("article").filter({ hasText: "IONOS" }).first();
  await expect(provider).toBeVisible();
  await expect(provider.getByText("Credentials encrypted")).toBeVisible();

  await expect(provider.getByText("Enabled", { exact: true })).toBeVisible();
  await provider.getByRole("switch", { name: "Enable IONOS" }).click();
  await expect(page.getByText("DNS provider disabled.").first()).toBeVisible();
  await expect(provider.getByText("Disabled", { exact: true })).toBeVisible();
  await provider.getByRole("switch", { name: "Enable IONOS" }).click();
  await expect(page.getByText("DNS provider enabled.").first()).toBeVisible();

  await provider.getByRole("button", { name: "Edit IONOS" }).click();
  const editor = page.getByRole("dialog");
  await expect(editor.getByLabel("API key secret")).toHaveValue("");
  await editor.getByLabel("Configuration name").fill("IONOS (renewed key)");
  await editor.getByLabel("API key secret").fill("new-secret");
  await editor.getByRole("button", { name: "Save changes" }).click();
  await expect(
    page.getByText("DNS provider updated. Credentials are encrypted in the database.").first(),
  ).toBeVisible();
  await expect(editor).toBeHidden();
  await expect(page.locator("article").filter({ hasText: "IONOS (renewed key)" })).toBeVisible();
  const listed = await page.evaluate(async () => {
    const token = sessionStorage.getItem("letsrenew-token") ?? "";
    const reply = await fetch("/api/providers", { headers: { Authorization: `Bearer ${token}` } });
    return reply.text();
  });
  expect(listed).not.toContain("new-secret");
  expect(listed).not.toContain('"secret"');

  await provider.getByRole("button", { name: "Delete provider" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("Delete IONOS (renewed key)?");
  await expectNoViolations(page, '[role="alertdialog"]');
  await dialog.getByRole("button", { name: "Delete provider" }).click();
  await expect(page.getByText("Provider removed.").first()).toBeVisible();
  await expect(page.getByText("No DNS providers configured.")).toBeVisible();
});

test("the Let's Encrypt settings are saved and kept", async ({ page }) => {
  await signIn(page);
  await openFromMenu(page, "Settings");
  await page.getByLabel("Account email").fill("admin@example.com");
  await page.getByLabel("Renew this many days before expiry").fill("21");
  await page.getByRole("switch", { name: "Use the staging environment" }).click();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved.").first()).toBeVisible();

  await page.reload();
  await expect(page.getByLabel("Account email")).toHaveValue("admin@example.com");
  await expect(page.getByLabel("Renew this many days before expiry")).toHaveValue("21");
  await expect(page.getByRole("switch", { name: "Use the staging environment" })).toBeChecked();
});

test("the admin can change their password and register a passkey", async ({ page }) => {
  const registeredPasskeys: { id: string; name: string; created_at: string }[] = [];
  await page.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    const responses: Record<string, unknown> = {
      "/api/login": { token: "admin-session-token" },
      "/api/certificates": [],
      "/api/automations": [],
      "/api/providers": [],
      "/api/providers/catalog": [],
      "/api/settings": { acme_email: "", acme_staging: false, renew_before_days: 14 },
      "/api/remote-connections": [],
    };
    return route.fulfill({ json: responses[path] ?? {} });
  });
  await page.addInitScript(() => {
    const bytes = new Uint8Array([1, 2, 3]).buffer;
    Object.defineProperty(window, "PublicKeyCredential", {
      configurable: true,
      value: class {},
    });
    Object.defineProperty(navigator, "credentials", {
      configurable: true,
      value: {
        create: async () => ({
          id: "laptop-passkey",
          rawId: bytes,
          type: "public-key",
          authenticatorAttachment: "platform",
          response: {
            clientDataJSON: bytes,
            attestationObject: bytes,
            getTransports: () => ["internal"],
          },
        }),
        get: async () => null,
      },
    });
  });
  await page.route("**/api/profile", (route) =>
    route.fulfill({ json: { username: "admin", passkeys: registeredPasskeys } }),
  );
  await page.route("**/api/profile/password", (route) =>
    route.fulfill({ json: { token: "updated-session-token" } }),
  );
  await page.route("**/api/profile/passkeys/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/registration/options")) {
      await route.fulfill({
        json: {
          challenge: "AQ",
          rp: { id: "localhost", name: "Let's Renew" },
          user: { id: "AQ", name: "admin", displayName: "LetsRenew admin" },
          pubKeyCredParams: [{ type: "public-key", alg: -7 }],
          timeout: 60000,
          attestation: "none",
          authenticatorSelection: {
            residentKey: "required",
            userVerification: "required",
          },
        },
      });
    } else if (path.endsWith("/registration/verify")) {
      registeredPasskeys.push({
        id: "laptop-passkey",
        name: route.request().postDataJSON().name,
        created_at: "2026-12-05T00:00:00Z",
      });
      await route.fulfill({
        json: { id: "laptop-passkey", name: "Laptop" },
      });
    } else if (route.request().method() === "DELETE") {
      registeredPasskeys.length = 0;
      await route.fulfill({ json: { deleted: true } });
    } else {
      await route.fallback();
    }
  });

  await signIn(page);
  await openFromMenu(page, "Settings");
  await page.getByRole("tab", { name: "Profile" }).click();
  await page.getByLabel("Current password").fill(password);
  await page.getByLabel("New password", { exact: true }).fill("a-new-password-with-12-chars");
  await page.getByLabel("Confirm new password").fill("a-new-password-with-12-chars");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(
    page.getByText("Password changed. Your other sessions have been signed out."),
  ).toBeVisible();

  await page.getByLabel("Passkey name").fill("Laptop");
  await page.getByRole("button", { name: "Add passkey" }).click();
  const passkey = page.getByRole("listitem").filter({ hasText: "Laptop" });
  await expect(passkey).toBeVisible();
  await passkey.getByRole("button", { name: "Remove Laptop" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Remove passkey" }).click();
  await expect(page.getByText("No passkeys registered.")).toBeVisible();
});

test("a remote connection is saved without exposing its secrets, then removed", async ({
  page,
}) => {
  await signIn(page);
  await page.goto("/#/settings/remote-connections");
  await page.getByLabel("Name", { exact: true }).fill("Web 1");
  await page.getByLabel("Host").fill("web1.example.com");
  await page.getByLabel("SSH port").fill("2222");
  await page.getByLabel("Username").fill("deploy");
  await page.getByLabel("Private key", { exact: true }).fill("-----BEGIN OPENSSH PRIVATE KEY-----");
  await page.getByRole("button", { name: "Save remote connection" }).click();
  await expect(page.getByText(/Remote connection saved/).first()).toBeVisible();

  const row = page.locator("article").filter({ hasText: "Web 1" });
  await expect(row).toContainText("deploy@web1.example.com:2222");
  await expect(page.locator("body")).not.toContainText("BEGIN OPENSSH PRIVATE KEY");

  await row.getByRole("button", { name: "Delete Web 1" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete connection" }).click();
  await expect(page.getByText("Remote connection removed.").first()).toBeVisible();
});

test("the dashboard guides a new install and links to each step", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Get started" })).toBeVisible();
  await page.getByRole("link", { name: /Add a DNS provider/ }).click();
  await expect(page).toHaveURL(/#\/settings\/dns-providers/);
});

test("the theme can be switched and is remembered", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Switch to the (dark|light) theme/ }).click();
  const dark = await page.evaluate(() => document.documentElement.classList.contains("dark"));
  await page.reload();
  expect(await page.evaluate(() => document.documentElement.classList.contains("dark"))).toBe(dark);
});

test("the menu collapses and expands", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await signIn(page);
  const sidebar = page.locator('[data-slot="sidebar"]');
  await expect(sidebar).toHaveAttribute("data-state", "expanded");
  await page.getByRole("button", { name: "Collapse or expand the menu" }).click();
  await expect(sidebar).toHaveAttribute("data-state", "collapsed");
  await expect(page.getByRole("link", { name: "Settings" })).toBeVisible();
  await page.getByRole("button", { name: "Collapse or expand the menu" }).click();
  await expect(sidebar).toHaveAttribute("data-state", "expanded");
});

test("the remote certificate forms fit a phone and are accessible", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 900 });
  await signIn(page);
  await page.goto("/#/certificates/new");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  for (const selectElement of await page.getByLabel("Certificate type").all()) {
    await selectElement.selectOption("remote");
  }
  await expect(page.getByLabel("Directory on the remote machine")).toBeVisible();
  await expect(page.getByLabel("Certificate path on the remote machine")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  await expectNoViolations(page);
});

test("the certificate wizard walks through its steps and checks each one", async ({ page }) => {
  await signIn(page);
  await page.goto("/#/certificates/new");
  await expect(page.getByText("Step 1 of 4: Location")).toBeVisible();
  await expect(page.getByRole("progressbar")).toBeVisible();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Step 2 of 4: General")).toBeVisible();

  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Enter the certificate name, such as example.com.")).toBeVisible();
  await page.getByLabel("Certificate name").fill("wizard.example");
  await page.getByLabel("Domains").fill("wizard.example");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Step 3 of 4: Verification")).toBeVisible();

  await page.getByRole("button", { name: "Back" }).click();
  await expect(page.getByText("Step 2 of 4: General")).toBeVisible();
  await expect(page.getByLabel("Certificate name")).toHaveValue("wizard.example");
  await expectNoViolations(page, "form");
});

const certificateId = (number: number) =>
  `00000000-0000-4000-8000-${String(number).padStart(12, "0")}`;

const sampleCertificates = [
  {
    id: certificateId(1),
    name: "example.com",
    domains: ["example.com", "www.example.com"],
    cert_path: "/certificates/live/example.com/fullchain.pem",
    key_path: "/certificates/live/example.com/privkey.pem",
    deploy_path: "/deploy",
    provider_id: 1,
    created_at: "2026-09-01T00:00:00Z",
    issued_at: "2026-09-01T00:00:00Z",
    expires_at: "2026-11-30T00:00:00Z",
    issuer: "Let's Encrypt",
    days_left: 12,
    expired: false,
    available: true,
    managed: true,
    serves_app: false,
    location: "local",
    remote_connection_id: null,
    remote_connection_name: null,
    remote_deploy_path: null,
  },
  {
    id: certificateId(2),
    name: "far-away.example",
    domains: [],
    cert_path: "/etc/ssl/far-away.pem",
    key_path: null,
    deploy_path: null,
    provider_id: null,
    created_at: "2026-09-01T00:00:00Z",
    issued_at: "2026-08-01T00:00:00Z",
    expires_at: "2026-10-30T00:00:00Z",
    issuer: "Internal CA",
    days_left: 0,
    expired: true,
    available: true,
    managed: false,
    serves_app: false,
    location: "remote",
    remote_connection_id: 7,
    remote_connection_name: "Web 1",
    remote_deploy_path: null,
  },
];

for (const scheme of ["light", "dark"] as const) {
  test(`the certificate index and page work on a phone in the ${scheme} theme`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width: 320, height: 900 });
    await page.route("**/api/certificates", (route) =>
      route.request().method() === "GET"
        ? route.fulfill({ json: sampleCertificates })
        : route.fallback(),
    );
    await signIn(page);
    await page.goto("/#/certificates");
    await expect(page.getByRole("link", { name: "far-away.example" })).toBeVisible();
    await page.getByLabel("Type").selectOption("remote");
    await expect(page.getByRole("link", { name: "example.com", exact: true })).toBeHidden();
    await page.getByRole("button", { name: "Clear filters" }).first().click();
    await expect(page.getByRole("link", { name: "example.com", exact: true })).toBeVisible();
    for (const path of [
      "/#/certificates",
      `/#/certificates/${certificateId(1)}`,
      `/#/certificates/${certificateId(2)}`,
    ]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow, path).toBeLessThanOrEqual(0);
      await expectNoViolations(page);
    }
  });
}

for (const width of [320, 390, 768, 1280]) {
  test(`every page fits a ${width}px wide screen without scrolling sideways`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await signIn(page);
    for (const path of [
      "/#/",
      "/#/certificates",
      "/#/certificates/new",
      "/#/automations",
      "/#/automations/new",
      "/#/logs",
      "/#/status",
      "/#/status/letsrenew",
      "/#/status/api",
      "/#/status/postgresql",
      "/#/status/nginx",
      "/#/status/python",
      "/#/status/certbot",
      "/#/settings/letsencrypt",
      "/#/settings/profile",
      "/#/settings/dns-providers",
      "/#/settings/remote-connections",
    ]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow, path).toBeLessThanOrEqual(0);
    }
  });
}

for (const scheme of ["light", "dark"] as const) {
  test(`the ${scheme} theme has no accessibility violations`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await expectNoViolations(page);

    await signIn(page);
    for (const path of [
      "/#/",
      "/#/certificates",
      "/#/certificates/new",
      "/#/automations",
      "/#/automations/new",
      "/#/logs",
      "/#/status",
      "/#/status/letsrenew",
      "/#/status/api",
      "/#/status/postgresql",
      "/#/status/nginx",
      "/#/status/python",
      "/#/status/certbot",
      "/#/settings/letsencrypt",
      "/#/settings/profile",
      "/#/settings/dns-providers",
      "/#/settings/remote-connections",
    ]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expectNoViolations(page);
    }
  });
}

test("several certificates are renewed from a page linked on the certificates list", async ({
  page,
}) => {
  await signIn(page);
  await page.goto("/#/certificates");
  await page.getByRole("link", { name: "Renew several" }).click();
  await expect(page.getByText("Renew several certificates at once.")).toBeVisible();
  await expect(
    page.getByText("No managed certificates yet").or(page.getByText("Step 1 of 3: Certificates")),
  ).toBeVisible();
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations).toEqual([]);
});

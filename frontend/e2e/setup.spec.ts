import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "./fixtures";

const password = "a-good-long-password";

async function mockSetupApi(page: Page) {
  const calls: string[] = [];
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    calls.push(`${route.request().method()} ${path}`);
    const responses: Record<string, unknown> = {
      "/api/setup/status": {
        state: calls.includes("POST /api/setup/complete") ? "complete" : "needs_account",
      },
      "/api/setup/verify": { setup_token: "playwright-pass" },
      "/api/setup/account": { token: "playwright-admin-token" },
      "/api/setup/letsencrypt/test": {
        status: "ok",
        server: "production",
        terms_of_service: "https://letsencrypt.org/documents/LE-SA-v1.5.pdf",
      },
      "/api/setup/complete": { state: "complete" },
      "/api/settings": { acme_email: "", acme_staging: false, renew_before_days: 14 },
      "/api/certificates": [],
      "/api/automations": [],
      "/api/providers": [],
      "/api/providers/catalog": [],
      "/api/remote-connections": [],
    };
    await route.fulfill({ json: responses[path] ?? {} });
  });
  return calls;
}

test("a new install is set up from the code in the container log", async ({ page }) => {
  const calls = await mockSetupApi(page);
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Set up Let's Renew" })).toBeVisible();
  await expect(page.getByText("make setup-code")).toBeVisible();
  const code = await new AxeBuilder({ page }).analyze();
  expect(code.violations).toEqual([]);
  await page.getByLabel("Setup code").fill("ABCD-EFGH-JKLM");
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(page.getByText("Step 2 of 4: Account")).toBeVisible();
  await page.getByLabel("Username").fill("brian");
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  const account = await new AxeBuilder({ page }).analyze();
  expect(account.violations).toEqual([]);
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page.getByText("Step 3 of 4: Let's Encrypt")).toBeVisible();
  await page.getByLabel("Account email").fill("me@example.com");
  await page.getByRole("button", { name: "Test connection" }).click();
  await expect(page.getByText(/production service answered/)).toBeVisible();
  await page.getByRole("button", { name: "Save and continue" }).click();

  await expect(page.getByText("Step 4 of 4: Remote machines")).toBeVisible();
  await page.getByRole("button", { name: "Finish setup" }).click();
  await expect(page.getByRole("heading", { name: "Your certificates at a glance." })).toBeVisible();
  expect(calls).toContain("POST /api/setup/account");
  expect(calls).toContain("POST /api/setup/complete");
});

test("the setup wizard fits a phone screen", async ({ page }) => {
  await mockSetupApi(page);
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Set up Let's Renew" })).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

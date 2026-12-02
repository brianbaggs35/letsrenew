import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const password = process.env.E2E_PASSWORD ?? "e2e-test-password";

async function signIn(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await page.getByLabel("Admin password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Your certificates" })).toBeVisible();
}

test("admin signs in and can add an encrypted DNS provider", async ({ page }) => {
  await signIn(page);
  await expect(page.getByText("No certificates tracked yet.")).toBeVisible();

  await page.getByRole("button", { name: "DNS providers" }).click();
  await page.getByLabel("Provider preset").selectOption("ionos");
  await page
    .getByLabel("Credentials JSON")
    .fill('{"dns_ionos_prefix":"test","dns_ionos_secret":"secret"}');
  await page.getByRole("button", { name: "Save encrypted credentials" }).click();

  await expect(
    page.getByText("DNS provider saved. Credentials are encrypted in the database.").first(),
  ).toBeVisible();
  const provider = page.locator("article").filter({ hasText: "IONOS" }).first();
  await expect(provider).toBeVisible();
  await expect(provider.getByText("Credentials encrypted")).toBeVisible();

  await provider.getByRole("button", { name: "Delete provider" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("Delete IONOS?");
  const violations = (await new AxeBuilder({ page }).include('[role="alertdialog"]').analyze())
    .violations;
  expect(violations).toEqual([]);
  await dialog.getByRole("button", { name: "Delete provider" }).click();
  await expect(page.getByText("Provider removed.").first()).toBeVisible();
  await expect(page.getByText("No DNS providers configured.")).toBeVisible();
});

test("the theme can be switched and is remembered", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Switch to the (dark|light) theme/ }).click();
  const dark = await page.evaluate(() => document.documentElement.classList.contains("dark"));
  await page.reload();
  expect(await page.evaluate(() => document.documentElement.classList.contains("dark"))).toBe(dark);
});

for (const width of [320, 390, 768, 1280]) {
  test(`the layout fits a ${width}px wide screen without scrolling sideways`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await signIn(page);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

for (const scheme of ["light", "dark"] as const) {
  test(`the ${scheme} theme has no accessibility violations`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    const login = await new AxeBuilder({ page }).analyze();
    expect(login.violations).toEqual([]);

    await signIn(page);
    for (const view of ["Certificates", "DNS providers"]) {
      await page.getByRole("button", { name: view }).click();
      const results = await new AxeBuilder({ page }).analyze();
      expect(results.violations).toEqual([]);
    }
  });
}

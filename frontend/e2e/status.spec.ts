import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "./fixtures";

const password = process.env.E2E_PASSWORD ?? "e2e-test-password";

const services = [
  {
    name: "LetsRenew",
    status: "operational",
    version: "1.0.7",
    detail: "The application is responding.",
  },
  {
    name: "API",
    status: "operational",
    version: "0.135.0",
    detail: "The authenticated API is responding.",
  },
  {
    name: "PostgreSQL",
    status: "operational",
    version: "18.0",
    detail: "Database connection is healthy.",
  },
  {
    name: "nginx",
    status: "operational",
    version: "nginx/1.29.0",
    detail: "The web server process is running.",
  },
  {
    name: "Python",
    status: "operational",
    version: "3.14.0",
    detail: "Application runtime.",
  },
  {
    name: "Certbot",
    status: "operational",
    version: "5.2.0",
    detail: "Certificate issuer package.",
  },
];

type StatusReport = {
  overall_status: "operational" | "degraded";
  checked_at: string;
  components: typeof services;
};

async function signInAndOpenStatus(page: Page, report: StatusReport, viaMenu = true) {
  let statusRequests = 0;
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/login") {
      await route.fulfill({ json: { token: "playwright-test-token" } });
    } else if (path === "/api/status") {
      statusRequests += 1;
      await route.fulfill({ json: report });
    } else if (path === "/api/certificates" || path === "/api/automations") {
      await route.fulfill({ json: [] });
    } else if (path === "/api/providers" || path === "/api/remote-connections") {
      await route.fulfill({ json: [] });
    } else if (path === "/api/providers/catalog") {
      await route.fulfill({ json: [] });
    } else if (path === "/api/settings") {
      await route.fulfill({ json: { acme_email: "", acme_staging: false, renew_before_days: 14 } });
    } else {
      await route.fulfill({ status: 404, json: { detail: "Not found" } });
    }
  });

  await page.goto("/");
  await page.getByLabel("Admin password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your certificates at a glance." })).toBeVisible();
  if (viaMenu) {
    const statusLink = page.getByRole("link", { name: "Status", exact: true });
    if (!(await statusLink.isVisible())) {
      await page.getByRole("button", { name: "Collapse or expand the menu" }).click();
    }
    await statusLink.click();
  } else {
    await page.goto("/#/status");
  }
  await expect(page.getByRole("heading", { level: 1, name: "Status" })).toBeVisible();
  return () => statusRequests;
}

test("the status page loads live versions and refreshes from the navigation", async ({ page }) => {
  const statusRequests = await signInAndOpenStatus(page, {
    overall_status: "operational",
    checked_at: "2026-12-04T10:00:00Z",
    components: services,
  });

  await expect(page.getByText("All systems operational")).toBeVisible();
  await expect(page.getByText("18.0")).toBeVisible();
  await expect(page.getByText("nginx/1.29.0")).toBeVisible();
  await expect(page.getByText("3.14.0")).toBeVisible();
  await expect(page.getByText("5.2.0")).toBeVisible();
  expect(statusRequests()).toBe(1);

  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect.poll(statusRequests).toBe(2);
  await expect(new AxeBuilder({ page }).analyze()).resolves.toMatchObject({ violations: [] });
});

test("the status page explains degraded services and fits a phone screen", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 900 });
  const degradedServices = services.map((service) =>
    service.name === "PostgreSQL"
      ? {
          ...service,
          status: "down",
          version: null,
          detail: "Unable to connect to the database.",
        }
      : service,
  );
  await signInAndOpenStatus(
    page,
    {
      overall_status: "degraded",
      checked_at: "2026-12-04T10:00:00Z",
      components: degradedServices,
    },
    false,
  );

  await expect(page.getByText("Degraded")).toBeVisible();
  await expect(page.getByText("Unable to connect to the database.")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

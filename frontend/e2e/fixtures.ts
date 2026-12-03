import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { test as playwrightTest } from "@playwright/test";

const frontendDirectory = fileURLToPath(new URL("..", import.meta.url));

type CoverageWindow = Window & {
  __coverage__?: Record<string, unknown>;
};

type CoverageFixtures = {
  collectFrontendCoverage: void;
};

export const test = playwrightTest.extend<CoverageFixtures>({
  collectFrontendCoverage: [
    async ({ page }, use, testInfo) => {
      await use();
      if (process.env.E2E_COVERAGE !== "true") return;

      const coverage = await page.evaluate(() => (window as CoverageWindow).__coverage__);
      if (!coverage || Object.keys(coverage).length === 0) {
        throw new Error("Playwright did not collect instrumented frontend coverage.");
      }

      const rawDirectory = resolve(frontendDirectory, "coverage/playwright/raw");
      await mkdir(rawDirectory, { recursive: true });
      await writeFile(resolve(rawDirectory, `${testInfo.testId}.json`), JSON.stringify(coverage));
    },
    { auto: true },
  ],
});

export { expect } from "@playwright/test";
export type { Page } from "@playwright/test";

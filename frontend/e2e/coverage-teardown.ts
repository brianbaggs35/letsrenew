import { execFileSync } from "node:child_process";
import { mkdir, readdir } from "node:fs/promises";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontendDirectory = fileURLToPath(new URL("..", import.meta.url));

export default async function globalTeardown() {
  const coverageDirectory = resolve(frontendDirectory, "coverage/playwright");
  const rawDirectory = resolve(coverageDirectory, "raw");
  const mergedDirectory = resolve(coverageDirectory, "merged");
  const reportDirectory = resolve(coverageDirectory, "report");
  const coverageFiles = (await readdir(rawDirectory)).filter((file) => file.endsWith(".json"));

  if (coverageFiles.length === 0) {
    throw new Error("Playwright finished without collecting frontend coverage.");
  }

  await mkdir(mergedDirectory, { recursive: true });
  await mkdir(reportDirectory, { recursive: true });

  const nycCli = resolve(frontendDirectory, "node_modules/nyc/bin/nyc.js");
  execFileSync(
    process.execPath,
    [nycCli, "merge", rawDirectory, join(mergedDirectory, "coverage-final.json")],
    { cwd: frontendDirectory, stdio: "inherit" },
  );
  execFileSync(
    process.execPath,
    [
      nycCli,
      "report",
      "--temp-dir",
      mergedDirectory,
      "--report-dir",
      reportDirectory,
      "--extension",
      ".vue",
      "--reporter",
      "html",
      "--reporter",
      "lcovonly",
      "--reporter",
      "text",
    ],
    { cwd: frontendDirectory, stdio: "inherit" },
  );
}

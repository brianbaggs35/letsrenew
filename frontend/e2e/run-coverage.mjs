import { spawnSync } from "node:child_process";
import process from "node:process";

const result = spawnSync(process.platform === "win32" ? "playwright.cmd" : "playwright", ["test"], {
  env: { ...process.env, E2E_COVERAGE: "true" },
  shell: process.platform === "win32",
  stdio: "inherit",
});

if (result.error) throw result.error;
process.exitCode = result.status ?? 1;

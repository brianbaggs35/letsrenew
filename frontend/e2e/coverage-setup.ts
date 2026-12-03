import { mkdir, rm } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontendDirectory = fileURLToPath(new URL("..", import.meta.url));

export default async function globalSetup() {
  const coverageDirectory = resolve(frontendDirectory, "coverage/playwright");
  await rm(coverageDirectory, { recursive: true, force: true });
  await mkdir(resolve(coverageDirectory, "raw"), { recursive: true });
}

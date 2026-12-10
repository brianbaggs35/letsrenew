import { defineConfig, devices } from "@playwright/test";

const coverageEnabled = process.env.E2E_COVERAGE === "true";
// The mock remote machine the remote-machine spec browses (a real SSH and SFTP server).
const mockRemotePort = Number(process.env.E2E_MOCK_REMOTE_PORT ?? 2222);

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  reporter: "list",
  workers: 2,
  globalSetup: coverageEnabled ? "./e2e/coverage-setup.ts" : undefined,
  globalTeardown: coverageEnabled ? "./e2e/coverage-teardown.ts" : undefined,
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
  },
  webServer: [
    {
      command: coverageEnabled ? "npm run dev -- --strictPort" : "npm run dev",
      env: coverageEnabled ? { VITE_COVERAGE: "true" } : {},
      url: "http://127.0.0.1:5173",
      reuseExistingServer: !process.env.CI && !coverageEnabled,
      timeout: 30_000,
    },
    {
      command: `python3 ../backend/tests/ssh_stub_server.py ${mockRemotePort}`,
      port: mockRemotePort,
      reuseExistingServer: !process.env.CI,
      timeout: 30_000,
    },
  ],
});

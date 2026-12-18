import { defineConfig, devices } from "@playwright/test";

// Browser tests run against backend/e2e_stack.py: throwaway PostgreSQL/Redis containers,
// a worker and the built site on port 18182. Build first with `npm run build:e2e`.
// Set E2E_PYTHON to the backend interpreter (for example backend/venv/Scripts/python.exe).
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 20_000 },
  retries: process.env.CI ? 1 : 0,
  // On CI, "github" turns each failure into a check annotation, readable without the logs.
  reporter: process.env.CI ? [["list"], ["github"], ["html", { open: "never" }]] : "list",
  globalTeardown: "./e2e/teardown.ts",
  use: { baseURL: "http://127.0.0.1:18182", trace: "retain-on-failure", ...devices["Desktop Chrome"] },
  webServer: {
    command: `${process.env.E2E_PYTHON ?? "python"} e2e_stack.py`,
    cwd: "../backend",
    url: "http://127.0.0.1:18182/api/health",
    timeout: 180_000,
    reuseExistingServer: false,
    stdout: "pipe",
  },
});

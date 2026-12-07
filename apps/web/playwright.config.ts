import { defineConfig, devices } from "@playwright/test";

const databaseUrl =
  process.env.CLAWSTACK_E2E_DATABASE_URL ??
  "postgresql+psycopg://clawstack:clawstack-dev@127.0.0.1:5440/clawstack_web_e2e";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: "http://127.0.0.1:5174",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
    },
  ],
  webServer: [
    {
      command: `uv run python ../../scripts/reset_test_database.py ${databaseUrl} && uv run clawstack --config e2e/clawstack.toml serve --migrate`,
      url: "http://127.0.0.1:8765/readyz",
      env: { CLAWSTACK_DATABASE__URL: databaseUrl },
      reuseExistingServer: false,
      timeout: 60_000,
      stdout: "pipe",
    },
    {
      command: "pnpm exec vite --host 127.0.0.1 --port 5174 --strictPort",
      url: "http://127.0.0.1:5174",
      env: { CLAWSTACK_API_URL: "http://127.0.0.1:8765" },
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});

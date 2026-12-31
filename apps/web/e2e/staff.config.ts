import { defineConfig, devices } from "@playwright/test";

// Staff screens against contract mocks, on a production build. No API is needed.
export default defineConfig({
  testDir: ".",
  testMatch: "staff*.spec.ts",
  workers: 1,
  reporter: [["list"]],
  outputDir: "../test-results/staff",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://localhost:3120",
    contextOptions: { reducedMotion: "reduce" }, // axe must see settled colours, not a fade
  },
  webServer: {
    command: "pnpm exec next build && pnpm exec next start --port 3120",
    cwd: "..",
    url: "http://localhost:3120/staff/login",
    reuseExistingServer: false,
    timeout: 300_000,
  },
});

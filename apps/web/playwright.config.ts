import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  testIgnore: "applicant*", // these mock the API and start their own server: pnpm e2e:applicant
  fullyParallel: true,
  workers: 2,
  reporter: [["list"]],
  use: { baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3100", trace: "retain-on-failure" },
  projects: [
    // 360 px wide: the smallest applicant screen (UX-01)
    { name: "mobile", use: { ...devices["Pixel 5"], viewport: { width: 360, height: 760 } } },
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } } },
  ],
});

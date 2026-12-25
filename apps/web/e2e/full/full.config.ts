import { defineConfig, devices } from "@playwright/test";

/**
 * Journeys against the real API, worker and database (SDD 16.2). Start them first with `make dev`.
 * Each journey has its own application, so two can run at the same time.
 */
export default defineConfig({
  testDir: ".",
  outputDir: "../../test-results/full",
  fullyParallel: true,
  workers: 2,
  timeout: 180_000,
  expect: { timeout: 15_000 },
  reporter: [["list"]],
  use: {
    ...devices["Desktop Chrome"],
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3100",
    trace: "retain-on-failure",
    permissions: ["geolocation", "camera", "microphone", "clipboard-read", "clipboard-write"],
    geolocation: { latitude: 19.076, longitude: 72.8777, accuracy: 20 }, // Mumbai
    launchOptions: {
      args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
    },
  },
});

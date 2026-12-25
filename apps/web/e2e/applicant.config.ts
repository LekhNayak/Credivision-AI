import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

// Build first: pnpm build && pnpm exec playwright test -c e2e/applicant.config.ts
// The API is mocked in the browser, so nothing else has to run.
const PORT = 3110;

export default defineConfig({
  testDir: ".",
  testMatch: "applicant*.spec.ts",
  outputDir: "../test-results/applicant",
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 10_000 }, // the machine is shared with other builds
  reporter: [["list"]],
  use: {
    ...devices["Pixel 5"],
    viewport: { width: 360, height: 760 }, // the smallest applicant screen (UX-01)
    baseURL: `http://localhost:${PORT}`,
    locale: "en-IN",
    timezoneId: "Asia/Kolkata",
    contextOptions: { reducedMotion: "reduce" },
    geolocation: { latitude: 18.52, longitude: 73.86 },
    permissions: ["geolocation", "camera", "microphone", "clipboard-read", "clipboard-write"],
    launchOptions: {
      args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
    },
    trace: "retain-on-failure",
  },
  webServer: {
    command: `pnpm exec next start --port ${PORT}`,
    cwd: path.join(import.meta.dirname, ".."),
    url: `http://localhost:${PORT}`,
    timeout: 60_000,
    reuseExistingServer: false,
  },
});

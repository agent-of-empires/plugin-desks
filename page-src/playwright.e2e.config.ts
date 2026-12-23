import { defineConfig, devices } from "@playwright/test";

// The end-to-end run against a real aoe (scripts/e2e/rig.sh): `npm run e2e`. One rig, shared
// state, so one worker and a fixed order; each scenario has its own issue or PR in the fixture.
// Videos, screenshots and the HTML report go to ../e2e-artifacts (gitignored).
const webkit = !!process.env.E2E_WEBKIT;
const DESKTOP = { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } };
const IPHONE = { ...devices["iPhone 13"], browserName: "chromium" as const };
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  fullyParallel: false,
  timeout: 300_000,
  expect: { timeout: 15_000 },
  globalSetup: "./e2e/setup.ts",
  globalTeardown: "./e2e/teardown.ts",
  outputDir: "../e2e-artifacts/results",
  reporter: [["list"], ["html", { outputFolder: "../e2e-artifacts/report", open: "never" }]],
  use: { video: "on", trace: "retain-on-failure" },
  // the desk's first start, then the Build desk's projects, with the Review desk off; then the Review desk's, which turn
  // it on, and its orchestrator's lifecycle last (it restarts the orchestrators)
  projects: [
    { name: "project", testMatch: /e2e\/project\.spec\.ts$/, use: DESKTOP },
    { name: "desktop", testMatch: /e2e\/desktop\.spec\.ts$/, use: DESKTOP, dependencies: ["project"] },
    { name: "iphone", testMatch: /e2e\/phone\.spec\.ts$/, use: IPHONE, dependencies: ["desktop"] },
    ...(webkit ? [{ name: "iphone-webkit", testMatch: /e2e\/phone\.spec\.ts$/, use: devices["iPhone 13"], dependencies: ["iphone"] }] : []),
    { name: "review", testMatch: /e2e\/review\.spec\.ts$/, use: DESKTOP, dependencies: [webkit ? "iphone-webkit" : "iphone"] },
    { name: "review-iphone", testMatch: /e2e\/review-phone\.spec\.ts$/, use: IPHONE, dependencies: ["review"] },
    ...(webkit ? [{ name: "review-iphone-webkit", testMatch: /e2e\/review-phone\.spec\.ts$/, use: devices["iPhone 13"], dependencies: ["review-iphone"] }] : []),
    { name: "review-orchestrator", testMatch: /e2e\/review-orchestrator\.spec\.ts$/, use: DESKTOP,
      dependencies: [webkit ? "review-iphone-webkit" : "review-iphone"] },
    { name: "pictures", testMatch: /e2e\/pictures\.spec\.ts$/, use: DESKTOP, dependencies: ["review-orchestrator"] },
    { name: "attach", testMatch: /e2e\/attach\.spec\.ts$/, use: DESKTOP, dependencies: ["pictures"] },
    { name: "links", testMatch: /e2e\/links\.spec\.ts$/, use: DESKTOP, dependencies: ["attach"] },
    { name: "dictation", testMatch: /e2e\/dictation\.spec\.ts$/, use: DESKTOP, dependencies: ["links"] },
    { name: "dictation-iphone", testMatch: /e2e\/dictation\.spec\.ts$/, use: IPHONE, dependencies: ["dictation"] },
  ],
});

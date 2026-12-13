import { defineConfig, devices } from "@playwright/test";

// The end-to-end run against a real aoe (scripts/e2e/rig.sh): `npm run e2e`. One rig, shared
// state, so one worker and a fixed order; each scenario has its own PR in the fixture.
// Videos, screenshots and the HTML report go to ../e2e-artifacts (gitignored).
const webkit = !!process.env.E2E_WEBKIT;
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  fullyParallel: false,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  globalSetup: "./e2e/setup.ts",
  globalTeardown: "./e2e/teardown.ts",
  outputDir: "../e2e-artifacts/results",
  reporter: [["list"], ["html", { outputFolder: "../e2e-artifacts/report", open: "never" }]],
  use: { video: "on", trace: "retain-on-failure" },
  projects: [
    { name: "desktop", testMatch: /desktop\.spec\.ts/, use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "iphone", testMatch: /phone\.spec\.ts/, use: { ...devices["iPhone 13"], browserName: "chromium" }, dependencies: ["desktop"] },
    ...(webkit ? [{ name: "iphone-webkit", testMatch: /phone\.spec\.ts/, use: { ...devices["iPhone 13"] }, dependencies: ["iphone"] }] : []),
    // last: it breaks the agent on purpose and leaves the orchestrator restarted
    {
      name: "orchestrator",
      testMatch: /orchestrator\.spec\.ts/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
      dependencies: webkit ? ["iphone-webkit"] : ["iphone"],
    },
  ],
});

import { defineConfig, devices } from "@playwright/test";

// The harness needs no server: tests/desk.spec.ts serves host.html and ../page/desk.html
// through page.route, with the host's sandbox policy on the page.
export default defineConfig({
  testDir: "tests",
  fullyParallel: true,
  reporter: [["list"]],
  use: { ...devices["Desktop Chrome"], baseURL: "http://desk.test" },
});

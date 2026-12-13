import { execFileSync } from "node:child_process";

export default async function teardown() {
  if (!process.env.E2E_KEEP) execFileSync("sh", ["../scripts/e2e/rig.sh", "down"], { stdio: "inherit" });
}

// Bring the rig up (unless E2E_REUSE=1). No desk is on yet: the desktop spec turns the Build
// desk on from the Desks page's chooser, as a new install does.
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";

export default async function setup() {
  mkdirSync("../e2e-artifacts/screenshots", { recursive: true });
  if (!process.env.E2E_REUSE) execFileSync("sh", ["../scripts/e2e/rig.sh", "up"], { stdio: "inherit" });
}

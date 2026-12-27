// Bring the rig up with no project, which project.spec.ts chooses. With E2E_REUSE=1 the rig is up: wait until its fake
// orchestrator has set the desk up, its instructions saved.
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { store } from "./rig";

export default async function setup() {
  mkdirSync("../e2e-artifacts/screenshots", { recursive: true });
  if (!process.env.E2E_REUSE) {
    execFileSync("sh", ["../scripts/e2e/rig.sh", "up"], { stdio: "inherit", env: { ...process.env, E2E_NO_PROJECT: "1" } });
    return;
  }
  const until = Date.now() + 180_000;
  for (;;) {
    try {
      const s = store();
      if (s.instructions) return;
    } catch {
      /* the worker has not written its store yet */
    }
    if (Date.now() > until) throw new Error("the fake orchestrator never set the desk up");
    await new Promise((r) => setTimeout(r, 1000));
  }
}

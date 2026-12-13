// Bring the rig up (unless E2E_REUSE=1) and wait until the fake orchestrator has set the fresh
// desk up: its instructions saved and acme/widgets watched.
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { REPO, store } from "./rig";

export default async function setup() {
  mkdirSync("../e2e-artifacts/screenshots", { recursive: true });
  if (!process.env.E2E_REUSE) execFileSync("sh", ["../scripts/e2e/rig.sh", "up"], { stdio: "inherit" });
  const until = Date.now() + 180_000;
  for (;;) {
    try {
      const s = store();
      if (s.instructions && (s.watch || []).includes(REPO)) return;
    } catch {
      /* the worker has not written its store yet */
    }
    if (Date.now() > until) throw new Error("the fake orchestrator never set the desk up");
    await new Promise((r) => setTimeout(r, 1000));
  }
}

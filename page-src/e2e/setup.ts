// Bring the rig up (unless E2E_REUSE=1) and wait until the fake orchestrator and review
// sessions have produced every scenario's card.
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { K, store } from "./rig";

export const CARDS = [17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 29, 33, 34].map((n) => K(n)).concat([K("s28"), K("i52"), K("m30"), K("ci")]);

export default async function setup() {
  mkdirSync("../e2e-artifacts/screenshots", { recursive: true });
  if (!process.env.E2E_REUSE) execFileSync("sh", ["../scripts/e2e/rig.sh", "up"], { stdio: "inherit" });
  const until = Date.now() + 240_000;
  for (;;) {
    let have: string[] = [];
    try {
      have = Object.keys(store().cards);
    } catch {
      /* the worker has not written its store yet */
    }
    const missing = CARDS.filter((k) => !have.includes(k));
    if (!missing.length) return;
    if (Date.now() > until) throw new Error(`the rig never produced ${missing.join(", ")}`);
    await new Promise((r) => setTimeout(r, 2000));
  }
}

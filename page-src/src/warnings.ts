// The warnings that need the maintainer, as the page's banner (components/Warnings.tsx): each
// shows only while its condition holds, worst first, with no dismiss.
import { arr, clock } from "./model";
import type { DeskIndex } from "./types";
import type { Desk } from "./useDesk";

export type WarningAction = { label: string; onClick: () => void; pending?: boolean; disabled?: boolean };

export interface Warning {
  key: string;
  /** the warning's line */
  text: string;
  detail?: string;
  /** higher is worse; the banner leads with the worst */
  severity: number;
  alert?: boolean;
  action?: WarningAction;
}

export function warningsOf(d: Desk): Warning[] {
  const { s } = d;
  const p = s.payload;
  const out: Warning[] = [];
  const f = p?.orch?.failure;
  const fix = f?.hint ? ` Fix: ${f.hint}.`.replace(/\.\.$/, ".") : "";
  if (p?.orch?.status === "blocked")
    out.push({
      key: `stopped:${f?.code || ""}:${f?.reason || p.orch.reason || ""}`,
      text: `Orchestrator stopped${f?.code ? `: ${f.code}` : ""}`,
      detail: `${f?.reason || p.orch.reason || "The orchestrator failed twice."}${fix} The orchestrator failed twice in a row, so no new one starts until you click Retry. The next orchestrator session removes the failed ones.`,
      severity: 5,
      alert: true,
      action: { label: "Retry", onClick: d.retryOrch, pending: !!s.busy.retry, disabled: d.ro || !s.connected },
    });
  else if (f)
    out.push({
      key: `failed:${f.code || ""}:${f.reason || ""}`,
      text: `Orchestrator session failed${f.code ? `: ${f.code}` : ""} · started a new one`,
      detail: `${f.reason || "No reason given."}${fix} If the new session fails the same way, the desk stops and waits for Retry. The new session removes the failed one.`,
      severity: 4,
      alert: true,
    });
  if (p?.orch?.status === "unavailable")
    out.push({
      key: `unavailable:${p.orch.reason || ""}`,
      text: p.ctx?.paused ? "Orchestrator unavailable" : "Orchestrator unavailable · retrying",
      detail: `${p.orch.reason || "No reason given"}.${p.orch.at ? " The page shows its last good state." : ""}`.replace(/\.\.$/, "."),
      severity: 4,
      alert: true,
    });
  for (const e of arr(p?.status?.readErrors))
    out.push({
      key: `read:${e.repo}:${e.reason}`,
      text: `GitHub read failed for ${e.repo}: ${e.reason}`,
      detail: e.detail || undefined,
      severity: 3,
      alert: true,
    });
  const q = p?.status?.github;
  if (q)
    out.push({
      key: `quota:${q.state}:${q.resetAt}`,
      text: `GitHub quota ${q.state === "low" ? "low" : "used up"}, next read at ${clock(q.resetAt)}`,
      detail: q.detail || undefined,
      severity: q.state === "low" ? 2 : 3,
    });
  const disk = p?.status?.disk;
  if (disk?.low)
    out.push({
      key: `disk:${disk.floorGB}`,
      text: `Disk low: ${disk.freeGB} GB free, no new sessions`,
      detail: `No session starts while the disk has under ${disk.floorGB} GB free. Each session's sandbox holds its build until it is purged; the orchestrator purges finished ones, and sessions start again once there is room.`,
      severity: 3,
      alert: true,
    });
  if (p?.ctx?.noProjects)
    out.push({
      key: `noprojects:${p.ctx.noProjects}`,
      text: p.ctx.noProjects,
      detail:
        "The desk reads the registered projects of the profile the aoe daemon serves, and watches those whose GitHub repository your gh login can read. Register one with aoe project add, or serve the profile that has them.",
      severity: 2,
    });
  if (s.err) out.push({ key: `page:${s.err}`, text: "Page error", detail: s.err, severity: 2 });
  return out.sort((a, b) => b.severity - a.severity);
}

/** The Desks Home's banner: the host limits every desk shares (the disk floor, GitHub's quota),
 *  and a page error. */
export function sharedWarnings(ix: DeskIndex | null, err: string): Warning[] {
  const out: Warning[] = [];
  const q = ix?.status?.github;
  if (q)
    out.push({
      key: `quota:${q.state}:${q.resetAt}`,
      text: `GitHub quota ${q.state === "low" ? "low" : "used up"}, next read at ${clock(q.resetAt)}`,
      detail: q.detail || "Every desk reads GitHub with the same quota; no desk reads until it resets.",
      severity: q.state === "low" ? 2 : 3,
    });
  const disk = ix?.status?.disk;
  if (disk?.low)
    out.push({
      key: `disk:${disk.floorGB}`,
      text: `Disk low: ${disk.freeGB} GB free, no new sessions on any desk`,
      detail: `No desk starts a session while the disk has under ${disk.floorGB} GB free. Every desk's sessions hold disk until they are purged; the orchestrators purge finished ones.`,
      severity: 3,
      alert: true,
    });
  if (err) out.push({ key: `page:${err}`, text: "Page error", detail: err, severity: 2 });
  return out.sort((a, b) => b.severity - a.severity);
}

// The warnings, each only while its condition holds, worst first, with no dismiss. One that needs
// the maintainer is a line of the page's banner; one that passes by itself has a `badge` and is a
// small badge beside the desk's status, with its text on the desk's own page (components/Warnings.tsx, DeskPage.tsx).
import type { Desk } from "./useDesk";

export type WarningAction = { label: string; /** it opens the orchestrator */ orch?: boolean; onClick: () => void; pending?: boolean; disabled?: boolean };

export interface Warning {
  key: string;
  /** the warning's line */
  text: string;
  detail?: string;
  /** higher is worse; the banner leads with the worst */
  severity: number;
  alert?: boolean;
  /** nothing to do about it: the few words of its badge, in place of a banner line */
  badge?: string;
  /** the setup on the desk's own page says it */
  setup?: boolean;
  action?: WarningAction;
}

/** With the disk almost full no desk takes an answer: over every page. */
export const diskFull = (left?: number): Warning[] =>
  left === undefined
    ? []
    : [
        {
          key: "disk-full",
          text: `The disk is almost full (${left} MB free), so Desks takes no answers right now.`,
          detail: "Your cards are safe, and what you type stays in its box. Free some space on the computer aoe runs on, and Desks goes on by itself.",
          severity: 5,
        },
      ];

export function warningsOf(d: Desk): Warning[] {
  const { s } = d;
  const p = s.payload;
  const out: Warning[] = [];
  const f = p?.orch?.failure;
  const fix = f?.hint ? ` Fix: ${f.hint}.`.replace(/\.\.$/, ".") : "";
  const step = p?.ctx?.step;
  const retry = { label: "Retry", onClick: () => void d.retryOrch(), pending: !!s.busy.retry, disabled: d.ro || !s.connected };
  const blocked = p?.orch?.status === "blocked";
  if (step?.state === "failed")
    out.push({
      key: `${blocked ? "stopped" : "failed"}:setup:${step.reason}`,
      text: `The orchestrator didn't start: ${step.reason}`,
      severity: 5,
      alert: true,
      setup: true,
      action: blocked ? retry : undefined,
    });
  else if (blocked)
    out.push({
      key: `stopped:${f?.code || ""}:${f?.reason || p?.orch?.reason || ""}`,
      text: `Orchestrator stopped${f?.code ? `: ${f.code}` : ""}`,
      detail: `${f?.reason || p?.orch?.reason || "The orchestrator failed twice."}${fix} The orchestrator failed twice in a row, so no new one starts until you click Retry. The next orchestrator session removes the failed ones.`,
      severity: 5,
      alert: true,
      action: retry,
    });
  else if (f)
    out.push({
      key: `failed:${f.code || ""}:${f.reason || ""}`,
      text: `Orchestrator session failed${f.code ? `: ${f.code}` : ""} · started a new one`,
      detail: `${f.reason || "No reason given."}${fix} If the new session fails the same way, the desk stops and waits for Retry. The new session removes the failed one.`,
      severity: 4,
      alert: true,
    });
  if (p?.orch?.status === "unavailable" && step?.state !== "failed")
    out.push({
      key: `unavailable:${p.orch.reason || ""}`,
      text: p.ctx?.paused ? "Orchestrator unavailable" : "Orchestrator unavailable · retrying",
      detail: `${p.orch.reason || "No reason given"}.${p.orch.at ? " The page shows its last good state." : ""}`.replace(/\.\.$/, "."),
      severity: 4,
      alert: true,
    });
  const sid = p?.orch?.session;
  // nothing to open while the split pane shows it
  const open = sid && s.pane.session !== sid ? { label: "Orchestrator", orch: true, onClick: () => d.openSession(sid) } : undefined;
  const stall = p?.orch?.stall;
  if (stall && sid && step?.state !== "failed") {
    out.push({
      key: `stall:${sid}:${stall.line}`,
      text: stall.kind === "quota" ? "Orchestrator stalled on a usage or billing limit" : "Orchestrator stalled on an error",
      detail: `Its pane shows: “${stall.line}”. It reads no events until it works again; ${
        stall.kind === "quota"
          ? "check the harness's subscription or usage, or wait for the limit to reset, then send it a line."
          : "open its session and retry the turn."
      }`,
      severity: 4,
      alert: true,
      action: open,
    });
  }
  // a stall says more than the prompt it stopped on
  if (p?.orch?.status === "waiting" && !stall)
    out.push({ key: "waiting", text: "The orchestrator shows a prompt and waits for your answer.", severity: 2, action: open });
  if (p?.orch?.status === "unsent")
    out.push({
      key: "unsent",
      text: p.orch.reason || "Your unsent text in the orchestrator is holding the desk's messages.",
      severity: 2,
      action: open,
    });
  const disk = p?.status?.disk;
  const inner = p?.status?.sandboxDisk;
  const both = disk?.low && inner?.low ? "2 disks low" : undefined; // one badge for the two; the details tell them apart
  if (disk?.low)
    out.push({
      key: `disk:${disk.floorGB}`,
      text: `Disk low: ${disk.freeGB} GB free, no new work sessions`,
      detail: `No work session starts with under ${disk.floorGB} GB free. The orchestrator purges finished ones, and work sessions start again by themselves once there is room.`,
      severity: 3,
      badge: both ?? `${disk.freeGB} GB free`,
    });
  if (inner?.low)
    out.push({
      key: `sandbox-disk:${inner.floorGB}`,
      text: `Sandbox disk low: ${inner.freeGB} GB free, no new sandboxed work sessions`,
      detail: `Sandboxes write to the disk of ${inner.runtime}'s virtual machine, and none starts with under ${inner.floorGB} GB free there. The Mac itself may still have room. The orchestrator purges finished sessions, and sandboxed ones start again by themselves once there is room.`,
      severity: 3,
      badge: both ?? `${inner.freeGB} GB free`,
    });
  if (p?.ctx?.noProjects && !step)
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

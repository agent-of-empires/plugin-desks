// The instructions' History: the last 50 versions (who, when, why), one at a time with its
// diff from the version before, and Restore (itself a new version; the orchestrator hears of
// it in its next turn).
import clsx from "clsx";
import { INSTRUCTIONS, when } from "../model";
import type { RulesVersion } from "../types";
import type { Desk } from "../useDesk";
import { Button, Chip, Note } from "./ui";

const WHAT: Record<string, string> = {
  edit: "Edited by hand",
  reset: "Reset to defaults",
};

export function RulesHistory({ d, className }: { d: Desk; className?: string }) {
  const ins = d.s.payload?.instructions;
  const list = ins?.history || [];
  const shown = ins?.version?.id ?? null;
  return (
    <aside aria-label="History" className={clsx("flex min-h-0 flex-col", className)}>
      <h3 className="m-0 flex-none px-1 pb-2 text-[13px] font-semibold text-text-primary">History</h3>
      {!list.length ? (
        <Note className="px-1">No changes yet. Each change is kept here, the last 50.</Note>
      ) : (
        <ol aria-label="Versions" className="m-0 min-h-0 flex-1 list-none space-y-1 overflow-y-auto overscroll-contain p-0 scroll-box">
          {list.map((v, i) => (
            <Version key={v.id} d={d} v={v} current={i === 0} open={shown === v.id} diff={shown === v.id ? ins?.version?.diff : undefined} />
          ))}
        </ol>
      )}
    </aside>
  );
}

function Version({ d, v, current, open, diff }: { d: Desk; v: RulesVersion; current: boolean; open: boolean; diff?: string }) {
  const busy = !!d.s.busy[INSTRUCTIONS];
  const who = v.by === "orchestrator" ? "Orchestrator" : "You";
  return (
    <li className={clsx("rounded-lg border", open ? "border-surface-600 bg-surface-850" : "border-transparent")}>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => d.showVersion(open ? null : v.id)}
        className="flex w-full cursor-pointer flex-col items-start gap-0.5 rounded-lg px-2 py-1.5 text-left hover:bg-surface-800 focus-visible:outline-2 focus-visible:outline-accent-500 tap:min-h-11"
      >
        <span className="flex w-full items-center gap-2 text-xs text-text-secondary">
          <span className="font-medium text-text-primary">{who}</span>
          <span>{when(v.at)}</span>
          {current && <Chip className="ml-auto">in use</Chip>}
        </span>
        <span className="text-[13px] text-text-primary [overflow-wrap:anywhere]">{v.why || WHAT[v.kind] || "Changed"}</span>
      </button>
      {open && (
        <div className="space-y-2 px-2 pb-2">
          {diff === undefined ? (
            <Note>Loading the change…</Note>
          ) : (
            <Diff text={diff} />
          )}
          {!current && !d.ro && (
            <Button small disabled={busy || !d.s.connected} onClick={() => d.restoreInstructions(v.id)}>
              Restore this version
            </Button>
          )}
        </div>
      )}
    </li>
  );
}

function Diff({ text }: { text: string }) {
  if (!text.trim()) return <Note>No change to the text.</Note>;
  return (
    <pre aria-label="Change" className="m-0 max-h-72 overflow-auto rounded-md border border-surface-700 bg-surface-950 py-1 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
      {text.split("\n").map((l, i) => (
        <div
          key={i}
          className={clsx(
            "px-2",
            l.startsWith("+") && "bg-status-running/12 text-text-primary",
            l.startsWith("-") && "bg-status-error/12 text-text-secondary line-through decoration-status-error/40",
            l.startsWith("@@") && "text-text-muted",
          )}
        >
          {l.startsWith("@@") ? "⋯" : l || " "}
        </div>
      ))}
    </pre>
  );
}

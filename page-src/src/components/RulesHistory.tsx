// The instructions' History: the last 50 versions (who, when, why), one at a time with its
// diff from the version before, and Restore (itself a new version; the orchestrator hears of
// it in its next turn).
import clsx from "clsx";
import { INSTRUCTIONS, changedBy, when } from "../model";
import type { RulesVersion } from "../types";
import type { Desk } from "../useDesk";
import { Button, Chip, Note } from "./ui";

const WHAT: Record<string, string> = {
  approved: "Approved",
  edit: "Edited by hand",
  reset: "Reset to defaults",
};

export function RulesHistory({ d, className }: { d: Desk; className?: string }) {
  const ins = d.s.payload?.instructions;
  const list = ins?.history || [];
  const shown = ins?.version?.id ?? null;
  return (
    <aside aria-label="History" className={clsx("flex min-h-0 flex-col", className)}>
      <h3 className="m-0 flex-none px-1 pb-2 text-note font-semibold text-text-primary">History</h3>
      {!list.length ? (
        <Note className="px-1">No changes yet. Each change is kept here, the last 50.</Note>
      ) : (
        <ol aria-label="Versions" className="m-0 min-h-0 flex-1 list-none space-y-1 overflow-y-auto overscroll-contain p-0 scroll-box scroll-end">
          {list.map((v, i) => (
            <Version key={v.id} d={d} v={v} current={i === 0} open={shown === v.id} />
          ))}
          <li>
            <Note className="px-2 pt-1">
              A desk command is what the orchestrator saves with. Any other agent on this machine can run it too, and the desk
              cannot tell which did.
            </Note>
          </li>
        </ol>
      )}
    </aside>
  );
}

function Version({ d, v, current, open }: { d: Desk; v: RulesVersion; current: boolean; open: boolean }) {
  const ins = d.s.payload?.instructions;
  const diff = open ? ins?.version?.diff : undefined;
  const busy = !!d.s.busy[INSTRUCTIONS];
  const who = changedBy(v).replace(/^./, (c) => c.toUpperCase());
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
        <span className="text-note text-text-primary [overflow-wrap:anywhere]">{v.why || WHAT[v.kind] || "Changed"}</span>
      </button>
      {open && (
        <div className="space-y-2 px-2 pb-2">
          {diff === undefined ? (
            <Note>Loading the change…</Note>
          ) : (
            <Diff text={diff} />
          )}
          <div className="flex flex-wrap gap-2 pt-2 empty:hidden">
            {ins?.version?.before && !ins.shows && !d.ro && (
              <Button small disabled={!d.s.connected} onClick={() => d.showVersion(v.id, true)}>
                Show the text before
              </Button>
            )}
            {!current && !d.ro && (
              <Button small disabled={busy || !d.s.connected} onClick={() => d.restoreInstructions(v.id)}>
                Restore this version
              </Button>
            )}
          </div>
        </div>
      )}
    </li>
  );
}

/** `whole`: as long as it is, with no scrolling of its own. */
export function Diff({ text, whole }: { text: string; whole?: boolean }) {
  if (!text.trim()) return <Note>No change to the text.</Note>;
  return (
    <pre aria-label="Change" className={clsx("m-0 rounded-md border border-surface-700 bg-surface-950 py-1 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]", !whole && "max-h-72 overflow-auto")}>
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

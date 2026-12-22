// The desk home: what is beside the list when no card is open, and what the page opens to when nothing
// needs you. What happened last, what ended lately and what is set aside; what is in progress is in the
// list. Warnings are the page's banner, above it. A phone has none: its list is the home.
import clsx from "clsx";
import { CircleCheck, Inbox } from "lucide-react";
import type { ReactNode } from "react";
import { age, arr, dueText, homeOf, noteOf, oneRepo, refOf, titleOf } from "../model";
import { quietLine } from "../quietLines";
import type { Item, Payload } from "../types";
import type { Desk } from "../useDesk";
import { SetUp } from "./SetUp";
import { Button, UnparkButton } from "./ui";

const ROW =
  "block w-full cursor-pointer border-t border-surface-700 px-3 py-2 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500";

function Box({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <section aria-label={title} className="overflow-hidden rounded-xl border border-surface-700 bg-surface-900">
      <h3 className="m-0 px-3 py-2.5 text-note font-semibold text-text-primary">
        {title}
        {count !== undefined && <span className="ml-1.5 font-mono font-normal text-text-muted">{count}</span>}
      </h3>
      <ul className="m-0 list-none p-0">{children}</ul>
    </section>
  );
}

/** The item beside the list, which leaves a repository out that is the same everywhere. */
const Ref = ({ d, it }: { d: Desk; it: Item }) => (
  <b className="max-w-[9rem] flex-none truncate font-mono text-xs font-medium text-text-secondary">{it.num && oneRepo(d.s.payload!) ? `#${it.num}` : refOf(it)}</b>
);

function BoxRow({ d, it, end, note, unpark }: { d: Desk; it: Item; end?: ReactNode; note?: string; unpark?: boolean }) {
  return (
    <li className="flex items-center gap-1">
      <button type="button" aria-label={`${refOf(it)} ${titleOf(it)}`} onClick={() => d.dispatch({ type: "select", key: it.key, view: true })} className={clsx(ROW, "min-w-0 flex-1")}>
        <span className="flex items-center gap-2 text-note">
          <Ref d={d} it={it} />
          <span className="min-w-0 flex-1 truncate text-text-primary">{titleOf(it)}</span>
          {end && <span className="flex-none text-xs text-text-secondary">{end}</span>}
        </span>
        {note && <span className="mt-0.5 block truncate text-xs text-text-secondary">{note}</span>}
      </button>
      {unpark && <UnparkButton d={d} k={it.key} className="mr-3 flex-none" />}
    </li>
  );
}

function Latest({ d, p }: { d: Desk; p: Payload }) {
  const works = new Set(arr(p.sessions).filter((x) => x.live).map((x) => x.key));
  const items = new Map(arr(p.items).map((it) => [it.key, it]));
  const rows = arr(p.latest).flatMap((x) => (items.has(x.key) ? [{ ...x, it: items.get(x.key)! }] : []));
  if (!rows.length) return null;
  return (
    <Box title="Latest">
      {rows.map(({ key, at, by, text, it }) => (
        <li key={`${key} ${at} ${text}`}>
          <button type="button" aria-label={`${refOf(it)} ${titleOf(it)}: ${text}`} onClick={() => d.dispatch({ type: "select", key, view: true })} className={ROW}>
            <span className="flex items-center gap-2 text-xs text-text-secondary">
              <span
                data-live={works.has(key)}
                title={works.has(key) ? "Its session works" : undefined}
                className={clsx("size-2 flex-none rounded-full", works.has(key) ? "bg-status-running" : "bg-surface-600")}
              />
              <Ref d={d} it={it} />
              <span className="min-w-0 flex-1 truncate">{titleOf(it)}</span>
              <span className="flex-none text-text-muted tabular-nums">{age(at)}</span>
            </span>
            <span className="mt-0.5 line-clamp-2 pl-4 text-note text-text-primary">
              {by === "you" && <span className="text-text-secondary">You: </span>}
              {text}
            </span>
          </button>
        </li>
      ))}
    </Box>
  );
}

export function HomeView({ d }: { d: Desk }) {
  const p = d.s.payload!;
  const h = homeOf(p);
  const calm = !h.need.length;
  const aside = ([["Waiting", h.waiting], ["Queued", h.queued], ["Parked", h.parked]] as const).flatMap(([end, items]) => items.map((it) => ({ it, end })));
  const way = [...h.late, ...h.sent, ...h.stages.flatMap((sg) => sg.items)];
  const stage = (it: Item) => (it.state === "answered" ? "Sent" : h.stages.find((sg) => sg.items.includes(it))?.label || it.stage);
  const nothing = calm && !p.ctx?.setup && !way.length && !aside.length && !h.done.length;
  return (
    <main aria-label="Desk home" className="scroll-box @container min-h-0 min-w-0 flex-1 space-y-3 px-0.5 pb-4">
      <header data-home={calm ? "clear" : "need"} className="flex items-center gap-3 rounded-xl border border-surface-700 bg-surface-900 px-4 py-3">
        {calm ? <CircleCheck size={20} aria-hidden className="flex-none text-status-running" /> : <Inbox size={20} aria-hidden className="flex-none text-status-warning" />}
        <div className="min-w-0 flex-1">
          <h2 className="m-0 text-title font-semibold text-text-primary">{h.title}</h2>
          {nothing ? (
            <p data-empty className="m-0 pt-0.5 text-note text-text-secondary">
              Nothing here yet. Ask the orchestrator for new work.
            </p>
          ) : (
            <p className="m-0 pt-0.5 text-note text-text-secondary">{calm ? quietLine(d.s.quiet) : h.line}</p>
          )}
        </div>
        {!calm && (
          <Button main onClick={() => d.dispatch({ type: "select", key: h.need[0].key, view: true })} className="flex-none">
            Open the first
          </Button>
        )}
      </header>
      {p.ctx?.setup && <SetUp d={d} />}
      <div className="grid items-start gap-3 @[46rem]:grid-cols-[3fr_2fr]">
        <div className="grid gap-3 empty:hidden">
          {/* with the list hidden, it is nowhere else */}
          {d.s.layout.collapsed && way.length > 0 && (
            <Box title="In progress" count={way.length}>
              {way.map((it) => (
                <BoxRow key={it.key} d={d} it={it} end={h.late.includes(it) ? <span className="text-status-error-text">{dueText(it.due!.at, true)}</span> : stage(it)} note={noteOf(it)} />
              ))}
            </Box>
          )}
          <Latest d={d} p={p} />
        </div>
        <div className="grid gap-3 empty:hidden">
          {h.done.length > 0 && (
            <Box title="Ended lately" count={arr(d.g.done).length}>
              {h.done.map((it) => (
                <BoxRow key={it.key} d={d} it={it} note={it.result || (it.state === "dropped" ? "Dropped" : "Done")} />
              ))}
            </Box>
          )}
          {aside.length > 0 && (
            <Box title="Set aside" count={aside.length}>
              {aside.map(({ it, end }) => (
                <BoxRow key={it.key} d={d} it={it} end={end} note={noteOf(it)} unpark={!!it.parked && end === "Parked" && !d.ro} />
              ))}
            </Box>
          )}
        </div>
      </div>
    </main>
  );
}

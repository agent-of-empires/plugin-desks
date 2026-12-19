// The desk home: what the right pane shows when no card is open, and what the page opens to
// when nothing needs you. What the desk is doing, what was sent to the orchestrator, what is in
// progress by stage, and what ended lately. Warnings are the page's banner, above it.
import clsx from "clsx";
import { ChevronLeft, CircleCheck, Inbox } from "lucide-react";
import type { ReactNode } from "react";
import { arr, deskStatus, dueText, homeOf, noteOf, refOf, titleOf } from "../model";
import type { Item } from "../types";
import type { Desk } from "../useDesk";
import { SetUp } from "./SetUp";
import { Button } from "./ui";

function Group({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-1">
      <h3 className="m-0 px-2 text-xs font-medium text-text-secondary">
        {title}
        {count !== undefined && <span className="ml-1.5 font-mono text-text-muted">{count}</span>}
      </h3>
      <ul className="m-0 list-none space-y-px p-0">{children}</ul>
    </section>
  );
}

function Row({ d, it, meta }: { d: Desk; it: Item; meta: ReactNode }) {
  return (
    <li>
      <button
        type="button"
        aria-label={`${refOf(it)} ${titleOf(it)}`}
        onClick={() => d.dispatch({ type: "select", key: it.key, view: true })}
        className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11"
      >
        <b className="max-w-[9rem] flex-none truncate font-mono text-xs font-medium text-text-secondary tabular-nums">{refOf(it)}</b>
        <span className="min-w-0 flex-1 truncate text-[13px] text-text-primary">{titleOf(it)}</span>
        <span className="max-w-[45%] flex-none truncate text-xs text-text-muted">{meta}</span>
      </button>
    </li>
  );
}

export function HomeView({ d, className }: { d: Desk; className?: string }) {
  const p = d.s.payload;
  const h = homeOf(p);
  const st = deskStatus(p);
  const open = (key: string) => d.dispatch({ type: "select", key, view: true });
  const calm = !h.need.length;
  const aside = ([["Waiting", h.waiting], ["Queued", h.queued], ["Parked", h.parked]] as const).filter(([, items]) => items.length);
  const nothing = !h.sent.length && !h.late.length && !h.stages.length && !aside.length && !h.done.length;
  return (
    <main
      aria-label="Desk home"
      className={clsx(
        "card-shadow flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900",
        className,
      )}
    >
      <div className="hidden flex-none items-center gap-2 border-b border-surface-700 px-2 py-1.5 phone:flex">
        <Button small onClick={() => d.dispatch({ type: "view", view: "list" })} aria-label="All cards">
          <ChevronLeft size={15} aria-hidden />
          Cards
        </Button>
      </div>
      <div className="scroll-box min-h-0 flex-1 space-y-5 px-5 py-5 max-sm:px-3 max-sm:py-4">
        <header className="flex items-start gap-3" data-home={calm ? "clear" : "need"}>
          <span
            aria-hidden
            className={clsx(
              "mt-0.5 grid size-9 flex-none place-items-center rounded-full",
              calm ? "bg-status-running/12 text-status-running" : "bg-status-warning/12 text-status-warning",
            )}
          >
            {calm ? <CircleCheck size={18} /> : <Inbox size={18} />}
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="m-0 text-base font-semibold text-text-primary">{h.title}</h2>
            <p className="m-0 mt-0.5 text-[13px] text-text-secondary">{h.line}</p>
            <p className="m-0 mt-1 text-xs text-text-secondary">
              {st.label}
              {st.sub ? `${st.sub.startsWith("since") ? " " : ", "}${st.sub}` : ""}.
            </p>
          </div>
          {!calm && (
            <Button main onClick={() => open(h.need[0].key)} className="flex-none">
              Open the first
            </Button>
          )}
        </header>
        {p?.ctx?.setup ? (
          <SetUp d={d} />
        ) : nothing ? (
          <p data-empty className="m-0 px-2 text-[13px] text-text-secondary">
            Nothing here yet. Ask the orchestrator for new work.
          </p>
        ) : (
          <>
            {h.sent.length > 0 && (
              <Group title="Sent to the orchestrator" count={h.sent.length}>
                {h.sent.map((it) => (
                  <Row key={it.key} d={d} it={it} meta={noteOf(it) || "Sent"} />
                ))}
              </Group>
            )}
            {h.late.length > 0 && (
              <Group title="Late" count={h.late.length}>
                {h.late.map((it) => (
                  <Row key={it.key} d={d} it={it} meta={<span className="text-status-error-text">{dueText(it.due!.at, true)}</span>} />
                ))}
              </Group>
            )}
            {h.stages.map((sg) => (
              <Group key={sg.id} title={sg.label} count={sg.items.length}>
                {sg.items.map((it) => (
                  <Row key={it.key} d={d} it={it} meta={noteOf(it)} />
                ))}
              </Group>
            ))}
            {aside.map(([title, items]) => (
              <Group key={title} title={title} count={items.length}>
                {items.map((it) => (
                  <Row key={it.key} d={d} it={it} meta={noteOf(it)} />
                ))}
              </Group>
            ))}
            {h.done.length > 0 && (
              <Group title="Ended lately" count={arr(d.g.done).length}>
                {h.done.map((it) => (
                  <Row key={it.key} d={d} it={it} meta={it.result || (it.state === "dropped" ? "Dropped" : "Done")} />
                ))}
              </Group>
            )}
          </>
        )}
      </div>
    </main>
  );
}

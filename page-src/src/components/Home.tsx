// The desk home: what the right pane shows when no card is open, and what the page opens to
// when nothing needs you. At a glance: what the desk is doing, what runs, what waits and on
// whom, and what was decided lately. Warnings are the page's banner, above it.
import clsx from "clsx";
import { ChevronLeft, CircleCheck, Inbox, SquareArrowOutUpRight } from "lucide-react";
import type { ReactNode } from "react";
import { age, deskStatus, did, homeOf, readLine, titleOf, type Run } from "../model";
import type { Card } from "../types";
import type { Desk } from "../useDesk";
import { SetUp } from "./SetUp";
import { Button } from "./ui";

const BUSY_LABEL: Record<string, string> = { working: "Posting", with_reviewer: "With the reviewer" };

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

/** One line: the number, the title, and what is known about it on the right. */
function Row({ num, title, meta, onClick, label }: { num: string; title: string; meta: ReactNode; onClick: () => void; label: string }) {
  return (
    <li>
      <button
        type="button"
        aria-label={label}
        onClick={onClick}
        className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11"
      >
        <b className="w-11 flex-none font-mono text-xs font-medium text-text-secondary tabular-nums">{num}</b>
        <span className="min-w-0 flex-1 truncate text-[13px] text-text-primary">{title}</span>
        <span className="max-w-[45%] flex-none truncate text-xs text-text-muted">{meta}</span>
      </button>
    </li>
  );
}

const numOf = (c: Card) => (c.kind === "ci" ? "CI" : `#${c.num}`);

export function HomeView({ d, className }: { d: Desk; className?: string }) {
  const p = d.s.payload;
  const h = homeOf(p);
  const st = deskStatus(p);
  const open = (key: string) => d.dispatch({ type: "select", key, view: true });
  const calm = !h.need.length;
  const nothing = !h.running.length && !h.busy.length && !h.waiting.length && !h.decided.length;
  const run = (r: Run) => (
    <Row
      key={r.id}
      num={r.num ? `#${r.num}` : ""}
      title={r.title}
      label={`${r.num ? `#${r.num} ` : ""}${r.title}: open the review session`}
      meta={
        <>
          {r.author && `${r.author} · `}
          {r.since ? `for ${age(r.since)}` : "running"}
          <SquareArrowOutUpRight size={11} aria-hidden className="ml-1 inline align-[-1px]" />
        </>
      }
      onClick={() => d.openSession(r.id)}
    />
  );
  return (
    <main
      aria-label="Desk home"
      className={clsx(
        "card-shadow flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900",
        className,
      )}
    >
      <div className="flex flex-none items-center gap-2 border-b border-surface-700 px-2 py-1.5 min-[720px]:hidden">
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
            <p className="m-0 mt-1 text-xs text-text-muted">
              <span className="text-text-secondary">
                {st.label}
                {st.sub ? `${st.sub.startsWith("since") ? " " : ", "}${st.sub}` : ""}.
              </span>{" "}
              {readLine(p)}
            </p>
          </div>
          {!calm && (
            <Button main onClick={() => open(h.need[0].key)} className="flex-none max-sm:hidden">
              Open the first
            </Button>
          )}
        </header>
        {!calm && (
          <Button main onClick={() => open(h.need[0].key)} className="w-full sm:hidden">
            Open the first
          </Button>
        )}
        {p?.ctx?.setup ? (
          <SetUp d={d} />
        ) : nothing ? (
          <p className="m-0 px-2 text-[13px] text-text-secondary">
            The orchestrator starts a review when a PR or issue needs one, and it shows here.
          </p>
        ) : (
          <>
            {(h.running.length > 0 || h.busy.length > 0) && (
              <Group title="In progress" count={h.running.length + h.busy.length}>
                {h.busy.map((c) => (
                  <Row
                    key={c.key}
                    num={numOf(c)}
                    title={titleOf(c)}
                    label={`${numOf(c)} ${titleOf(c)}: ${BUSY_LABEL[c.state || ""] || c.state}`}
                    meta={BUSY_LABEL[c.state || ""] || c.state}
                    onClick={() => open(c.key)}
                  />
                ))}
                {h.running.map(run)}
              </Group>
            )}
            {h.waiting.map((w) => (
              <Group key={w.reason} title={w.label} count={w.cards.length}>
                {w.cards.map((c) => (
                  <Row
                    key={c.key}
                    num={numOf(c)}
                    title={titleOf(c)}
                    label={`${numOf(c)} ${titleOf(c)}`}
                    meta={c.note || ""}
                    onClick={() => open(c.key)}
                  />
                ))}
              </Group>
            ))}
            {h.decided.length > 0 && (
              <Group title="Recently decided" count={h.decided.length}>
                {h.decided.map((c) => (
                  <Row
                    key={c.key}
                    num={numOf(c)}
                    title={titleOf(c)}
                    label={`${numOf(c)} ${titleOf(c)}`}
                    meta={c.result || (c.decision?.action ? did(c.decision) : "Decided")}
                    onClick={() => open(c.key)}
                  />
                ))}
              </Group>
            )}
          </>
        )}
      </div>
    </main>
  );
}

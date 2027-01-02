// The active card's session panes, in the card's context area: tabs for the panes the item has (the worker
// marks them in `panes`), filled by one page request (`desks.panes`, desk_core/panes.py) when the card opens.
// Plugin-owned panes: the page bridge can open a session in aoe's split pane, but not embed its side panels.
// Diff and terminal first, then agent status; only the panes of this item show. Its links are on the card itself.
import clsx from "clsx";
import { useEffect, useState, type KeyboardEvent } from "react";
import { arr } from "../model";
import type { Item, PaneId, SessionPanes } from "../types";
import type { Desk } from "../useDesk";

const TITLE: Record<PaneId, string> = { diff: "Diff", terminal: "Terminal", agent: "Agent" };
const REFRESH_MS = 10_000; // session state and terminal lines change without an item update: ask again this often
const ROLE: Record<string, string> = { work: "Work session", review: "Review session", job: "Session" };

function DiffPane({ d }: { d: NonNullable<SessionPanes["panes"]>["diff"] }) {
  if (!d) return null;
  return (
    <div data-pane="diff">
      <p data-pane-note className="m-0 pb-1.5 text-xs text-text-secondary">
        <span className="font-mono">{d.branch}</span> against <span className="font-mono">{d.base}</span>
      </p>
      {d.text ? (
        <pre
          aria-label="Diff"
          className="m-0 max-h-72 overflow-auto rounded-md border border-surface-700 bg-surface-950 py-1 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]"
        >
          {d.text.split("\n").map((l, i) => (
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
      ) : (
        <p className="m-0 text-note text-text-secondary">No changes on {d.branch} yet.</p>
      )}
      {d.note && <p className="m-0 pt-1.5 text-xs text-text-secondary">{d.note}</p>}
    </div>
  );
}

function TerminalPane({ t }: { t: NonNullable<SessionPanes["panes"]>["terminal"] }) {
  if (!t) return null;
  return (
    <div data-pane="terminal">
      <p data-pane-note className="m-0 pb-1.5 text-xs text-text-secondary">
        Session <span className="font-mono">{t.session.slice(0, 8)}</span>
        {t.status ? `: ${t.status}` : ""}
      </p>
      {t.text ? (
        <pre
          aria-label="Terminal"
          className="m-0 max-h-72 overflow-auto rounded-md border border-surface-700 bg-surface-950 px-2 py-1 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]"
        >
          {t.text}
        </pre>
      ) : (
        <p className="m-0 text-note text-text-secondary">{t.note || "The terminal shows nothing yet."}</p>
      )}
      {t.text && t.note && <p className="m-0 pt-1.5 text-xs text-text-secondary">{t.note}</p>}
    </div>
  );
}

function AgentPane({ a }: { a: NonNullable<SessionPanes["panes"]>["agent"] }) {
  if (!a) return null;
  const rows = a.sessions || [];
  return (
    <div data-pane="agent">
      <ul className="m-0 grid list-none gap-1.5 p-0 text-note">
        {rows.map((s) => (
          <li key={s.id} data-agent-session={s.id} className="flex min-w-0 flex-wrap items-baseline gap-x-2">
            <span className="text-text-primary">{ROLE[s.role || ""] || "Session"}</span>
            <span className="font-mono text-xs text-text-secondary">{s.id.slice(0, 8)}</span>
            {s.status && <span className="text-text-primary">{s.status}</span>}
            {s.state && s.state !== s.status && <span className="text-xs text-text-secondary">{s.state}</span>}
            {s.current && <span className="text-xs text-text-secondary">· this card</span>}
            {s.title && <span className="min-w-0 basis-full text-xs text-text-secondary">{s.title}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Panes({ d, c, className }: { d: Desk; c: Item; className?: string }) {
  const avail = c.panes || [];
  const count = avail.length;
  // the answer to the request for this card: its signature keeps an old card's answer and error from showing
  const [res, setRes] = useState<{ sig: string; data?: SessionPanes; failed?: string } | null>(null);
  const [pick, setPick] = useState<PaneId | null>(null);
  const fetch = d.panes;
  const desk = d.s.desk;
  const ro = d.ro;
  const connected = d.s.connected;
  const key = c.key;
  // a new card, a new session or a new update asks again
  const sig = `${key}|${c.session || ""}|${c.card?.n ?? ""}|${c.updatedAt || ""}`;
  useEffect(() => {
    if (!count || ro || !connected) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const ask = () => {
      fetch(desk, key).then(
        (got) => {
          if (!live) return;
          if (got?.ok === false) setRes({ sig, failed: got.error || "Couldn't read the session panes." });
          else setRes({ sig, data: got });
          timer = setTimeout(ask, REFRESH_MS);
        },
        () => {
          if (!live) return;
          setRes({ sig, failed: "Couldn't read the session panes." });
          timer = setTimeout(ask, REFRESH_MS);
        },
      );
    };
    // the worker owns the panes and they change without a page push: ask at once and again on a timer
    // eslint-disable-next-line react-you-might-not-need-an-effect/no-external-store-subscription
    ask();
    return () => {
      live = false;
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [fetch, desk, key, sig, ro, connected, count, c.session, c.card?.n, c.updatedAt]);
  if (!avail.length) return null;
  // a page that only reads can ask for none of them: it says what each session does, as the desk's rows have it
  if (ro) {
    const mine = arr(d.s.payload?.sessions).filter((x) => x.key === key).sort((a, b) => Number(!!a.archived) - Number(!!b.archived));
    return (
      <ul className={clsx("m-0 grid list-none gap-1 p-0 text-note text-text-secondary", className)}>
        {mine.slice(0, 3).map((x) => (
          <li key={x.id} data-session-state>
            {ROLE[x.role || ""] || "Session"}: {x.state}
          </li>
        ))}
      </ul>
    );
  }
  const mine = res?.sig === sig ? res : null;
  const data = mine?.data || null;
  const failed = mine?.failed || "";
  const panes = data?.panes || {};
  const shown = avail.filter((id) => panes[id]);
  const active = pick && shown.includes(pick) ? pick : shown[0];
  const tabs = shown.length > 0;
  const step = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!tabs || !active) return;
    const at = shown.indexOf(active);
    const to = e.key === "ArrowRight" ? (at + 1) % shown.length : e.key === "ArrowLeft" ? (at - 1 + shown.length) % shown.length : e.key === "Home" ? 0 : e.key === "End" ? shown.length - 1 : -1;
    if (to < 0) return;
    e.preventDefault();
    setPick(shown[to]);
    e.currentTarget.querySelector<HTMLButtonElement>(`[data-pane-tab="${shown[to]}"]`)?.focus();
  };
  return (
    <section aria-label="Session panes" data-panes className={clsx("min-w-0", className)}>
      <div role="tablist" aria-label="Session panes" onKeyDown={step} className="flex flex-wrap gap-1 border-b border-surface-700/70 pb-1.5">
        {shown.map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            data-pane-tab={id}
            id={`pane-tab-${c.key}-${id}`}
            aria-selected={id === active}
            aria-controls={`pane-${c.key}-${id}`}
            tabIndex={id === active ? 0 : -1}
            onClick={() => setPick(id)}
            className={clsx(
              "cursor-pointer rounded-md px-2 py-0.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-accent-500 tap:min-h-11 tap:px-3",
              id === active ? "bg-surface-700 text-text-primary" : "text-text-secondary hover:text-text-primary",
            )}
          >
            {TITLE[id]}
          </button>
        ))}
      </div>
      {failed && (
        <p role="alert" className="m-0 pt-1.5 text-xs text-status-error-text">
          {failed}
        </p>
      )}
      {!data && !failed && connected && <p className="m-0 pt-1.5 text-xs text-text-secondary">Loading the session panes…</p>}
      {active && (
        <div role="tabpanel" id={`pane-${c.key}-${active}`} aria-labelledby={`pane-tab-${c.key}-${active}`} className="min-w-0 pt-2">
          {active === "diff" && <DiffPane d={panes.diff} />}
          {active === "terminal" && <TerminalPane t={panes.terminal} />}
          {active === "agent" && <AgentPane a={panes.agent} />}
        </div>
      )}
    </section>
  );
}

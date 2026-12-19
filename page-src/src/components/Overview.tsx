// All: what waits for the maintainer on every desk, the longest waiting first, and the desks with what each is doing.
// The page starts here when there is more than one desk. On a wide frame what waits is a column, and beside it is
// what is in progress, a box per desk, or the card picked from the column.
import clsx from "clsx";
import { ChevronDown, ChevronRight, ChevronUp, CircleCheck, MessageSquare, Pause, Play, Plus, Sparkles, SquareArrowOutUpRight } from "lucide-react";
import { createElement, useState, type ReactNode } from "react";
import { markOf } from "../icons";
import { age, arr, askOf, DESK_WORDS, inAll, isShut, MANAGE, needText, pauseOf, refOf, selOf, titleOf } from "../model";
import { quietLine } from "../quietLines";
import type { DeskProgress, DeskRow, WaitingCard } from "../types";
import { useAsk } from "../useAsk";
import type { Desk } from "../useDesk";
import { useColumns, usePhone } from "../usePhone";
import { useScroll } from "../useScroll";
import { AskBox, AskSaid } from "./AskDesk";
import { Lane } from "./Lane";
import { DeskIcon, Pager } from "./Tabs";
import { Button, DueChip, Msg, Note } from "./ui";

/** The phone's frame round what waits: an edge in the colour of what needs the maintainer. */
const NEEDS =
  "relative overflow-hidden rounded-xl border border-status-warning/40 bg-surface-900 before:absolute before:inset-y-0 before:left-0 before:w-[3px] before:bg-status-warning before:content-['']";
/** With more than this waiting, the cards take the phone's screen and the desks' boxes start folded. */
const MANY = 4;
/** Jobs in a desk's box on a phone; the rest are a count, as they are on the desk. */
const PHONE_ROWS = 3;
const ROW =
  "block w-full cursor-pointer px-3 py-2 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11 tap:py-2.5";
/** The column's rows, as the card list draws its own. */
const FLAT =
  "block w-full cursor-pointer rounded-lg px-2 py-1.5 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11 tap:py-2.5";
const HERE = "bg-surface-800 text-text-bright shadow-[inset_2px_0_0_var(--color-session-active)]";
const FLAT_LIST = "m-0 list-none space-y-px p-0";
const DOT: Partial<Record<NonNullable<DeskRow["state"]>, string>> = {
  off: "bg-surface-600",
  held: "bg-status-error-text",
  stopped: "bg-status-error-text",
  setup: "bg-status-warning",
  waits: "bg-status-warning",
  paused: "bg-status-idle",
};

/** What a desk being designed needs the maintainer for. */
const DESIGN: Record<string, [(title: string) => string, string]> = {
  ready: [(t) => `Read the draft of the ${t}`, "It starts once you approve it"],
  asks: [(t) => `The designer of the ${t} waits`, "It shows a prompt in its session"],
  failed: [(t) => `The design of the ${t} stopped`, "Start over or drop it"],
};

/** What a desk itself needs the maintainer for. */
const ASKS: Partial<Record<NonNullable<DeskRow["state"]>, [(title: string) => string, string]>> = {
  setup: [(t) => `Set up the ${t}`, "It asks you a few questions, then starts"],
  stopped: [(t) => `The ${t} stopped`, "Its orchestrator failed twice: Retry on the desk"],
  waits: [(t) => `The ${t}'s orchestrator waits`, "It shows a prompt in its session"],
  held: [(t) => `The ${t} can't start`, "Its definition can't be used"],
};

// the card last scrolled into view: the one that opens by itself after an answer may be further down the column
let scrolled = "";

function Line({ first, second, end, onClick, disabled, flat, here, ...rest }: {
  first: ReactNode; second: ReactNode; end?: ReactNode; onClick: () => void; disabled?: boolean; "data-key"?: string; "data-asks"?: string;
  /** in the column of a wide frame */
  flat?: boolean;
  /** its card is the one beside it */
  here?: boolean;
}) {
  return (
    <li>
      <button
        type="button"
        disabled={disabled}
        onClick={onClick}
        ref={(el) => {
          const key = here && rest["data-key"];
          if (el && key && scrolled !== key) {
            scrolled = key;
            el.scrollIntoView?.({ block: "nearest" });
          }
        }}
        aria-current={here || undefined}
        className={flat ? clsx(FLAT, here ? HERE : "text-text-primary hover:bg-surface-900") : ROW}
        {...rest}
      >
        <span className={clsx("flex items-center gap-2 text-[13px]", !here && "text-text-primary")}>
          {first}
          {end}
        </span>
        <span className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-text-secondary">{second}</span>
      </button>
    </li>
  );
}

/** What waits for the maintainer: the desks that ask for something themselves, the designs, then the cards. */
function Waits({ d, flat, className }: { d: Desk; flat?: boolean; className: string }) {
  const { desks, waiting } = d.s;
  const rows = arr(desks?.rows);
  const of = new Map(rows.map((r) => [r.id, r]));
  const asking = rows.filter((r) => r.state && ASKS[r.state]);
  const designs = arr(desks?.designs).filter((x) => DESIGN[x.state]);
  // the rest: cards past what fits the page's entry, and desks on another part of the list
  const rest = (desks?.need || 0) - waiting.length - asking.length - designs.length;
  const open = flat && inAll(d.s) ? selOf(d.s).key : "";
  const name = (id: string) => of.get(id)?.title || id;
  const card = (c: WaitingCard) => (
    <Line
      key={`${c.desk}:${c.key}`}
      flat={flat}
      here={!!open && c.desk === d.s.desk && c.key === open}
      data-key={`${c.desk}:${c.key}`}
      disabled={isShut(d.s, c.desk)}
      onClick={() => d.dispatch({ type: "card", desk: c.desk, key: c.key, fromAll: true })}
      first={
        <>
          <b className="max-w-[7rem] flex-none truncate font-mono text-xs font-medium text-text-secondary tabular-nums">{refOf(c)}</b>
          <span title={flat ? titleOf(c) : undefined} className="min-w-0 flex-1 truncate font-medium">{titleOf(c)}</span>
        </>
      }
      end={c.at && <span title="How long it waits" className="flex-none text-xs text-text-muted tabular-nums">{age(c.at)}</span>}
      second={
        <>
          <DeskIcon name={of.get(c.desk)?.icon} size={13} />
          <span className="max-w-[45%] flex-none truncate">{name(c.desk)}</span>
          {c.ask && <span className="min-w-0 truncate">· {c.ask}</span>}
        </>
      }
    />
  );
  return (
    <ul aria-label="Needs you" className={className}>
      {asking.map((r) => (
        <Line
          key={r.id}
          flat={flat}
          data-asks={r.id}
          disabled={isShut(d.s, r.id)}
          onClick={() => d.openDesk(r.id)}
          first={
            <>
              {createElement(markOf(DESK_WORDS[r.state!].mark!), { size: 14, "aria-hidden": true, className: "flex-none text-status-warning" })}
              <span className="min-w-0 flex-1 truncate font-medium">{ASKS[r.state!]![0](r.title)}</span>
            </>
          }
          second={
            <>
              <DeskIcon name={r.icon} size={13} />
              <span className="min-w-0 truncate" title={r.why}>{r.why || ASKS[r.state!]![1]}</span>
            </>
          }
        />
      ))}
      {designs.map((x, i) => (
        <Line
          key={i}
          flat={flat}
          data-asks="design"
          disabled={d.ro}
          onClick={() => d.openDesk(MANAGE)}
          first={
            <>
              <Sparkles size={14} aria-hidden className="flex-none text-status-warning" />
              <span className="min-w-0 flex-1 truncate font-medium">{DESIGN[x.state][0](x.title)}</span>
            </>
          }
          second={
            <>
              <DeskIcon name={x.icon} size={13} />
              {DESIGN[x.state][1]}
            </>
          }
        />
      ))}
      {waiting.map(card)}
      {rest > 0 && <li data-rest className={clsx("py-2 text-xs text-text-secondary", flat ? "px-2" : "px-3")}>+{rest} more on the desks</li>}
    </ul>
  );
}

const StateDot = ({ r }: { r: DeskRow }) => (
  <span aria-hidden className={clsx("size-2 flex-none rounded-full", (r.state && DOT[r.state]) || "bg-status-running")} />
);

/** A desk's state in a word. */
function StateWord({ r }: { r: DeskRow }) {
  const w = r.state && DESK_WORDS[r.state];
  return <span className={clsx("flex-none text-xs", w?.waits ? "text-status-warning" : "text-text-secondary")}>{w?.word || "Idle"}</span>;
}

/** Under a desk's buttons: why its session did not open, the box for a question, and what became of the last one. */
function OrchSays({ d, r, box }: { d: Desk; r: DeskRow; box: boolean }) {
  const { orch } = useAsk(d, r.id, "list");
  const err = orch && !box && d.s.msgs[`open:${orch}`];
  return (
    <>
      {err && (
        <p role="alert" className="m-0 px-3 pb-2 text-xs text-status-error-text">
          {err}
        </p>
      )}
      {box && <AskBox d={d} desk={r.id} close={() => d.dispatch({ type: "asking", at: null })} className="px-3 pt-1 pb-3" />}
      <AskSaid d={d} desk={r.id} className="px-3 pb-2" />
    </>
  );
}

/** A desk's own button (`children`) and beside it the one that asks its orchestrator something, with the box for it
 *  under them. `at` is the desk's place in the list, which is its key (App.tsx). */
function WithOrch({ d, r, at, children }: { d: Desk; r: DeskRow; at: number; children: ReactNode }) {
  const phone = usePhone();
  const { act, asks, name, open } = useAsk(d, r.id, "list");
  const shown = asks && !phone && open === "list";
  const key = !phone && at < 9 ? String(at + 1) : undefined;
  const label = `${asks ? "Ask" : "Open"} the ${name}`;
  return (
    <div className="@container">
      <div className="flex items-center">
        {children}
        {act && (
          <Button
            small
            data-orch={r.id}
            aria-expanded={asks && !phone ? shown : undefined}
            aria-label={label}
            aria-keyshortcuts={key}
            title={key ? `${label} ( ${key} )` : label}
            onClick={act}
            className="mr-2 ml-1 tap:border-transparent tap:bg-transparent"
          >
            <MessageSquare size={14} aria-hidden />
            <span className="hidden @md:inline">{asks ? "Ask" : "Orchestrator"}</span>
          </Button>
        )}
      </div>
      <OrchSays d={d} r={r} box={shown} />
    </div>
  );
}

const ACTION = "min-w-0 flex-1 px-2! tap:px-2!";

/** The phone's row under a desk's box: ask, open its session, pause or resume. Pause asks first, and puts Cancel where
 *  the finger just was; a desk that is off, not set up or stopped has what it needs on its own page. */
function DeskActions({ d, r }: { d: Desk; r: DeskRow }) {
  const [confirm, setConfirm] = useState(false);
  const phone = usePhone();
  const { act, asks, name, orch, open } = useAsk(d, r.id, "list");
  const shown = asks && !phone && open === "list";
  const { paused, can, busy, refused } = pauseOf(d.s, r.id);
  if (!act && !orch) return null;
  return (
    <div data-actions={r.id} className="border-t border-surface-700">
      {confirm && can && !paused ? (
        <div data-confirm className="p-2">
          <p className="m-0 px-1 pb-2 text-xs text-text-secondary">
            Pause the {r.title}? Its orchestrator gets no turns and starts no sessions until you resume it. Your answers wait.
          </p>
          <div className="flex gap-2">
            <Button
              small
              className={ACTION}
              onClick={() => {
                setConfirm(false);
                void d.setPaused(true, r.id);
              }}
            >
              Pause desk
            </Button>
            <Button small className={ACTION} onClick={() => setConfirm(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex gap-2 p-2">
          {asks && (
            <Button small data-orch={r.id} aria-label={`Ask the ${name}`} aria-expanded={phone ? undefined : shown} onClick={act} className={ACTION}>
              <MessageSquare size={14} aria-hidden />
              Ask
            </Button>
          )}
          {orch && (
            <Button small aria-label={`Open the ${name}'s session`} onClick={() => d.openSession(orch)} className={ACTION}>
              <SquareArrowOutUpRight size={14} aria-hidden />
              Open session
            </Button>
          )}
          {can && (
            <Button
              small
              aria-label={`${paused ? "Resume" : "Pause"} the ${r.title}`}
              pending={busy ? "sending" : false}
              disabled={!d.s.connected}
              onClick={() => (paused ? void d.setPaused(false, r.id) : setConfirm(true))}
              className={ACTION}
            >
              {!busy && (paused ? <Play size={14} aria-hidden /> : <Pause size={14} aria-hidden />)}
              {paused ? "Resume" : "Pause"}
            </Button>
          )}
        </div>
      )}
      {refused && <Msg className="px-3 pb-2">{refused}</Msg>}
      <OrchSays d={d} r={r} box={shown} />
    </div>
  );
}

/** The phone's and the narrow frame's: what waits in a frame of its own, and under it a box per desk. */
export function Overview({ d, className }: { d: Desk; className?: string }) {
  const { desks, progress } = d.s;
  const ref = useScroll<HTMLDivElement>("all");
  const need = desks?.need || 0;
  const rows = arr(desks?.rows);
  return (
    <main ref={ref} aria-label="All desks" className={clsx("scroll-box scroll-end min-h-0 min-w-0 flex-1", className)}>
      <div className="mx-auto max-w-[820px] px-3 pt-4 pb-8 max-sm:px-2 max-sm:pt-2">
        {need > 0 ? (
          <section data-needs className={NEEDS}>
            <h2 className="m-0 border-b border-status-warning/25 bg-status-warning/10 py-2.5 pr-3 pl-4 text-[15px] font-semibold text-text-primary">
              {needText(need)}
            </h2>
            <Waits d={d} className="m-0 list-none divide-y divide-surface-700 p-0 pl-[3px]" />
          </section>
        ) : (
          <section data-calm className="flex items-center gap-3 rounded-xl border border-surface-700 bg-surface-900 px-3 py-3">
            <CircleCheck size={20} aria-hidden className="flex-none text-status-running" />
            <div className="min-w-0">
              <h2 className="m-0 text-[15px] font-semibold text-text-primary">{needText(0)}</h2>
              <Note className="pt-0.5">{quietLine(d.s.quiet)}</Note>
            </div>
          </section>
        )}
        {d.s.line && <Lane d={d} line={d.s.line} className="mt-4" />}
        <h3 className="mt-5 mb-1.5 px-1.5 text-xs font-medium text-text-secondary">Desks</h3>
        <ul aria-label="Desks" className="m-0 flex list-none flex-col gap-3 p-0">
          {rows.map((r, at) => (
            <li key={r.id}>
              <DeskBox d={d} r={r} at={at} p={progress[r.id]} narrow={need > MANY ? "folds" : "open"} />
            </li>
          ))}
        </ul>
        {desks && <Pager d={d} list={desks} className="px-1.5 pt-2" />}
        <AddDesks d={d} className="mt-4" />
      </div>
    </main>
  );
}

const AddDesks = ({ d, small, className }: { d: Desk; small?: boolean; className?: string }) => (
  <Button small={small} className={className} disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
    <Plus size={14} aria-hidden />
    Add or manage desks
  </Button>
);

const SUB = "m-0 px-2 pb-1 text-xs font-medium text-text-secondary";
const Count = ({ n }: { n: number }) => <span className="ml-0.5 font-mono text-text-muted tabular-nums">{n}</span>;

/** The wide frame's: what waits in a column that stays, and beside it the picked card (`children`) or the progress. */
export function AllDesks({ d, children }: { d: Desk; children?: ReactNode }) {
  const ref = useScroll<HTMLElement>("all:waits");
  const need = d.s.desks?.need || 0;
  const card = inAll(d.s);
  return (
    <>
      <nav ref={ref} aria-label="What waits" className="scroll-box min-h-0 w-[clamp(17rem,29%,26rem)] flex-none px-1 pt-2 pb-2">
        <h2 className={SUB}>
          Needs you{" "}
          {need > 0 && <Count n={need} />}
        </h2>
        {need > 0 ? (
          <Waits d={d} flat className={FLAT_LIST} />
        ) : (
          <>
            <Note className="px-2 pt-1 text-[13px]">{needText(0)}.</Note>
            <Note className="px-2 pt-0.5 pb-1 text-[13px]">{quietLine(d.s.quiet)}</Note>
          </>
        )}
        {d.s.line && <Lane d={d} line={d.s.line} className="mx-1 mt-4" />}
        {card && (
          <>
            <h3 className={clsx(SUB, "mt-4")}>Desks</h3>
            <ul aria-label="Desks" className={FLAT_LIST}>
              {arr(d.s.desks?.rows).map((r, at) => (
                <li key={r.id}>
                  <WithOrch d={d} r={r} at={at}>
                    <button
                      type="button"
                      data-desk={r.id}
                      disabled={isShut(d.s, r.id)}
                      onClick={() => d.openDesk(r.id)}
                      className={clsx(FLAT, "flex! min-w-0 items-center gap-2 hover:bg-surface-900")}
                    >
                      <DeskIcon name={r.icon} size={13} className="text-text-secondary" />
                      <b title={r.title} className="min-w-0 truncate text-[13px] font-medium text-text-primary">{r.title}</b>
                      <StateDot r={r} />
                      <StateWord r={r} />
                      {!!r.way && <span className="ml-auto flex-none text-xs text-text-muted">{r.way} under way</span>}
                    </button>
                  </WithOrch>
                </li>
              ))}
            </ul>
          </>
        )}
        <AddDesks d={d} small className="mx-2 mt-4" />
      </nav>
      {children || <Progress d={d} />}
    </>
  );
}

/** What is in progress, a box per desk, dealt out over the columns so that a short box leaves no gap under it. */
function Progress({ d }: { d: Desk }) {
  const { desks, progress } = d.s;
  const ref = useScroll<HTMLElement>("all:progress");
  const rows = arr(desks?.rows);
  const n = Math.min(useColumns(), Math.max(1, rows.length));
  const way = rows.reduce((sum, r) => sum + (r.way || 0), 0);
  return (
    <main ref={ref} aria-label="All desks" className="scroll-box min-h-0 min-w-0 flex-1 px-1 pt-2 pb-4">
      <h2 className={SUB}>
        In progress{" "}
        {/* not all of them while the list shows a part of the desks */}
        {way > 0 && rows.length === desks?.total && <Count n={way} />}
      </h2>
      <div className="flex items-start gap-3">
        {Array.from({ length: n }, (_, i) => (
          <div key={i} className="flex min-w-0 flex-1 flex-col gap-3">
            {rows.filter((_, at) => at % n === i).map((r) => (
              <DeskBox key={r.id} d={d} r={r} at={rows.indexOf(r)} p={progress[r.id]} />
            ))}
          </div>
        ))}
      </div>
      {desks && <Pager d={d} list={desks} className="px-2 pt-3" />}
    </main>
  );
}

/** A desk: its state, what is in progress, and what it finished today. `narrow`: on a phone, with a row of actions, and
 *  it starts as its first line alone while many cards wait above it (`folds`). */
function DeskBox({ d, r, at, p, narrow }: { d: Desk; r: DeskRow; at: number; p?: DeskProgress; narrow?: "open" | "folds" }) {
  const [unfolded, setUnfolded] = useState<boolean>();
  const folds = narrow === "folds";
  // a key of the narrow frame opens the box for a question in here, and what became of it shows here too
  const { open: asking, sent, refused } = askOf(d.s, r.id);
  const whole = !folds || asking === "list" || (unfolded ?? (sent || !!refused));
  const rows = arr(p?.rows).slice(0, narrow ? PHONE_ROWS : undefined);
  const more = (r.way || 0) - rows.length;
  const late = r.late || 0;
  const done = p?.done;
  const doneMore = done ? done.n - done.titles.length : 0;
  const open = (
    <button
      type="button"
      data-desk={r.id}
      disabled={isShut(d.s, r.id)}
      onClick={() => d.openDesk(r.id)}
      className="flex w-full min-w-0 cursor-pointer items-center gap-2 px-3 py-2.5 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11"
    >
      <DeskIcon name={r.icon} size={14} className="text-text-secondary" />
      <b title={r.title} className="min-w-0 truncate text-[13px] font-semibold text-text-primary">{r.title}</b>
      <StateDot r={r} />
      <StateWord r={r} />
      {!narrow && <span className="ml-auto flex-none text-xs text-text-secondary">Open desk</span>}
      {narrow && !whole && !!r.way && (
        <span className="ml-auto flex-none text-xs text-text-muted">
          {late > 0 && <b className="font-medium text-status-error-text">{late} late · </b>}
          {r.way} under way
        </span>
      )}
      {narrow && !folds && <ChevronRight size={14} aria-hidden className="ml-auto flex-none text-text-muted" />}
    </button>
  );
  return (
    <section aria-label={r.title} data-box={r.id} className="overflow-hidden rounded-xl border border-surface-700 bg-surface-900">
      {narrow ? (
        <div className="flex items-center">
          {open}
          {folds && (
            <Button
              small
              aria-expanded={whole}
              aria-label={`${whole ? "Fold" : "Show"} the ${r.title}`}
              onClick={() => {
                setUnfolded(!whole);
                if (asking) d.dispatch({ type: "asking", at: null });
              }}
              className="w-9 border-transparent! bg-transparent! px-0! tap:w-11"
            >
              {whole ? <ChevronUp size={16} aria-hidden /> : <ChevronDown size={16} aria-hidden />}
            </Button>
          )}
        </div>
      ) : (
        <WithOrch d={d} r={r} at={at}>
          {open}
        </WithOrch>
      )}
      {whole && (rows.length > 0 || more > 0) && (
        <ul aria-label="In progress" className="m-0 list-none p-0">
          {rows.map((x) => (
            <li key={x.key} data-way={x.key} className="border-t border-surface-700 px-3 py-2">
              <span className="flex items-center gap-2 text-[13px]">
                <span
                  data-live={!!x.live}
                  title={x.live ? "Its session works" : "No session works on it now"}
                  className={clsx("size-2 flex-none rounded-full", x.live ? "bg-status-running" : "bg-surface-600")}
                >
                  {x.live && <span className="sr-only">Its session works: </span>}
                </span>
                <span title={x.title} className="min-w-0 flex-1 truncate font-medium text-text-primary">{x.title}</span>
                {x.late && <DueChip at={x.late} late />}
                {x.stage && <span className="max-w-[35%] flex-none truncate text-xs text-text-secondary">{x.stage}</span>}
              </span>
              {x.note && <span title={x.note} className="mt-0.5 block truncate text-xs text-text-secondary">{x.note}</span>}
            </li>
          ))}
          {more > 0 && (
            <li data-more-way className="border-t border-surface-700 px-3 py-2 text-xs text-text-secondary">
              {rows.length ? `+${more} more` : `${more} in progress`}
            </li>
          )}
        </ul>
      )}
      {whole && done && (
        <p data-done title={done.titles.join(", ")} className="m-0 truncate border-t border-surface-700 px-3 py-2 text-xs text-text-secondary">
          <b className="font-medium">Done today:</b> {done.titles.join(", ")}
          {doneMore > 0 && ` +${doneMore} more`}
        </p>
      )}
      {narrow && whole && <DeskActions d={d} r={r} />}
    </section>
  );
}

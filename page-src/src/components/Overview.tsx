// All: what waits for the maintainer on every desk, the longest waiting first, and the desks with what each is doing.
// The page starts here when there is more than one desk. On a wide frame what waits is a column, and beside it is the
// card open; with none waiting, what is in progress, one desk under the other.
import clsx from "clsx";
import { ChevronDown, ChevronUp, CircleCheck, Plus, Sparkles } from "lucide-react";
import { createElement, useState, type ReactNode } from "react";
import { markOf } from "../icons";
import { age, arr, askOf, besideOrch, DESK_WORDS, inAll, isShut, MANAGE, needText, refOf, selOf, titleOf } from "../model";
import { quietLine } from "../quietLines";
import type { DeskProgress, DeskRow, WaitingCard } from "../types";
import { useAsk } from "../useAsk";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { useScroll } from "../useScroll";
import { AskBox, AskSaid } from "./AskDesk";
import { Labels } from "./Labels";
import { MessageDesks } from "./MessageDesks";
import { OrchButton, OrchSaid } from "./OrchButton";
import { DeskIcon, Pager } from "./Tabs";
import { Button, DoneToday, DueChip, Note } from "./ui";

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

function Line({ first, second, end, onClick, disabled, flat, here, tabIndex, ...rest }: {
  first: ReactNode; second: ReactNode; end?: ReactNode; onClick: () => void; disabled?: boolean; "data-key"?: string; "data-asks"?: string;
  /** in the column of a wide frame */
  flat?: boolean;
  /** its card is the one beside it */
  here?: boolean;
  /** 0 for the tab stop of the column's rows */
  tabIndex?: number;
}) {
  return (
    <li>
      <button
        type="button"
        disabled={disabled}
        tabIndex={tabIndex}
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
        <span className={clsx("flex items-center gap-2 text-note", !here && "text-text-primary")}>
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
  // whether the open card is one of the rendered rows; if not, the first row keeps a tab stop
  const openRendered = !!open && waiting.some((c) => c.desk === d.s.desk && c.key === open);
  const name = (id: string) => of.get(id)?.title || id;
  const card = (c: WaitingCard, i: number) => (
    <Line
      key={`${c.desk}:${c.key}`}
      flat={flat}
      here={!!open && c.desk === d.s.desk && c.key === open}
      tabIndex={!flat || !open || (c.desk === d.s.desk && c.key === open) || (!openRendered && i === 0) ? 0 : -1}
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
          tabIndex={0}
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
          tabIndex={0}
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

/** A desk's state in a word, beside its orchestrator's button. */
function StateWord({ r, className }: { r: DeskRow; className?: string }) {
  const w = r.state && DESK_WORDS[r.state];
  return <span className={clsx("flex-none text-xs", w?.waits ? "text-status-warning" : "text-text-secondary", className)}>{besideOrch(w?.word || "Idle")}</span>;
}

// the desks can be at the foot of a long column: the box opens with its Send in sight
const intoView = (el: HTMLElement | null) => el?.scrollIntoView?.({ block: "nearest" });

/** Under a desk's line: the box for a question, and what became of the last one, and of the last press to its
 *  orchestrator. Beside a card that is over the card, always in view (App.tsx). */
function OrchSays({ d, r, box }: { d: Desk; r: DeskRow; box: boolean }) {
  return (
    <>
      {box && (
        <div ref={intoView}>
          <AskBox d={d} desk={r.id} close={() => d.dispatch({ type: "asking", at: null })} className="px-3 pt-1 pb-3" />
        </div>
      )}
      {!inAll(d.s) && <AskSaid d={d} desk={r.id} className="px-3 pb-2" />}
      {!inAll(d.s) && <OrchSaid d={d} desk={r.id} className="px-3 pb-2" />}
    </>
  );
}

/** The button in a desk's line that asks its orchestrator something. `keyed`: the key that does the same. */
function AskButton({ d, r, keyed, className }: { d: Desk; r: DeskRow; keyed?: string; className?: string }) {
  const phone = usePhone();
  const { act, name, open } = useAsk(d, r.id, "list");
  if (!act) return null;
  const label = `Ask the ${name}`;
  return (
    <Button
      small
      data-orch={r.id}
      aria-expanded={phone ? undefined : open === "list"}
      aria-label={label}
      aria-keyshortcuts={keyed}
      title={keyed ? `${label} ( ${keyed} )` : label}
      onClick={act}
      className={clsx("tap:border-transparent tap:bg-transparent", className)}
    >
      Ask
    </Button>
  );
}

/** A desk in a line, which opens it, and beside it the button that asks, with the box for it under them, and the one that
 *  opens its orchestrator. `at` is the desk's place in the list, which is its key while no card is open (App.tsx). */
function DeskLine({ d, r, at }: { d: Desk; r: DeskRow; at: number }) {
  const { asks, open } = askOf(d.s, r.id);
  return (
    <>
      <div className="@container flex items-center gap-1">
        <button
          type="button"
          data-desk={r.id}
          disabled={isShut(d.s, r.id)}
          onClick={() => d.openDesk(r.id)}
          className={clsx(FLAT, "flex! min-w-0 items-center gap-2 hover:bg-surface-900")}
        >
          <DeskIcon name={r.icon} size={13} className="text-text-secondary @max-[19rem]:hidden" />
          <b title={r.title} className="min-w-0 truncate text-note font-medium text-text-primary">{r.title}</b>
          <StateDot r={r} />
          <StateWord r={r} className="@max-[19rem]:sr-only" />
        </button>
        <AskButton d={d} r={r} keyed={at < 9 && !inAll(d.s) ? String(at + 1) : undefined} className="last:mr-2 @max-[19rem]:px-1.5!" />
        <OrchButton d={d} desk={r.id} any className="last:mr-2 @max-[19rem]:px-1.5!" />
      </div>
      <OrchSays d={d} r={r} box={asks && open === "list"} />
    </>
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
        <Labels d={d} className="mb-3" />
        {need > 0 ? (
          <section data-needs className={NEEDS}>
            <h2 className="m-0 border-b border-status-warning/25 bg-status-warning/10 py-2.5 pr-3 pl-4 text-title font-semibold text-text-primary">
              {needText(need)}
            </h2>
            <Waits d={d} className="m-0 list-none divide-y divide-surface-700 p-0 pl-[3px]" />
          </section>
        ) : (
          <section data-calm className="flex items-center gap-3 rounded-xl border border-surface-700 bg-surface-900 px-3 py-3">
            <CircleCheck size={20} aria-hidden className="flex-none text-status-running" />
            <div className="min-w-0">
              <h2 className="m-0 text-title font-semibold text-text-primary">{needText(0)}</h2>
              <Note className="pt-0.5">{quietLine(d.s.quiet)}</Note>
            </div>
          </section>
        )}
        <h3 className="mt-5 mb-1.5 px-1.5 text-xs font-medium text-text-secondary">Desks</h3>
        <ul aria-label="Desks" className="m-0 flex list-none flex-col gap-3 p-0">
          {rows.map((r) => (
            <li key={r.id}>
              <DeskBox d={d} r={r} p={progress[r.id]} folds={need > MANY} />
            </li>
          ))}
        </ul>
        {desks && <Pager d={d} list={desks} className="px-1.5 pt-2" />}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <AddDesks d={d} />
          <MessageDesks d={d} top />
        </div>
      </div>
    </main>
  );
}

const AddDesks = ({ d, small }: { d: Desk; small?: boolean }) => (
  <Button small={small} disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
    <Plus size={14} aria-hidden />
    Manage desks
  </Button>
);

/** The wide frame's: what waits in a column with the desks under it, and beside it the card (`children`). With nothing
 *  waiting the column is the page's head, and under it is the work. It stays the same element, so that a message being
 *  written in it stays open when a card comes. */
export function AllDesks({ d, children }: { d: Desk; children?: ReactNode }) {
  const need = d.s.desks?.need || 0;
  const calm = !need && !children;
  return (
    <div className={clsx("flex min-h-0 min-w-0 flex-1", calm ? "flex-col" : "gap-2")}>
      <nav
        aria-label="What waits"
        className={
          calm
            ? "mx-auto flex w-full max-w-[46rem] flex-none flex-wrap items-center justify-between gap-3 px-5 pt-10 pb-4"
            : "scroll-box min-h-0 w-[clamp(18rem,29%,26rem)] flex-none px-1 pt-2 pb-2 max-[720px]:w-full max-[720px]:not-has-data-ask-about:hidden" // folded, with a box open beside it or in it; not low, as over a keyboard
        }
      >
        <Labels d={d} className={calm ? "w-full" : "mb-3"} />
        {calm ? (
          <div>
            <h2 className="m-0 text-xl font-semibold text-text-primary">{needText(0)}</h2>
            <Note className="pt-1">{quietLine(d.s.quiet)}</Note>
          </div>
        ) : (
          <>
            <h2 className="m-0 px-2 pb-1 text-xs font-medium text-text-secondary">
              Needs you {need > 0 && <span className="ml-0.5 font-mono text-text-muted tabular-nums">{need}</span>}
            </h2>
            <Waits d={d} flat className="m-0 list-none space-y-px p-0" />
            {children && (
              <section aria-label="Desks" className="mt-4">
                <h3 className="m-0 px-2 pb-1 text-xs font-medium text-text-secondary">Desks</h3>
                {arr(d.s.desks?.rows).map((r, at) => (
                  <DeskLine key={r.id} d={d} r={r} at={at} />
                ))}
                {d.s.desks && <Pager d={d} list={d.s.desks} className="px-2 pt-2" />}
              </section>
            )}
          </>
        )}
        <div className={clsx("flex flex-wrap items-center gap-2", !calm && "mx-2 mt-4")}>
          <AddDesks d={d} small />
          <MessageDesks d={d} />
        </div>
      </nav>
      {children || <Work d={d} />}
    </div>
  );
}

/** What is worked on now, one desk under the other. */
function Work({ d }: { d: Desk }) {
  const { desks, progress } = d.s;
  const ref = useScroll<HTMLElement>("all:progress");
  return (
    <main ref={ref} aria-label="All desks" className="scroll-box min-h-0 min-w-0 flex-1">
      <div className="mx-auto max-w-[46rem] px-3 pt-2 pb-10">
        {arr(desks?.rows).map((r, at) => (
          <section key={r.id} aria-label={r.title} className="pb-5">
            <DeskLine d={d} r={r} at={at} />
            <Jobs r={r} p={progress[r.id]} line="py-1.5 pr-2 pl-7" />
            {progress[r.id]?.done && <DoneToday done={progress[r.id].done!} className="pt-1 pr-2 pl-7" />}
          </section>
        ))}
        {desks && <Pager d={d} list={desks} className="px-2 pt-2" />}
      </div>
    </main>
  );
}

/** What is in progress on a desk, a line per job. `line`: how a line looks. */
function Jobs({ r, p, max, line }: { r: DeskRow; p?: DeskProgress; max?: number; line: string }) {
  const rows = arr(p?.rows).slice(0, max);
  const more = (r.way || 0) - rows.length;
  if (!rows.length && more <= 0) return null;
  return (
    <ul aria-label="In progress" className="m-0 list-none p-0">
      {rows.map((x) => (
        <li key={x.key} data-way={x.key} className={line}>
          <span className="flex items-center gap-2 text-note">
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
        <li data-more-way className={clsx(line, "text-xs text-text-secondary")}>
          {rows.length ? `+${more} more` : `${more} in progress`}
        </li>
      )}
    </ul>
  );
}

/** The narrow frame's box of a desk: its state, what is in progress, what it finished today, and the button that asks.
 *  `folds`: it starts as its first line alone, while many cards wait above it. */
function DeskBox({ d, r, p, folds }: { d: Desk; r: DeskRow; p?: DeskProgress; folds: boolean }) {
  const [unfolded, setUnfolded] = useState<boolean>();
  // a key of the narrow frame opens the box for a question in here, and what became of it shows here too
  const phone = usePhone();
  const { asks, open: asking, sent, refused } = askOf(d.s, r.id);
  const whole = !folds || asking === "list" || (unfolded ?? (sent || !!refused));
  const late = r.late || 0;
  const done = p?.done;
  const open = (
    <button
      type="button"
      data-desk={r.id}
      disabled={isShut(d.s, r.id)}
      onClick={() => d.openDesk(r.id)}
      className="flex w-full min-w-0 cursor-pointer items-center gap-2 px-3 py-2.5 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11 phone:pr-0"
    >
      <DeskIcon name={r.icon} size={14} className="text-text-secondary" />
      <b title={r.title} className="min-w-0 truncate text-note font-semibold text-text-primary">{r.title}</b>
      <StateDot r={r} />
      <StateWord r={r} />
      {!whole && !!r.way && (
        <span className="ml-auto flex-none text-xs text-text-muted">
          {late > 0 && <b className="font-medium text-status-error-text">{late} late</b>}
          {/* a phone's line has no room for it beside the buttons */}
          <span className="phone:hidden">{late > 0 && " · "}{r.way} under way</span>
        </span>
      )}
    </button>
  );
  return (
    <section aria-label={r.title} data-box={r.id} className="overflow-hidden rounded-xl border border-surface-700 bg-surface-900">
      <div className="flex items-center">
        {open}
        <AskButton d={d} r={r} className="last:mr-1 tap:min-w-11 tap:px-2!" />
        <OrchButton d={d} desk={r.id} any className={clsx("tap:ml-0 tap:border-transparent tap:bg-transparent tap:px-1.5!", folds ? "ml-1" : "mx-1")} />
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
      {whole && <Jobs r={r} p={p} max={PHONE_ROWS} line="border-t border-surface-700 px-3 py-2" />}
      {whole && done && <DoneToday done={done} className="border-t border-surface-700 px-3 py-2" />}
      {whole && <OrchSays d={d} r={r} box={asks && !phone && asking === "list"} />}
    </section>
  );
}

// All: what waits for the maintainer on every desk, the longest waiting first, and the desks with what each is doing.
// The page starts here when there is more than one desk. On a wide frame what waits is a column, and beside it is the
// card open; else the page is one column at the left.
import clsx from "clsx";
import { ChevronDown, ChevronUp, Plus, Sparkles } from "lucide-react";
import { createElement, useState, type ReactNode } from "react";
import { markOf } from "../icons";
import { allNew, arr, askOf, DESK_WORDS, inAll, isShut, MANAGE, refOf, selOf, stateOf } from "../model";
import type { DeskProgress, DeskRow, WaitingCard } from "../types";
import { useAsk } from "../useAsk";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { useScroll } from "../useScroll";
import { AskBox, AskSaid } from "./AskDesk";
import { DeskList, type Handle } from "./DeskList";
import { Labels } from "./Labels";
import { MessageDesks } from "./MessageDesks";
import { Calm, CardRow, Dot, JobRow, Need, Needs, NeedsRow, type JobsAs } from "./Needs";
import { OrchButton, OrchSaid } from "./OrchButton";
import { COLUMN, PageHead } from "./PageHead";
import { State, Tile } from "./SetUp";
import { DeskIcon, Pager, RowState } from "./Tabs";
import { Button, DoneToday } from "./ui";

/** With more than this waiting, the cards take the phone's screen and the desks' boxes start folded. */
const MANY = 4;
/** Jobs in a desk's box on a phone; the rest are a count. */
const PHONE_ROWS = 3;
/** The line of a desk on a wide frame. */
const FLAT =
  "block w-full cursor-pointer rounded-lg px-2 py-1.5 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11 tap:py-2.5";
const dotOf = (r: DeskRow) => (r.need || stateOf(r)?.waits ? "needs" : r.state === "busy" || r.step === "starting" || (!r.state && r.live) ? "works" : "idle");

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

/** And while it is set up: it waits for nobody while its orchestrator starts. */
const STEP_ASKS: Partial<Record<NonNullable<DeskRow["step"]>, [(title: string) => string, string]>> = {
  ready: [(t) => `The ${t} is ready for your answers`, "It asks you a few questions, then starts"],
  failed: [(t) => `The ${t}'s orchestrator didn't start`, "Open the desk to see why"],
};
const asksOf = (r: DeskRow) => (r.step === "starting" ? undefined : (r.step && STEP_ASKS[r.step]) || (r.state && ASKS[r.state]));

/** What waits for the maintainer: the desks that ask for something themselves, the designs, then the cards. */
function Waits({ d }: { d: Desk }) {
  const { desks, waiting, wide } = d.s;
  const rows = arr(desks?.rows);
  const of = new Map(rows.map((r) => [r.id, r]));
  const asking = rows.filter(asksOf);
  const designs = arr(desks?.designs).filter((x) => DESIGN[x.state]);
  // the rest: cards past what fits the page's entry, and desks on another part of the list
  const rest = (desks?.need || 0) - waiting.length - asking.length - designs.length;
  const open = inAll(d.s) ? selOf(d.s).key : "";
  // whether the open card is one of the rendered rows; if not, the first row keeps a tab stop
  const openRendered = !!open && waiting.some((c) => c.desk === d.s.desk && c.key === open);
  const name = (id: string) => of.get(id)?.title || id;
  const card = (c: WaitingCard, i: number) => {
    const here = !!open && c.desk === d.s.desk && c.key === open;
    return (
      <CardRow
        key={`${c.desk}:${c.key}`}
        data-key={`${c.desk}:${c.key}`}
        c={c}
        num={refOf(c)}
        tip={wide}
        here={here}
        tabIndex={!open || here || (!openRendered && i === 0) ? 0 : -1}
        disabled={isShut(d.s, c.desk)}
        onClick={() => d.dispatch({ type: "card", desk: c.desk, key: c.key, fromAll: true })}
        from={
          <>
            <DeskIcon name={of.get(c.desk)?.icon} size={13} />
            <span className="max-w-[45%] flex-none truncate">{name(c.desk)}</span>
          </>
        }
      />
    );
  };
  return (
    <Needs>
      {asking.map((r) => (
        <NeedsRow
          key={r.id}
          data-asks={r.id}
          tabIndex={0}
          disabled={isShut(d.s, r.id)}
          onClick={() => d.openDesk(r.id)}
          first={
            <>
              {createElement(markOf(stateOf(r)!.mark!), { size: 14, "aria-hidden": true, className: "flex-none text-status-warning" })}
              <span className="min-w-0 flex-1 truncate font-medium">{asksOf(r)![0](r.title)}</span>
            </>
          }
          second={
            <>
              <DeskIcon name={r.icon} size={13} />
              <span className="min-w-0 truncate" title={r.why}>{r.why || asksOf(r)![1]}</span>
            </>
          }
        />
      ))}
      {designs.map((x, i) => (
        <NeedsRow
          key={i}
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
      {rest > 0 && <li data-rest className="px-3 py-2 text-xs text-text-secondary">+{rest} more on the desks</li>}
    </Needs>
  );
}

/** Under a desk's line: the box for a question, and what became of the last one, and of the last press to its
 *  orchestrator. Beside a card that is over the card, always in view (App.tsx). */
function OrchSays({ d, r, box }: { d: Desk; r: DeskRow; box: boolean }) {
  return (
    <>
      {box && <AskBox d={d} desk={r.id} close={() => d.dispatch({ type: "asking", at: null })} className="px-3 pt-1 pb-3" />}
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
      className={className}
    >
      Ask
    </Button>
  );
}

/** A desk's icon, its name, and what it does. */
const DeskName = ({ r }: { r: DeskRow }) => (
  <>
    <DeskIcon name={r.icon} size={14} className="text-text-secondary @max-[19rem]:hidden" />
    <span className="flex min-w-0 flex-wrap items-center gap-x-2">
      <b title={r.title} className="max-w-full truncate text-note font-semibold text-text-primary tap:wrap-anywhere tap:whitespace-normal">{r.title}</b>
      <span className="inline-flex items-center gap-1.5 tap:**:data-status:whitespace-normal">
        <Dot is={dotOf(r)} />
        <RowState r={r} orch />
      </span>
    </span>
  </>
);

/** A desk on a wide frame: a line, which opens it, its buttons, and its jobs, a line each with no card beside
 *  them. `at` is its place in the list, which is its key while no card is open (App.tsx). */
function DeskLines({ d, r, p, at, beside, handle }: { d: Desk; r: DeskRow; p?: DeskProgress; at: number; beside: boolean; handle: Handle }) {
  const { asks, open } = askOf(d.s, r.id);
  return (
    <section aria-label={r.title} data-box={r.id}>
      <div className="@container flex items-center gap-1.5 pr-2">
        <button
          type="button"
          data-desk={r.id}
          disabled={isShut(d.s, r.id)}
          onClick={() => d.openDesk(r.id)}
          {...handle}
          className={clsx(FLAT, "flex! min-w-0 flex-1 items-center gap-2 hover:bg-surface-900")}
        >
          <DeskName r={r} />
        </button>
        <AskButton d={d} r={r} keyed={at < 9 && !inAll(d.s) ? String(at + 1) : undefined} className="@max-[19rem]:px-1.5!" />
        <OrchButton d={d} desk={r.id} any className="@max-[19rem]:px-1.5!" />
      </div>
      <OrchSays d={d} r={r} box={asks && open === "list"} />
      <Jobs d={d} r={r} p={p} as={beside ? "wraps" : "row"} line={beside ? "rounded-lg px-2 py-1.5" : "rounded-lg py-2 pr-2 pl-[11px]"} />
      {p?.done && <DoneToday done={p.done} open={openJob(d, r)} className="py-1 px-2" />}
    </section>
  );
}

const openJob = (d: Desk, r: DeskRow) => (key: string) => d.dispatch({ type: "card", desk: r.id, key, fromAll: true });

/** The head: what the page is, whether anything needs the maintainer, and what is for all desks. */
function Head({ d, phone }: { d: Desk; phone: boolean }) {
  const need = d.s.desks?.need || 0;
  return (
    <div className="flex items-start gap-3">
      <div className="min-w-0 flex-1">
        <PageHead title="Desks">
          <Need n={need} />
        </PageHead>
        {!need && <Calm d={d} />}
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button small disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
          Manage desks
        </Button>
        <MessageDesks d={d} top={phone} />
      </div>
    </div>
  );
}

/** The page. `boxes`: the phone's and the narrow frame's, a box per desk. `beside`: a card is open next to it. It stays the same
 *  element, so that a message being written in it stays open when a card comes. */
function Page({ d, boxes = false, beside = false }: { d: Desk; boxes?: boolean; beside?: boolean }) {
  const { desks, progress } = d.s;
  const ref = useScroll<HTMLDivElement>("all");
  const need = desks?.need || 0;
  return (
    <div
      ref={ref}
      role={beside ? "navigation" : "main"}
      aria-label={beside ? "What waits" : "All desks"}
      className={clsx(
        "scroll-box min-h-0 min-w-0",
        beside
          ? "w-[clamp(18rem,33%,30rem)] flex-none px-4 pt-3 pb-2 max-[720px]:w-full max-[720px]:not-has-[[data-ask-about],[data-message-desks]]:hidden" // folded, with a box open beside it or in it; not low, as over a keyboard
          : "scroll-end flex-1",
      )}
    >
      <div className={clsx("grid grid-cols-[minmax(0,1fr)] content-start", beside ? "gap-4" : ["gap-5 px-4 py-6 max-sm:px-3 max-sm:py-4", boxes ? "max-w-[47rem]" : "max-w-[66rem]"])}>
        <Head d={d} phone={boxes} />
        <Labels d={d} />
        {need > 0 && <Waits d={d} />}
        <DeskList
          d={d}
          rows={arr(desks?.rows)}
          className={clsx("my-0 flex list-none flex-col p-0", boxes ? "gap-3" : beside && "-mx-2 gap-4 border-t border-surface-700 pt-4")}
          itemClass={boxes || beside ? undefined : "border-t border-surface-700 py-2.5 *:-mx-2 data-lifted:-mx-2 data-lifted:px-2"}
        >
          {(r, at, handle) =>
            boxes ? (
              <DeskBox d={d} r={r} p={progress[r.id]} folds={need > MANY} handle={handle} />
            ) : (
              <DeskLines d={d} r={r} p={progress[r.id]} at={at} beside={beside} handle={handle} />
            )
          }
        </DeskList>
        {desks && <Pager d={d} list={desks} className="px-1.5" />}
      </div>
    </div>
  );
}

/** How far a desk is that is still to be set up (added() in places.py). */
function Setup({ r }: { r: DeskRow }) {
  if (r.step === "failed") return <State tone="err">Didn't start</State>;
  const at = r.state === "waits" ? "waits" : r.paused ? "paused" : "setup";
  return <State tone={at === "paused" ? "none" : "warn"}>{DESK_WORDS[at].word}</State>;
}

/** The page while every desk is still to be set up: a card each. */
function DesksAdded({ d }: { d: Desk }) {
  const rows = d.s.desks!.rows;
  return (
    <main aria-label="All desks" className="scroll-box scroll-end min-h-0 min-w-0 flex-1">
      <div className={clsx(COLUMN, "grid grid-cols-[minmax(0,1fr)] gap-3")}>
        <PageHead first title={`${rows.length} desks added`}>
          {rows.some((r) => r.step === "starting") && "Their orchestrators are starting now. "}
          Each orchestrator asks you a few questions first. No work starts until you agree to a desk's instructions.
        </PageHead>
        {rows.map((r, i) => (
          <section key={r.id} aria-label={r.title} data-box={r.id} className="grid grid-cols-[minmax(0,1fr)] gap-4 rounded-xl border border-surface-700 bg-surface-900 p-5 text-note text-text-secondary phone:bg-surface-850 phone:p-4">
            <div className="flex items-start gap-3">
              <Tile icon={r.icon} />
              <div className="min-w-0 flex-1">
                <div className="flex min-h-9 items-center gap-3">
                  <h3 title={r.title} className="m-0 min-w-0 flex-1 truncate text-title font-semibold text-text-primary">{r.title}</h3>
                  <Setup r={r} />
                </div>
                {r.about && <p className="m-0 wrap-anywhere">{r.about}</p>}
                {r.step === "failed" && r.why && <p className="m-0 pt-1.5 wrap-anywhere text-status-error-text">{r.why}</p>}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2 pl-12 phone:grid phone:grid-cols-[minmax(0,1fr)] phone:pl-0">
              <Button main={!i} disabled={isShut(d.s, r.id)} onClick={() => d.openDesk(r.id)} className="max-w-full">
                <span className="truncate">Set up {r.title}</span>
              </Button>
              <span className="text-xs phone:text-center">{r.questions === 1 ? "1 question. You can skip it." : `${r.questions || "A few"} questions, one at a time. You can skip any.`}</span>
            </div>
          </section>
        ))}
        <button
          type="button"
          disabled={d.ro}
          onClick={() => d.openDesk(MANAGE)}
          className="flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-xl border border-dashed border-surface-600 text-note text-text-secondary hover:bg-surface-850 hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45"
        >
          <Plus size={15} aria-hidden />
          Add or manage desks
        </button>
      </div>
    </main>
  );
}

/** The phone's and the narrow frame's: what waits in a frame of its own, and under it a box per desk. */
export const Overview = ({ d }: { d: Desk }) => (allNew(d.s) ? <DesksAdded d={d} /> : <Page d={d} boxes />);

/** The wide frame's: the page, and beside it the card open (`children`). */
export const AllDesks = ({ d, children }: { d: Desk; children?: ReactNode }) =>
  allNew(d.s) && !children ? (
    <DesksAdded d={d} />
  ) : (
    <div className="flex min-h-0 min-w-0 flex-1 gap-2">
      <Page d={d} beside={!!children} />
      {children}
    </div>
  );

/** A desk's jobs, each of which opens its item, with one status and for how long: under the title, or as a `row` in a column of
 *  its own. `wraps`: a long title takes a second line. `line`: how a job looks. */
function Jobs({ d, r, p, max, line, as }: { d: Desk; r: DeskRow; p?: DeskProgress; max?: number; line: string; as?: JobsAs }) {
  const rows = arr(p?.rows).slice(0, max);
  const left = rows.filter((x) => x.left).length;
  const way = rows.filter((x) => !x.left && !x.open).length;
  const more = (r.way || 0) - way;
  const moreLeft = (r.left || 0) - left;
  const rest = [more > 0 && (way ? `+${more} more` : `${more} in progress`), moreLeft > 0 && `${left ? "+" : ""}${moreLeft} left for now`].filter(Boolean);
  const here = inAll(d.s) && d.s.desk === r.id ? selOf(d.s).key : "";
  if (!rows.length && !rest.length) return null;
  return (
    <ul aria-label="Jobs" className="m-0 list-none p-0">
      {rows.map((x) => (
        <JobRow key={x.key} x={x} due={x.late ? { at: x.late, late: true } : undefined} as={as} line={line} here={x.key === here} disabled={isShut(d.s, r.id)} onClick={() => openJob(d, r)(x.key)} />
      ))}
      {rest.length > 0 && (
        <li data-more-way>
          <button
            type="button"
            title={`Open the ${r.title}`}
            disabled={isShut(d.s, r.id)}
            onClick={() => d.openDesk(r.id)}
            className={clsx(
              "block w-full cursor-pointer text-left text-xs text-text-secondary hover:bg-surface-850 hover:text-text-primary focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11",
              line,
            )}
          >
            <span className={as && "pl-4"}>{rest.join(" · ")}</span>
          </button>
        </li>
      )}
    </ul>
  );
}

/** The narrow frame's box of a desk: its state, what is in progress, what it finished today, and the button that asks.
 *  `folds`: it starts as its first line alone, while many cards wait above it. */
function DeskBox({ d, r, p, folds, handle }: { d: Desk; r: DeskRow; p?: DeskProgress; folds: boolean; handle: Handle }) {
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
      {...handle}
      className="flex w-full min-w-0 cursor-pointer items-center gap-2 px-3 py-2.5 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11 phone:not-max-[340px]:pr-0"
    >
      <DeskName r={r} />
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
      {/* on the narrowest phone the buttons stand under the name */}
      <div className="flex items-center justify-end gap-1.5 tap:max-[340px]:flex-wrap">
        {open}
        <AskButton d={d} r={r} className="tap:my-1.5 tap:min-w-11 tap:px-2!" />
        <OrchButton d={d} desk={r.id} any className={clsx("tap:my-1.5 tap:px-1.5!", !folds && "mr-1.5")} />
        {folds && (
          <Button
            small
            aria-expanded={whole}
            aria-label={`${whole ? "Fold" : "Show"} the ${r.title}`}
            onClick={() => {
              setUnfolded(!whole);
              if (asking) d.dispatch({ type: "asking", at: null });
            }}
            className="w-9 border-transparent! bg-transparent! px-0! tap:-ml-1.5 tap:w-11"
          >
            {whole ? <ChevronUp size={16} aria-hidden /> : <ChevronDown size={16} aria-hidden />}
          </Button>
        )}
      </div>
      {whole && <Jobs d={d} r={r} p={p} max={PHONE_ROWS} line="border-t border-surface-700 px-3 py-2" />}
      {whole && done && <DoneToday done={done} open={openJob(d, r)} className="border-t border-surface-700 px-3 py-2" />}
      {whole && <OrchSays d={d} r={r} box={asks && !phone && asking === "list"} />}
    </section>
  );
}

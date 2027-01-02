// The open item: its header, context, the orchestrator's body and media, then the ask (a form,
// the buttons it named, or a reply alone) with a reply box, the orchestrator's updates and the
// closed cards. Every word on the card is the payload's.
import clsx from "clsx";
import { ChevronLeft, ChevronRight, Maximize2, MessageSquare, Pencil, Undo2, Unplug } from "lucide-react";
import { flushSync } from "react-dom";
import { useEffect, useState, useRef, type ComponentProps, type ReactNode } from "react";
import { goesTo, webUrl } from "../links";
import {
  asksOf,
  noteOf,
  age,
  answerOf,
  answerParams,
  askedAbout,
  askedText,
  askKey,
  askOf,
  ASKED_SHOWN,
  arr,
  buttonsOf,
  choose,
  CUT_MSG,
  cutAtLine,
  deskTitle,
  draftKey,
  dueText,
  ELSE,
  historyLine,
  inAll,
  msgOf,
  ownQueue,
  placeIn,
  queueOf,
  refOf,
  repliesLine,
  roundsOf,
  replyEdits,
  replyLink,
  replyGroups,
  replyName,
  replyWhere,
  saidOf,
  stageLabel,
  stateWord,
  THIS_CARD,
  titleOf,
  tooMany,
  unanswered,
  updatesOf,
  watchAttention,
  wentTo,
  when,
  SEND_KEYS,
} from "../model";
import { AnswerBar } from "./AnswerBar";
import type { CardReply, FormQuestion, HistoryRecord, Item, PrWatch } from "../types";
import { useCloseSent } from "../useAsk";
import type { Desk } from "../useDesk";
import { hasFolds } from "../sanitize";
import { useBeside, useHover, usePhone, useRoom } from "../usePhone";
import { useScroll } from "../useScroll";
import { type Folds, Markdown } from "./Markdown";
import { OpenSession } from "./OpenSession";
import { Panes, PanesSheet } from "./Panes";
import { Pictures } from "./Pictures";
import { FIELD, Button, Chip, CutText, Fold, Msg, Note, ShortLink, ShowAll, Switch, TooLong } from "./ui";
import { Diff } from "./RulesHistory";
import { useArming } from "./timing";
import { UndoRow } from "./UndoBanner";
import { Updates } from "./Updates";
import { Words } from "./Words";
import { askBox, replyBox } from "../drafts";
import { openSheet } from "../sheet";
import { FILES_MAX } from "../files";
import { useAttached } from "../useAttached";
import { SentFiles, Tiles } from "./Attach";
import { useSendTo, useSpeech } from "../speech";
import { SpokenField, SpokenProblem } from "./SpokenField";

/** What the PR needs now and by whom; a tap shows all the desk knows of the item's PRs. */
function PrLine({ d, at, w }: { d: Desk; at: string; w: PrWatch }) {
  const key = `${at}:prs`;
  const open = !!d.s.open[key];
  const hot = watchAttention(w);
  const line = { "data-watch": hot ? "attention" : w.state, title: w.error ? `The last read failed: ${w.error}` : w.at ? `Read ${when(w.at)}` : undefined };
  const look = clsx("m-0 mt-1 text-note [overflow-wrap:anywhere]", hot ? "text-status-error-text" : "text-text-secondary");
  if (!w.more) return <p {...line} className={look}>{w.todo}</p>;
  return (
    <div className="text-note">
      <button
        type="button"
        {...line}
        aria-expanded={open}
        onClick={() => d.dispatch({ type: "toggle", key, open: !open })}
        className={clsx(look, "block cursor-pointer text-left hover:underline focus-visible:outline-2 focus-visible:outline-accent-500 tap:min-h-11")}
      >
        {w.todo}
        <ChevronRight size={13} aria-hidden className={clsx("ml-1 inline align-[-2px] transition-transform", open && "rotate-90")} />
      </button>
      {open && (
        <ul data-prs className="m-0 mt-1 list-none space-y-1 border-l border-surface-700 p-0 pl-2.5 text-text-secondary [overflow-wrap:anywhere]">
          {w.more.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Between two facts. */
const DOT = "not-first:before:mr-2 not-first:before:font-normal not-first:before:text-text-muted not-first:before:content-['·']";

const contextKey = (s: Item) => `${s.key}:context`;
/** One quiet line under the title: the PR, else the issue; the stage and how the item ended; how long its card waits.
 *  `context`: with the button that opens the item's context, where nothing else shows it. */
function Facts({ d, s, c, context, panes }: { d: Desk; s: Item; c: Item; context: boolean; panes?: () => void }) {
  const open = (s.state || "open") === "open";
  const stage = stageLabel(d.s.payload, c.stage || s.stage);
  const word = open && stage ? "" : stateWord(s);
  const waits = open && d.s.waiting.find((x) => x.desk === d.s.desk && x.key === s.key)?.at;
  const url = c.prUrl || s.url;
  const to = webUrl(url);
  const key = contextKey(s);
  const shown = !!d.s.open[key];
  return (
    <div data-facts className="mt-0.5 flex min-h-8 max-w-[46rem] flex-wrap items-center gap-x-2 text-note text-text-secondary tap:min-h-11">
      {to?.protocol === "https:" ? (
        // its own link that leads elsewhere than its number says keeps the number
        <ShortLink url={url} repo={s.repo} label={url === s.url && s.num && goesTo("", to) !== `${s.repo}#${s.num}` ? refOf(s) : undefined} className="tap:-mr-3" />
      ) : (
        !!s.num && <span data-ref className="font-mono text-xs">{refOf(s)}</span>
      )}
      {stage && <span data-stage className={clsx(DOT, "font-medium text-text-primary")}>{stage}</span>}
      {word && word !== stage && <span data-state={s.state || "open"} className={DOT}>{word}</span>}
      {waits && <span data-waits-for className={DOT}>{deskTitle(d.s.payload)} asked · waiting {age(waits)}</span>}
      {(context || (panes && !!arr(c.panes).length)) && (
        <span className="ml-auto flex items-center gap-1">
          {panes && !!arr(c.panes).length && (
            <button
              type="button"
              data-open-panes
              onClick={panes}
              className="-mr-2 inline-flex min-h-8 cursor-pointer items-center gap-1 rounded-md px-2 hover:text-text-primary focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11"
            >
              <Maximize2 size={13} aria-hidden />
              Session panes
            </button>
          )}
          {context && (
            <button
              type="button"
              aria-expanded={shown}
              onClick={() => d.dispatch({ type: "toggle", key, open: !shown })}
              className="inline-flex min-h-8 cursor-pointer items-center gap-1 rounded-md px-2 hover:text-text-primary focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:-mr-2 tap:min-h-11"
            >
              Context
              <ChevronRight size={14} aria-hidden className={clsx("transition-transform", shown ? "-rotate-90" : "rotate-90")} />
            </button>
          )}
        </span>
      )}
    </div>
  );
}

/** What its PR needs, what its session asks, and how it ended. */
function Notes({ d, s, c }: { d: Desk; s: Item; c: Item }) {
  const w = wentTo(d.s);
  return (
    <>
      {w?.gone === "round" && <Note className="mt-1">Card {w.n} is not kept any more: a job keeps its last 30.</Note>}
      {w?.gone === "unread" && w.n && !arr(c.history).some((h) => h.n === w.n) && <Note className="mt-1">Card {w.n} could not be opened. Search for it again.</Note>}
      {c.watch && <PrLine d={d} at={c.key} w={c.watch} />}
      {(s.line?.of === "session" || s.line?.of === "idle") && (
        // the other facts have their own lines here
        <p data-line className="m-0 mt-1 text-note text-text-secondary">{noteOf(s)}</p>
      )}
      {s.asks && (
        // the session's own words: shown as written, never as Markdown or a link
        <p data-asks className={clsx("m-0 mt-1 text-note whitespace-pre-wrap [overflow-wrap:anywhere]", asksOf(s) ? "text-status-warning" : "text-text-secondary")}>
          <span className="font-medium">Its session {asksOf(s) ? "asks" : "says"}</span>
          {s.asks.at ? ` (${when(s.asks.at)})` : ""}: {s.asks.text}
        </p>
      )}
      {s.result && ["done", "dropped", "active"].includes(s.state || "open") && (
        <p data-result className="m-0 mt-2 text-note whitespace-pre-wrap text-text-primary select-text [overflow-wrap:anywhere]">
          {s.result}
        </p>
      )}
    </>
  );
}

/** Where folds in a body keep their open state while the page is open. */
function foldsOf(d: Desk, id: string): Folds {
  return { id, open: d.s.open, set: (key, open) => d.dispatch({ type: "toggle", key, open }) };
}

/** The orchestrator's markdown and HTML, cut at a line past `most` with the rest under
 *  Show all (of `what`), unless it has folds of its own: then it shows whole. */
function Body({ d, k, text, most, what, className = "mt-3 text-sm" }: {
  d: Desk;
  k: string;
  text: string;
  most: number;
  what: string;
  className?: string;
}) {
  if (!text.trim()) return null;
  const [shown, rest] = hasFolds(text) ? [text, ""] : cutAtLine(text, most);
  const key = `${k}:more`;
  const more = !!d.s.open[key];
  return (
    <div className={clsx("card-brief select-text", className)}>
      <div className={clsx(rest && !more && "fade-last")}>
        <Markdown text={more || !rest ? text : shown} cut={!!rest && !more} folds={foldsOf(d, `${k}:body`)} />
      </div>
      {rest && <ShowAll all={more} what={what} onClick={() => d.dispatch({ type: "toggle", key, open: !more })} className="mt-2" />}
    </div>
  );
}

/** The card's own text, always whole: the card scrolls, and its answer bar stays in view. */
function CardText({ d, k, text }: { d: Desk; k: string; text: string }) {
  if (!text.trim()) return null;
  return (
    <div data-body className="card-brief mt-3 text-sm select-text">
      <Markdown text={text} folds={foldsOf(d, `${k}:body`)} />
    </div>
  );
}

/** One question of a card's form: its number, its text, an answer per option (one, or any
 *  for a multi question), and Other in the maintainer's own words. Real radios and checkboxes,
 *  so Tab, the arrow keys and Space work as anywhere. */
function FormQ({ d, k, q, n, off }: { d: Desk; k: string; q: FormQuestion; n: number; off: boolean }) {
  const own = useRef<HTMLInputElement>(null);
  const a = answerOf(d.s.forms, k, q.id);
  const multi = !!q.multi;
  const set = (label: string | null, on: boolean) =>
    d.dispatch({ type: "form", key: k, qid: q.id, value: choose(a, multi, label, on) });
  /** Its field opens with it and takes the focus; on a touch screen that is the text sheet, which takes the click. */
  const other = (on: boolean) => {
    flushSync(() => set(null, on));
    if (on && own.current?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }))) own.current.focus();
  };
  const name = `${k}:${q.id}`;
  const type = multi ? "checkbox" : "radio";
  const box = (on: boolean) =>
    clsx(
      "rounded-lg border transition-colors",
      on ? "border-brand-500 bg-surface-850" : "border-surface-700 hover:bg-surface-850",
    );
  const input = "mt-0.5 size-4 flex-none accent-brand-500 tap:size-5";
  return (
    <fieldset data-question={q.id} disabled={off} className="m-0 min-w-0 border-0 p-0">
      <legend className="mb-1.5 p-0 text-sm text-text-primary">
        <span data-number className="mr-1.5 font-medium text-text-secondary tabular-nums">{n}.</span>
        <span className="font-medium">{q.text}</span>
        {multi && <span className="ml-1.5 text-note text-text-secondary">Pick any</span>}
      </legend>
      <div className="grid gap-1.5">
        {[...q.options.filter((o) => o.rec), ...q.options.filter((o) => !o.rec)].map((o) => {
          const on = a.picks.includes(o.label);
          return (
            <label
              key={o.label}
              data-option={o.label}
              data-rec={o.rec || undefined}
              className={clsx(box(on), "flex min-h-9 cursor-pointer items-start gap-2.5 px-3 py-1.5 tap:min-h-11 tap:py-2")}
            >
              <input type={type} name={name} checked={on} onChange={(e) => set(o.label, e.target.checked)} className={input} />
              <span className="min-w-0 flex-1">
                <span className="flex flex-wrap items-center gap-x-2 text-sm font-medium text-text-primary">
                  {o.label}
                  {o.rec && <Chip className="mr-0">Recommended</Chip>}
                </span>
                {o.text && <span className="block text-note text-text-secondary">{o.text}</span>}
              </span>
            </label>
          );
        })}
        <div data-option="Other" className={clsx(box(!!a.otherOn), "px-3 py-1.5 tap:py-2")}>
          <label className="flex min-h-6 cursor-pointer items-start gap-2.5 tap:min-h-9">
            <input type={type} name={name} checked={!!a.otherOn} onChange={(e) => other(e.target.checked)} className={input} />
            <span className="text-sm font-medium text-text-primary">Other</span>
          </label>
          {a.otherOn && (
            <input
              ref={own}
              type="text"
              value={a.other}
              aria-label={`${q.header}: your own answer`}
              placeholder="Your own answer"
              data-ask={q.text}
              data-other={q.id}
              onChange={(e) => d.dispatch({ type: "form", key: k, qid: q.id, value: { ...a, other: e.target.value } })}
              className="mt-1.5 block h-8 w-full rounded-lg border border-surface-700 bg-surface-900 px-2.5 text-sm text-text-primary placeholder:text-text-dim focus-visible:outline-2 focus-visible:outline-accent-500 tap:h-11 tap:text-base"
            />
          )}
          {a.otherOn && <TooLong text={a.other} className="mt-1" />}
        </div>
      </div>
    </fieldset>
  );
}

const ROLE: Record<string, string> = { work: "Work session", review: "Review session", job: "Session" };

const BOX = "rounded-lg border border-surface-700 px-3";

/** When it was, under the label: how long ago with the full time on hover, or the full time where nothing hovers. */
function Ago({ at }: { at?: string }) {
  const hover = useHover();
  if (!when(at)) return null;
  return (
    <time dateTime={at} title={when(at)} className="block font-normal text-text-muted tabular-nums max-sm:ml-1.5 max-sm:inline aside:ml-1.5 aside:inline">
      {hover ? `${age(at)} ago` : when(at)}
    </time>
  );
}

/** A line of the Context or the History: its label, with when it was, and what it says. */
function Labeled({ label, at, children, ...rest }: ComponentProps<"div"> & { label?: string; at?: string }) {
  return (
    <div {...rest} className="flex gap-3 max-sm:flex-col max-sm:gap-0.5 aside:flex-col aside:gap-0.5">
      <dt className="w-14 flex-none pt-px text-xs font-medium text-text-secondary max-sm:w-auto aside:w-auto">
        {label}
        <Ago at={at} />
      </dt>
      <dd className="m-0 min-w-0 flex-1 space-y-1 text-text-primary select-text [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

/** The issue of an item with a PR, whose link the line under the title has, unless where it came from links it already. */
const issueOf = ({ context: x, prUrl, url }: Item) => (prUrl && !(x?.origin && x.originUrl === url) ? url : undefined);
const hasContext = (c: Item) => !!(c.context?.about || c.context?.origin || c.context?.now || arr(c.context?.sessions).length || c.due || c.waits || issueOf(c));

/** The context where no column beside the card has it: once it is opened, or with nothing else there to read. */
const OPENED = "mt-3 border-l-2 border-surface-700 pl-3";

/** The item's context: what the work is, where it came from, and what is happening now (the orchestrator's line, each
 *  session's aoe status). */
function Context({ d, c, className }: { d: Desk; c: Item; className?: string }) {
  if (!hasContext(c)) return null;
  const x = c.context || {};
  const { due, waits } = c;
  const sessions = arr(x.sessions);
  return (
    <section aria-label="Context" data-context className={className}>
      <dl className="m-0 grid min-w-0 gap-2.5 text-note">
        {x.about && (
          <Labeled data-ctx="about" label="About">
            <Markdown text={x.about} folds={foldsOf(d, `${c.key}:about`)} />
          </Labeled>
        )}
        {(x.origin || issueOf(c)) && (
          <Labeled data-ctx="origin" label="From">
            {x.origin && <Markdown text={x.origin} />}
            {x.origin && <ShortLink url={x.originUrl} repo={c.repo} className="tap:min-h-11" />}
            <ShortLink url={issueOf(c)} repo={c.repo} className="tap:min-h-11" />
          </Labeled>
        )}
        {due && (
          <Labeled data-ctx="due" label="Due">
            <p className="m-0">
              {due.what} {dueText(due.at)}
              {due.late && <b className="font-medium text-status-error-text"> · {dueText(due.at, true)}</b>}
            </p>
          </Labeled>
        )}
        {waits && (
          <Labeled data-ctx="waits" label="Waits">
            <p className={clsx("m-0", waits.old && "text-status-warning")}>
              for {waits.for}, {age(waits.since)} so far
            </p>
          </Labeled>
        )}
        {(x.now || sessions.length > 0) && (
          <Labeled data-ctx="now" label="Now">
            {x.now && <Markdown text={x.now} />}
            {sessions.map((s) => (
              <p key={s.id} data-ctx-session={s.id} className="m-0 text-text-secondary">
                {ROLE[s.role || ""] || "Session"} <span className="font-mono text-xs">{s.id.slice(0, 8)}</span>
                {s.status ? `: ${s.status}` : ""}
                {s.archived || s.state === "archived" ? " · archived" : ""}
              </p>
            ))}
          </Labeled>
        )}
      </dl>
    </section>
  );
}

/** A review round's drafted replies, or a drafted review's text and inline comments, folded until opened; one that is
 *  empty (`blocked`: the answer can't go) opens them. Each has its place and link, its text to edit, and Skip.
 *  What is sent is only what changed; the rest posts as drafted. */
function Replies({ d, c, off, blocked }: { d: Desk; c: Item; off: boolean; blocked: boolean }) {
  const dk = draftKey(c);
  const rs = arr(c.card?.replies);
  const mine = d.s.edits[dk] || {};
  const review = rs.some((r) => r.kind);
  const key = `${dk}:replies`;
  const opened = !!d.s.open[key];
  const toggle = (open: boolean) => d.dispatch({ type: "toggle", key, open });
  const set = (r: CardReply, v: { body?: string; skip?: boolean } | null) => {
    if (!opened) toggle(true); // open only for an empty one: it stays so once that is written
    d.dispatch({ type: "reply", key: dk, i: r.i, value: v });
  };
  const groups = replyGroups(rs);
  // per group, the parts already skipped when Skip all was ticked: un-ticking it skips them still
  const before = useRef<Record<string, number[]>>({});
  return (
    <section aria-label={review ? "Drafted review" : "Drafted replies"} data-replies className={BOX}>
      <Fold
        open={opened || blocked}
        held={blocked}
        onToggle={toggle}
        label={<h4 className="m-0 min-w-0 text-note font-medium">{repliesLine(rs, mine)}</h4>}
      >
        <div className="grid gap-2">
          {groups.map((g) => {
            const all = g.parts.every((r) => mine[r.i]?.skip);
            const list = (
              <ol className="m-0 grid list-none gap-2 p-0">
                {g.parts.map((r) => (
                  <Reply key={r.i} c={c} r={r} e={mine[r.i] || {}} off={off} set={set} grouped={!!g.name} />
                ))}
              </ol>
            );
            if (!g.name) return <div key="top">{list}</div>;
            return (
              <section key={g.name} aria-label={g.name} data-reply-group={g.name} className="grid gap-1.5">
                <p className="m-0 flex items-center gap-2 border-b border-surface-700 pb-1 text-note">
                  <span className="min-w-0 font-mono text-text-primary [overflow-wrap:anywhere]">{g.name}</span>
                  <span className="text-xs text-text-secondary">{g.parts.length === 1 ? "1 comment" : `${g.parts.length} comments`}</span>
                  <label className="ml-auto flex shrink-0 cursor-pointer items-center gap-1.5 text-xs text-text-secondary tap:min-h-11">
                    <input
                      type="checkbox"
                      data-group-skip={g.name}
                      checked={all}
                      disabled={off}
                      onChange={(ev) => {
                        const name = g.name!;
                        if (ev.target.checked) before.current[name] = g.parts.filter((r) => mine[r.i]?.skip).map((r) => r.i);
                        const kept = ev.target.checked ? [] : (before.current[name] ?? []);
                        g.parts.forEach((r) => {
                          const e = mine[r.i] || {};
                          if (kept.includes(r.i)) return;
                          set(r, ev.target.checked ? { ...e, skip: true } : e.body !== undefined ? { body: e.body } : null);
                        });
                      }}
                      className="size-4 accent-brand-500"
                    />
                    Skip all
                  </label>
                </p>
                {list}
              </section>
            );
          })}
        </div>
      </Fold>
    </section>
  );
}

/** One drafted part: what it answers, quoted; its text to read, three lines until Show all; Edit to change it, in the
 *  text sheet on a touch screen, here with a mouse. */
// A box that closes on blur waits while a pointer is pressed: closing at once moves what is under it, and the click
// it began would land elsewhere.
let pressed = false;
addEventListener("pointerdown", () => (pressed = true), true);
for (const t of ["pointerup", "pointercancel"]) addEventListener(t, () => (pressed = false), true);

function Reply({ c, r, e, off, set, grouped }: {
  c: Item;
  r: CardReply;
  e: { body?: string; skip?: boolean };
  off: boolean;
  set: (r: CardReply, v: { body?: string; skip?: boolean } | null) => void;
  grouped: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const phone = usePhone();
  const link = replyLink(c, r);
  const text = e.body ?? r.body;
  const edited = e.body !== undefined && e.body.trim() !== r.body;
  const long = text.split("\n").length > 3 || text.length > 240;
  const name = [replyName(r), replyWhere(r)].filter(Boolean).join(": ");
  // under its file's name only the line is new, and a comment on the whole file needs no place
  const where = grouped && r.path ? (r.line ? `line ${r.line}` : "") : replyWhere(r);
  const edit = () => {
    if (typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches) {
      openSheet({
        asks: `Edit ${name}`,
        value: text,
        done: "Done",
        put: (v) => {
          set(r, { body: v });
          return true;
        },
      });
    } else setEditing(true);
  };
  return (
    <li
      data-reply-item={r.i}
      data-skipped={e.skip || undefined}
      className={clsx("rounded-lg border px-3 py-2", e.skip ? "border-surface-700 opacity-60" : "border-surface-700 bg-surface-850")}
    >
      <p className="m-0 flex flex-wrap items-center gap-x-2 gap-y-1 text-note text-text-secondary">
        <span className="font-medium text-text-primary">{replyName(r)}</span>
        {where && <span data-reply-where className="[overflow-wrap:anywhere]">{where}</span>}
        {link && !phone && <ShortLink url={link} label="what it answers" />}
        {edited && !e.skip && <Chip className="mr-0">Edited</Chip>}
        <span className="ml-auto flex items-center gap-2">
          {edited && !e.skip && (
            <Button
              small
              data-reply-reset={r.i}
              disabled={off}
              onClick={() => {
                set(r, null);
                setEditing(false);
              }}
            >
              Use the draft
            </Button>
          )}
          <label className="flex cursor-pointer items-center gap-1.5 text-xs tap:min-h-11">
            <input
              type="checkbox"
              data-reply-skip={r.i}
              checked={!!e.skip}
              disabled={off}
              onChange={(ev) => set(r, ev.target.checked ? { ...e, skip: true } : e.body !== undefined ? { body: e.body } : null)}
              className="size-4 accent-brand-500"
            />
            Skip
          </label>
        </span>
      </p>
      {r.quote && (
        <blockquote data-reply-quote={r.i} className="m-0 mt-1.5 border-l-2 border-surface-600 pl-2 text-xs text-text-secondary">
          <span className="font-medium">{r.quote.by}</span> wrote:
          <CutText what={`what ${r.quote.by} wrote`}>{r.quote.text}</CutText>
        </blockquote>
      )}
      {editing && !e.skip ? (
        <textarea
          autoFocus
          value={text}
          rows={Math.min(8, Math.max(2, text.split("\n").length))}
          disabled={off}
          onChange={(ev) => set(r, { body: ev.target.value })}
          onBlur={() => (pressed ? addEventListener("click", () => setEditing(false), { once: true }) : setEditing(false))}
          aria-label={name}
          data-reply-body={r.i}
          className={clsx(FIELD, "mt-1.5 max-h-[60vh]! font-[inherit]")}
        />
      ) : (
        <div className="mt-1.5">
          <CutText
            on={long}
            what={name}
            data-reply-text={r.i}
            className="text-note"
            beside={
              !e.skip && (
                <Button small data-reply-edit={r.i} aria-label={`Edit ${name}`} disabled={off} onClick={edit}>
                  <Pencil size={13} aria-hidden />
                  Edit
                </Button>
              )
            }
          >
            {text.trim() ? text : <span className="text-status-error-text">Empty: write it, or skip it.</span>}
          </CutText>
        </div>
      )}
      {!e.skip && <TooLong text={text} className="mt-1.5" />}
    </li>
  );
}

/** What a card about the desk instructions changes in them, whole: approving it puts it in use. */
function Change({ text }: { text: string }) {
  return (
    <section aria-label="Proposed change" className="mt-4 grid gap-2">
      <Diff text={text} whole />
      <Note>Not in use until you approve it. Any agent on this machine can propose a change: approve only one you want.</Note>
    </section>
  );
}

/** What was typed and attached for a card before this one, which was replaced or answered through its label: never sent, and here
 *  until it is used or removed. */
function LeftOver({ d, c, off, className }: { d: Desk; c: Item; off: boolean; className?: string }) {
  const { s: st, files } = d;
  const dk = draftKey(c);
  const to = replyBox(st.desk, dk);
  const { list } = useAttached(files, to);
  const mine = `${c.key}@`;
  const answered = new Set(arr(c.history).filter((h) => h.closed === "answered" && !h.answer?.label).map((h) => `${mine}${h.n}`));
  const old = [...new Set([...Object.keys(st.drafts), ...files.boxes().map((b) => b.slice(replyBox(st.desk, "").length))])];
  return old
    .filter((k) => k.startsWith(mine) && k !== dk && !answered.has(k) && (st.drafts[k]?.trim() || files.list(replyBox(st.desk, k)).length))
    .map((k) => {
      const text = st.drafts[k]?.trim();
      const box = replyBox(st.desk, k);
      return (
        <div key={k} data-left-over={k} data-attach={box} className={clsx("grid max-w-[46rem] gap-1.5 rounded-lg border border-surface-700 p-2.5", className)}>
          <p className="m-0 text-xs text-text-secondary">Not sent: you wrote this for the card before.</p>
          {text && <p className="m-0 max-h-24 overflow-y-auto text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">{text}</p>}
          <Tiles attach={{ files, box }} />
          <div className="flex gap-2">
            <Button
              small
              disabled={off || (!text && list.length >= FILES_MAX)}
              onClick={() => {
                if (text) d.dispatch({ type: "draft", key: dk, text: [st.drafts[dk]?.trim(), text].filter(Boolean).join("\n\n") });
                d.dispatch({ type: "draft", key: k, text: "" });
                files.move(box, to);
              }}
            >
              Use them
            </Button>
            <Button
              small
              disabled={off}
              onClick={() => {
                d.dispatch({ type: "draft", key: k, text: "" });
                for (const f of files.list(box)) files.remove(box, f.id);
              }}
            >
              Remove
            </Button>
          </div>
        </div>
      );
    });
}

/** The height of a reply's text over its buttons, and over its files: they stay in sight in a bar that may not grow. */
const OVER_BUTTONS = "max-h-[clamp(2.25rem,calc(var(--bar-most,20rem)-6.5rem),10rem)]!";
const OVER_FILES = "max-h-[clamp(2.25rem,calc(var(--bar-most,20rem)-12.5rem),10rem)]!";

/** The open card's ask: the drafted replies and the form in the card, then the bar with a reply box and the buttons. */
function Ask({ d, c, msg }: { d: Desk; c: Item; msg?: string }) {
  const { s: st, ro } = d;
  const k = c.key;
  const dk = draftKey(c);
  const field = `draft:${dk}`;
  const reply = st.drafts[dk] || "";
  const qs = arr(c.card?.questions);
  const off = !!st.busy[k] || ro || !st.connected;
  const only = !qs.length && !buttonsOf(c).length;
  const speech = useSpeech(field);
  const attach = { files: d.files, box: replyBox(st.desk, dk) };
  const { any } = useAttached(d.files, attach.box);
  const put = (text: string) => d.dispatch({ type: "draft", key: dk, text });
  const line = "max-w-[46rem] short:basis-full";
  return (
    // no box of its own: the bar is held at the edge of the whole card
    <section aria-label="Your answer" data-ask className="contents">
      <div className="mt-4 grid max-w-[46rem] gap-3 empty:hidden">
        {arr(c.card?.replies).length > 0 && <Replies d={d} c={c} off={off} blocked={"msg" in replyEdits(c, st.edits)} />}
        {qs.length > 0 && (
          <div data-form className="grid gap-5">
            {qs.map((q, i) => (
              <FormQ key={q.id} d={d} k={dk} q={q} n={i + 1} off={off} />
            ))}
          </div>
        )}
      </div>
      <AnswerBar>
        {msg && <Msg className={line}>{msg}</Msg>}
        {c.card?.outdated && (
          <p data-outdated className={clsx("m-0 text-note text-status-warning", line)}>
            Outdated: the PR got new commits since. You can still answer; the orchestrator checks it first.
          </p>
        )}
        {c.card?.rewritten && (
          <p data-rewritten className={clsx("m-0 text-note text-status-warning", line)}>
            The session changed or removed its drafts after this card. These are the old ones.
          </p>
        )}
        <SpokenField
          // another card in its place has a box of its own: what was said for this one never answers that one
          key={field}
          field={field}
          attach={attach}
          inline={!only}
          put={put}
          hints={[titleOf(c), c.repo || ""].filter(Boolean)}
          // "Send", or "Send reply only"; with questions it is one part of the answer
          onSend={qs.length ? undefined : () => void d.answer(k)}
          value={reply}
          rows={1}
          placeholder={only ? "Write your reply" : qs.length ? "Add a note (optional)" : "Reply in your own words (optional)"}
          aria-label={`Reply on ${refOf(c)}`}
          data-reply={k}
          disabled={ro}
          wrap="max-w-[46rem] min-w-0 short:min-w-56 short:flex-1"
          // one line that grows with its text; while it records it has the size of the recording
          className={clsx("phone:max-h-24!", any ? OVER_FILES : OVER_BUTTONS, !speech.busy && "min-h-9! tap:min-h-11.5! tap:py-[11px]")}
        />
        {(speech.refused || !!tooMany(reply)) && (
          <div className={clsx("grid gap-1", line)}>
            <SpokenProblem field={field} />
            <TooLong text={reply} />
          </div>
        )}
        <LeftOver d={d} c={c} off={off || speech.busy} className={line} />
        <Actions d={d} c={c} />
      </AnswerBar>
    </section>
  );
}

/** What App.tsx takes for the filled button. */

/** Submit, the named buttons (and, once a reply is typed, a button that sends it alone), or Send.
 *  Ctrl+Enter presses the filled button (App.tsx). */
function Actions({ d, c }: { d: Desk; c: Item }) {
  const { s: st, ro } = d;
  const phone = usePhone();
  const k = c.key;
  const reply = st.drafts[draftKey(c)] || "";
  const qs = arr(c.card?.questions);
  const bs = buttonsOf(c);
  const busy = st.busy[k];
  const speech = useSpeech(`draft:${draftKey(c)}`);
  const { list, any, waits } = useAttached(d.files, replyBox(st.desk, draftKey(c)));
  const off = !!busy || ro || !st.connected || speech.busy || waits;
  const arming = useArming(d, k);
  const quiet = !off && arming ? "quiet" : false;
  const ok = "params" in answerParams(c, st.forms, reply, undefined, st.edits, list.map((f) => f.id));
  const left = unanswered(c, st.forms);
  const next = left[0];
  const count = `${qs.length - left.length} of ${qs.length} answered`;
  const keys = useHover();
  const edits = replyEdits(c, st.edits);
  const repliesOk = !("msg" in edits);
  const row = useRef<HTMLDivElement>(null);
  /** To the first question without an answer. The answer itself goes only from Submit, which stays where it is. */
  const toNext = () => {
    const q = [...row.current!.closest("[data-ask]")!.querySelectorAll<HTMLElement>("[data-question]")].find((x) => x.dataset.question === next.id)!;
    q.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    q.querySelector("input")!.focus({ preventScroll: true });
  };
  const btn = (label: string, main: boolean, id: string, button?: string, enabled = true) => (
    <Button
      key={id}
      main={main}
      data-primary={main || undefined}
      data-button={button}
      aria-keyshortcuts={main ? "Control+Enter Meta+Enter" : undefined}
      disabled={busy?.action === id ? false : off || !enabled}
      pending={busy?.action === id ? "sending" : quiet}
      onClick={() => void d.answer(k, button)}
      className="max-w-full stack:h-auto! stack:min-h-8 stack:py-1 stack:whitespace-normal! phone:h-auto! phone:min-h-11 phone:min-w-[28%] phone:flex-1 phone:px-2! phone:py-1.5 phone:whitespace-normal! short:min-w-0! short:flex-none! short:px-3!"
    >
      {label}
    </Button>
  );
  return (
    <>
      <div ref={row} data-actions className={clsx("flex min-h-9.5 flex-wrap items-center gap-2 short:landscape:max-w-[70%]", !phone && "sticky bottom-0 bg-surface-900 pb-2.5")}>
        {qs.length > 0
          ? btn("Submit answers", true, "submit", undefined, ok)
          : bs.length
            ? bs.map((b) => btn(b.label, !!b.rec, b.label, b.label, repliesOk && !tooMany(reply)))
            : btn("Send", true, "submit", undefined, ok)}
        {bs.length > 0 && (reply.trim() || any) && btn("Send reply only", false, "submit", undefined, ok)}
        {"msg" in edits && !off && (
          <p data-replies-left className="m-0 text-note text-text-secondary">
            {edits.msg}
          </p>
        )}
        {qs.length > 0 && !off && (
          // on a phone Submit keeps its half of the row, whatever is left to answer
          <span data-form-left className="flex min-w-0 text-note text-text-secondary phone:order-first phone:flex-1 phone:basis-[40%] phone:justify-center">
            {next ? (
              <Button onClick={toNext} title="Go to the next question" className="min-w-0 shrink! tabular-nums phone:h-auto! phone:min-h-11 phone:w-full phone:whitespace-normal!">
                {count}
              </Button>
            ) : (
              <span className="self-center tabular-nums">{count}</span>
            )}
          </span>
        )}
        {qs.length > 0 && keys && !phone && <kbd data-keys aria-hidden className="ml-auto font-sans text-xs text-text-secondary stack:hidden">{SEND_KEYS}</kbd>}
      </div>
      {/* the pressed button shows it; a line here would move the bar */}
      <p role="status" data-click-status className="sr-only">
        {busy ? "Sending…" : ""}
      </p>
    </>
  );
}

const saidWhere = (a?: { from?: string }) => (a?.from ? "You answered in the terminal" : "You answered");

/** What the maintainer sent, while the orchestrator has not read it: and Undo. */
function Sent({ d, s, c }: { d: Desk; s: Item; c: Item }) {
  const a = c.answer;
  const busy = d.s.busy[s.key];
  const said = saidWhere(a);
  return (
    <AnswerBar>
      <section aria-label="Your answer" data-sent className="max-w-[46rem] min-w-0 flex-1 rounded-lg border border-surface-700 bg-surface-850 px-3 py-2.5 text-note">
        {/* what was said gives way, never Undo under it */}
        <div className="max-h-[clamp(1.25rem,var(--bar-most,100vh)-6.5rem,8rem)] overflow-y-auto overscroll-contain">
          {!a ? (
            <p className="m-0 font-medium text-text-primary">Sent.</p>
          ) : (
            <>
              {a.button && (
                <p className="m-0 font-medium text-text-primary">
                  {said}: <span data-sent-button>{a.button}</span>.
                </p>
              )}
              {arr(a.answers).length > 0 && (
                <>
                  <p className="m-0 font-medium text-text-primary">{said}:</p>
                  <ul className="m-0 mt-1 list-none space-y-0.5 p-0">
                    {arr(a.answers).map((x) => (
                      <li key={x.id} data-sent-answer={x.id} className="text-text-primary [overflow-wrap:anywhere]">
                        <span className="mr-2 inline-block rounded bg-surface-800 px-1.5 py-0.5 text-2xs font-medium text-text-secondary">{x.header}</span>
                        {[...arr(x.picks), ...(x.other && !x.more ? [`Other: ${x.other}`] : [])].join(", ")}
                        {x.more && (
                          <Words d={d} more={x.more} what={`your answer to ${x.header}`}>
                            Other: {x.other}
                          </Words>
                        )}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {a.from && !a.button && !arr(a.answers).length && <p className="m-0 font-medium text-text-primary">{said}.</p>}
              {a.review && (
                <p data-sent-review className="m-0 mt-1 text-text-primary [overflow-wrap:anywhere]">
                  Drafted review: {a.review}.
                </p>
              )}
              {!a.review && arr(a.replies).length > 0 && (
                <ul data-sent-replies className="m-0 mt-1 list-none space-y-0.5 p-0">
                  {arr(a.replies).map((x) => (
                    <li key={x.i} data-sent-reply={x.i} className="text-text-primary [overflow-wrap:anywhere]">
                      Reply {x.i}: {x.skip ? "skipped" : "edited"}
                    </li>
                  ))}
                </ul>
              )}
              {a.text && (
                <Words d={d} more={a.more} what="your words" data-sent-text className="mt-1 text-text-primary select-text">
                  Your words: {a.text}
                </Words>
              )}
              <SentFiles d={d} files={a.files} />
            </>
          )}
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="min-w-0 flex-1 text-xs text-text-secondary">The orchestrator has not read it yet.</span>
          <Button
            small
            data-undo
            aria-keyshortcuts="U"
            disabled={busy ? busy.action !== "undo" : d.ro || !d.s.connected}
            pending={busy?.action === "undo" ? "sending" : false}
            onClick={() => void d.undo(s.key)}
          >
            <Undo2 size={13} aria-hidden />
            Undo
          </Button>
        </div>
      </section>
    </AnswerBar>
  );
}

/** Why a card closed without an answer: the word, and what it means. */
const CLOSED: Record<string, [string, string]> = {
  replaced: ["Replaced", "A newer card took its place."],
  withdrawn: ["Withdrawn", "The orchestrator took it back."],
  ended: ["Ended", "The item ended while it was open."],
  "set aside": ["Set aside", "It was left for later."],
};

/** How long the round a link led to stands out. */
const MARKED_MS = 4000;

/** One round: what a closed card asked, what the maintainer answered, and what the orchestrator reported on it. `went`:
 *  a link led here, so it comes into view and stands out for a moment. */
function Round({ d, k, h, went }: { d: Desk; k: string; h: HistoryRecord; went?: number }) {
  const ref = useRef<HTMLLIElement>(null);
  const { dispatch } = d;
  useEffect(() => {
    const el = ref.current;
    if (!went || !el) return;
    // the longer ones from their top on
    el.scrollIntoView({ block: el.offsetHeight > window.innerHeight / 2 ? "start" : "center" });
    const t = setTimeout(() => dispatch({ type: "seen", seq: went }), MARKED_MS);
    return () => clearTimeout(t);
  }, [went, dispatch]);
  const said = h.answer && saidOf(h.answer);
  const closed = h.closed && h.closed !== "answered" ? CLOSED[h.closed] || [h.closed, ""] : null;
  return (
    <li
      ref={ref}
      data-record={h.n}
      data-marked={went ? "" : undefined}
      className={clsx(
        "scroll-mt-4 border-t border-surface-700 py-3 text-note transition-[background-color,box-shadow] duration-500 first:border-t-0 first:pt-0 last:pb-0",
        // no part of its size, so that nothing moves when it goes
        went && "rounded-xs bg-accent-500/15 shadow-[0_0_0_0.5rem_color-mix(in_srgb,var(--color-accent-500)_15%,transparent)]",
      )}
    >
      <dl className="m-0 grid min-w-0 gap-2">
        <Labeled data-asked label="Asked" at={h.at}>
          <span className="float-right ml-2 text-xs text-text-muted">Card {h.n}</span>
          <Body d={d} k={`${k}:card:${h.n}`} text={h.body || ""} most={ASKED_SHOWN} what={`what card ${h.n} asked`} className="" />
          {arr(h.questions).map((q) => (
            <p key={q.id} className="m-0 leading-6">
              <Chip>{q.header}</Chip>
              {q.text}
            </p>
          ))}
          {h.replies ? (
            <p data-record-replies className="m-0 text-text-secondary">
              With {h.replies === 1 ? "1 drafted reply" : `${h.replies} drafted replies`}.
            </p>
          ) : null}
        </Labeled>
        {said && (
          <Labeled data-said label="You" at={h.answer!.at || h.closedAt}>
            {(said.what || h.answer!.from) && (
              <p data-record-answer className="m-0 font-semibold">
                {said.what} {h.answer!.from && <Chip>in the terminal</Chip>}
              </p>
            )}
            {said.changed && (
              <p data-record-changed className="m-0 text-text-secondary">
                {said.changed[0].toUpperCase() + said.changed.slice(1)}
              </p>
            )}
            {arr(h.answer!.others).map((x) => (
              <div key={x.header} data-record-other className="border-l-2 border-accent-500/60 pl-2">
                <Words d={d} more={x.more} what={`your answer to ${x.header} on card ${h.n}`}>
                  {x.header}: {x.text}
                </Words>
              </div>
            ))}
            {said.text && (
              <div data-record-text className="border-l-2 border-accent-500/60 pl-2">
                {h.answer!.more ? (
                  <Words d={d} more={h.answer!.more} what={`your words on card ${h.n}`}>
                    {said.text}
                  </Words>
                ) : (
                  <CutText what={`your words on card ${h.n}`}>{said.text}</CutText>
                )}
              </div>
            )}
            <SentFiles d={d} files={h.answer!.files} />
          </Labeled>
        )}
        {closed && (
          <Labeled data-closed label="Closed" at={h.closedAt}>
            <p className="m-0 text-text-secondary">
              <Chip>{closed[0]}</Chip>
              {closed[1]}
            </p>
          </Labeled>
        )}
        {arr(h.reports).map((r, i) => (
          <Labeled key={i} data-report label={i ? undefined : "Result"} at={r.at}>
            <Markdown text={r.text} />
          </Labeled>
        ))}
      </dl>
    </li>
  );
}

/** The item's earlier cards, newest first, a round each. Folded while a card waits for an answer, and when they are
 *  many; else the last round is the news. */
function History({ d, c }: { d: Desk; c: Item }) {
  const w = wentTo(d.s);
  const l = roundsOf(c, w);
  const led = w && !w.folded && l.some((h) => h.n === w.n) ? w : null;
  const marked = led && !led.seen ? led.seq : undefined;
  const folds = (c.state || "open") === "open" || l.length > 3;
  // a choice for either start: a fold opened on an item at work is no reason to open it under the next card
  const key = `${c.key}:history${folds ? "" : "-folded"}`;
  const open = !!led || !!d.s.open[key] === folds;
  if (!l.length) return null;
  return (
    <section aria-label="History" data-history className={clsx(BOX, "mt-6 max-w-2xl aside:mt-3 aside:rounded-none aside:border-x-0 aside:border-b-0 aside:px-0")}>
      <Fold
        open={open}
        onToggle={(o) => {
          if (led) d.dispatch({ type: "seen", seq: led.seq, folded: true });
          d.dispatch({ type: "toggle", key, open: o === folds });
        }}
        label={<h4 className="m-0 min-w-0 truncate text-note font-medium">{historyLine(l)}</h4>}
      >
        <ol className="m-0 list-none p-0">
          {l.slice().reverse().map((h, i) => (
            <Round key={`${h.n}-${i}`} d={d} k={c.key} h={h} went={h.n === led?.n ? marked : undefined} />
          ))}
        </ol>
      </Fold>
    </section>
  );
}

/** What the orchestrator takes "this" to mean, while a session is open beside the page: over the scrolled card, so it
 *  is seen while typing there. It sends nothing to the orchestrator. */
function About({ d }: { d: Desk }) {
  const { asks } = askOf(d.s, d.s.desk);
  const aside = d.s.aside === d.sel.key;
  if (!d.s.pane.session || !(asks || d.s.payload?.orch?.session)) return null;
  return (
    <div className="flex-none border-b border-surface-700 px-5 py-1.5 text-xs text-text-secondary">
      <div
        role="radiogroup"
        aria-labelledby="about-label"
        data-about-switch
        title="Sends nothing. It sets what the orchestrator takes “this” to mean when you type to it, until you open another card."
        className="flex flex-wrap items-center gap-x-2.5 gap-y-1"
      >
        <span id="about-label">To the orchestrator, “this” is</span>
        <Switch
          name="about"
          disabled={d.ro}
          options={([[THIS_CARD, false], [ELSE, true]] as const).map(([label, on]) => ({ label, on: aside === on, pick: () => d.dispatch({ type: "aside", on }) }))}
        />
      </div>
    </div>
  );
}

/** The card's place among those that wait, as the list beside it has them, and the ones before and after. */
export function Place({ d, k, className }: { d: Desk; k: string; className?: string }) {
  const all = inAll(d.s);
  const q = all ? queueOf(d.s) : ownQueue(d.s);
  const at = placeIn(q, d.s.desk, k);
  if (at < 0 || q.length < 2) return null;
  const step = (by: 1 | -1, label: string, Icon: typeof ChevronLeft) => (
    <Button
      small
      aria-label={label}
      title={label}
      disabled={!q[at + by]}
      onClick={() => d.dispatch(all ? { type: "step", by } : { type: "select", key: q[at + by].key, view: true })}
      className="border-transparent! bg-transparent! px-1!"
    >
      <Icon size={15} aria-hidden />
    </Button>
  );
  return (
    <span data-place className={clsx("flex-none items-center text-xs whitespace-nowrap text-text-secondary tabular-nums", className)}>
      {step(-1, "Previous card", ChevronLeft)}
      {at + 1} of {q.length}
      {step(1, "Next card", ChevronRight)}
    </span>
  );
}

/** In place of the card's button to its work session, once that was removed. */
export const SessionGone = ({ s, className }: { s: Item; className?: string }) =>
  s.sessionGone && (
    <span data-session-gone title="The session that worked on this was removed" className={clsx("inline-flex items-center gap-1.5 text-xs text-text-muted", className)}>
      <Unplug size={13} aria-hidden className="flex-none" />
      Work session gone
    </span>
  );

/** Under the card beside the list, as under the phone's (App.tsx): its place, and what can be done with it. A question
 *  opens over it. */
function FootBar({ d, s, c, full }: { d: Desk; s: Item; c: Item; full: boolean }) {
  const [asking, setAsking] = useState(false);
  const folded = useBeside(d); // the line over the card has its place
  const onAll = inAll(d.s);
  const n = askedAbout(c);
  const refused = msgOf(d.s, `ask:${s.key}`);
  const what = c.card ? "card" : n ? "item's last card" : "item";
  return (
    <>
      {full && asking && !d.ro && <AskAbout d={d} c={c} n={n} close={() => setAsking(false)} />}
      {refused && <Msg className="flex-none border-t border-surface-700 px-5 py-2">{refused}</Msg>}
      <footer className="flex-none border-t border-surface-700 px-3 py-2">
        <UndoRow d={d}>
          <div className="flex h-8 items-center justify-end gap-1.5 tap:h-11">
            {(onAll || !folded) && <Place d={d} k={s.key} className="mr-auto flex" />}
            {full && !d.ro && (
              <Button small aria-label={`Ask about this ${what}`} aria-expanded={asking} onClick={() => setAsking(!asking)}>
                <MessageSquare size={14} aria-hidden />
                <span>
                  Ask<span className="hidden @[46rem]:inline"> about this {what}</span>
                </span>
              </Button>
            )}
            {s.session && !s.sessionGone && (
              <OpenSession d={d} id={s.session} newTab>
                Work session
              </OpenSession>
            )}
            <SessionGone s={s} className="px-2" />
          </div>
        </UndoRow>
      </footer>
    </>
  );
}

/** The side of a wide card whose item has session panes: the panes take the whole height, and About swaps in the
 *  item's context, updates and history. */
function SideView({ d, F, read }: { d: Desk; F: Item; read: boolean }) {
  const [about, setAbout] = useState(false);
  if (!about)
    return (
      <Panes
        d={d}
        c={F}
        className="min-h-0 flex-1"
        trailing={
          <button
            type="button"
            data-panes-about
            onClick={() => setAbout(true)}
            className="flex-none cursor-pointer rounded-md px-2 py-0.5 text-xs font-medium text-text-secondary hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 tap:min-h-11 tap:px-3"
          >
            About
          </button>
        }
      />
    );
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-none items-center gap-2 border-b border-surface-700/70 pb-1.5">
        <h4 className="m-0 min-w-0 flex-1 text-note font-medium">About</h4>
        <button
          type="button"
          data-open-panes
          onClick={() => setAbout(false)}
          className="flex-none cursor-pointer rounded-md px-2 py-0.5 text-xs font-medium text-text-secondary hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 tap:min-h-11 tap:px-3"
        >
          Session panes
        </button>
      </div>
      <div className="scroll-box min-h-0 flex-1 pt-2">
        <Context d={d} c={F} />
        {!read && <Updates d={d} c={F} />}
        <History d={d} c={F} />
      </div>
    </div>
  );
}

/** The card on a desktop: what it is, what it asks with the buttons in view over it, and beside that, where there is
 *  room, what there is to know about the item. Each side scrolls on its own. */
function WideCard({ d, s }: { d: Desk; s: Item }) {
  const { F, c, shown, cut, asks, sent, msg, folds, context } = partsOf(d, s);
  const all = useRef<HTMLElement>(null);
  const room = useRoom(all, 46);
  const left = useScroll<HTMLDivElement>(`${d.s.desk}:card`, s.key);
  const [sheet, setSheet] = useState<string | null>(null);
  const news = !!F && updatesOf(F).length > 0;
  // with no card to answer, the updates are what there is to read
  const read = !asks && !sent && news;
  const beside = room && !!F && (hasContext(F) || arr(F.history).length > 0 || (news && !read)) && (asks || sent || read || !!F.card?.body);
  return (
    <article ref={all} aria-label={`${refOf(s)} ${titleOf(s)}`} className="@container flex min-h-0 flex-1 flex-col">
      <About d={d} />
      <header className="flex-none border-b border-surface-700 px-5 pt-2.5 pb-1.5">
        <h3 title={titleOf(s)} tabIndex={-1} className="m-0 line-clamp-3 text-base leading-snug font-semibold text-text-primary outline-none select-text">{titleOf(s)}</h3>
        <Facts d={d} s={s} c={c} context={!beside && folds} panes={!beside && F ? () => setSheet(s.key) : undefined} />
      </header>
      <div className="flex min-h-0 flex-1">
        <div className="flex min-w-0 flex-1 flex-col">
          <div ref={left} className="scroll-box min-h-0 flex-1 px-5 [scrollbar-gutter:stable]">
            <div className="flex min-h-full flex-col pb-4 *:max-w-[46rem] has-data-answer-bar:pb-0 *:data-answer-bar:max-w-none">
              <Notes d={d} s={s} c={c} />
              {F && !beside && context && <Context d={d} c={F} className={OPENED} />}
              {F && <CardText d={d} k={s.key} text={F.card?.body || ""} />}
              {F?.card?.diff && <Change text={F.card.diff} />}
              {shown && <Pictures key={`${s.key} ${shown.n}`} d={d} k={s.key} card={shown} />}
              {!F && <Skeleton />}
              {cut && <Msg className="mt-4">{CUT_MSG}</Msg>}
              {asks && <Ask d={d} c={F!} msg={msg} />}
              {sent && <Sent d={d} s={s} c={c} />}
              {msg && !asks && <Msg className="mt-2">{msg}</Msg>}
              {F && (read || !beside) && <Updates d={d} c={F} whole={read && beside} />}
              {F && !beside && <History d={d} c={F} />}
            </div>
          </div>
        </div>
        {beside && (
          <Beside box={`${d.s.desk}:about`} what={s.key} fill={F?.panes?.length ? true : false}>
            {F && arr(F.panes).length ? (
              <SideView d={d} F={F} read={read} />
            ) : (
              <>
                <Context d={d} c={F} />
                {!read && <Updates d={d} c={F} />}
                <History d={d} c={F} />
              </>
            )}
          </Beside>
        )}
      </div>
      <FootBar d={d} s={s} c={c} full={!!F} />
      {sheet === s.key && <PanesSheet d={d} c={F || s} onClose={() => setSheet(null)} />}
    </article>
  );
}

/** The side of a wide card, which comes and goes with the room and the whole item: its own component, so that its scroll
 *  position is kept from when it shows. */
function Beside({ box, what, fill, children }: { box: string; what: string; fill?: boolean; children: ReactNode }) {
  const ref = useScroll<HTMLElement>(box, what);
  return (
    <aside
      ref={ref}
      data-aside
      aria-label="About the item"
      className={clsx(
        "min-h-0 w-[clamp(17rem,34cqw,27rem)] flex-none border-l border-surface-700 px-4 pb-4",
        fill ? "flex flex-col pt-3" : "scroll-box pt-1",
      )}
    >
      {children}
    </aside>
  );
}

/** What of the item is here to show, and whether its card takes an answer. */
function partsOf(d: Desk, s: Item) {
  const F = d.full(s.key);
  const c = F || s;
  const st = s.state || "open";
  const cut = !!F?.card?.cut;
  // on its way back it is the form already, so that the answer does not flash up in between
  const back = st === "answered" && d.s.busy[s.key]?.action === "undo";
  const asks = !!F?.card && !cut && (st === "open" || back);
  // the context folds away while there is something else to read
  const folds = !!F && hasContext(F) && (!!F.card || updatesOf(F).length > 0);
  return {
    F,
    c,
    cut,
    shown: c.card || s.card, // an item too long for the entry comes without its card
    asks,
    sent: st === "answered" && !asks,
    msg: msgOf(d.s, s.key),
    folds,
    context: !folds || !!d.s.open[contextKey(s)],
  };
}

function PhoneCard({ d, s }: { d: Desk; s: Item }) {
  const { F, c, shown, cut, asks, sent, msg, folds, context } = partsOf(d, s);
  const ref = useScroll<HTMLDivElement>(`${d.s.desk}:card`, s.key);
  const [sheet, setSheet] = useState<string | null>(null);
  return (
    <div ref={ref} className="scroll-box min-h-0 flex-1 px-5 pt-4 pointer-fine:[scrollbar-gutter:stable] max-sm:px-4">
      <article aria-label={`${refOf(s)} ${titleOf(s)}`} className="flex flex-col pb-4">
        <header>
          <h3 tabIndex={-1} className="m-0 text-base leading-snug font-semibold text-text-primary outline-none select-text">{titleOf(s)}</h3>
          <Facts d={d} s={s} c={c} context={folds} panes={F ? () => setSheet(s.key) : undefined} />
          <Notes d={d} s={s} c={c} />
        </header>
        {F && context && <Context d={d} c={F} className={OPENED} />}
        {F && <CardText d={d} k={s.key} text={F.card?.body || ""} />}
        {F?.card?.diff && <Change text={F.card.diff} />}
        {shown && <Pictures key={`${s.key} ${shown.n}`} d={d} k={s.key} card={shown} />}
        {!F && <Skeleton />}
        {cut && <Msg className="mt-4">{CUT_MSG}</Msg>}
        {asks && <Ask d={d} c={F!} msg={msg} />}
        {sent && <Sent d={d} s={s} c={c} />}
        {msg && !asks && <Msg className="mt-2">{msg}</Msg>}
        {msgOf(d.s, `ask:${s.key}`) && <Msg className="mt-2">{msgOf(d.s, `ask:${s.key}`)}</Msg>}
        {F && <Updates d={d} c={F} />}
        {F && <History d={d} c={F} />}
      </article>
      {sheet === s.key && <PanesSheet d={d} c={F || s} onClose={() => setSheet(null)} />}
    </div>
  );
}

export function CardView(p: { d: Desk; s: Item }) {
  return usePhone() ? <PhoneCard {...p} /> : <WideCard {...p} />;
}

/** A question about the card, over the bar under it on a desktop (a phone has Ask in that bar, App.tsx). It answers on
 *  the item's feed; the card stays as it is. */
function AskAbout({ d, c, n, close }: { d: Desk; c: Item; n?: number; close: () => void }) {
  const text = askedText(d.s, c.key);
  const sending = !!d.s.busy[`ask:${c.key}`];
  const field = `ask:${c.key}`;
  const speech = useSpeech(field);
  const put = (text: string) => d.dispatch({ type: "typed", desk: askKey(d.s.desk, c.key), text });
  const attach = { files: d.files, box: askBox(askKey(d.s.desk, c.key)) };
  const { any, waits } = useAttached(d.files, attach.box);
  const done = useCloseSent(close);
  const send = async () => {
    if ((text.trim() || any) && !waits && !tooMany(text) && !sending && !speech.busy) done(await d.ask(c.key, n, text.trim()));
  };
  const sendSpoken = useSendTo(String(n), () => void send());
  return (
    <div data-ask-about className="grid flex-none gap-2 border-t border-surface-700 px-5 py-2.5 text-xs *:max-w-[46rem]">
      <SpokenField
        field={field}
        put={put}
        attach={attach}
        onSend={sendSpoken}
        hints={[titleOf(c), c.repo || ""].filter(Boolean)}
        autoFocus
        value={text}
        rows={2}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            if (!e.repeat) void send();
          } else if (e.key === "Escape") {
            e.stopPropagation();
            close();
          }
        }}
        aria-label={`Your question about ${refOf(c)} ${titleOf(c)}`}
        placeholder={`Your question about ${refOf(c)}`}
        className="font-[inherit]"
      />
      <SpokenProblem field={field} />
      <TooLong text={text} />
      <span className="flex flex-wrap items-center gap-2">
        <Button small main disabled={!(text.trim() || any) || waits || !!tooMany(text) || sending || speech.busy} onClick={() => void send()}>
          Send
        </Button>
        <Button small onClick={close}>
          Cancel
        </Button>
      </span>
    </div>
  );
}

/** Where the body goes while the full card is on its way. */
function Skeleton() {
  const bar = "h-3 rounded bg-surface-800 motion-safe:animate-pulse";
  return (
    <div role="status" aria-label="Loading the full card" className="mt-3 space-y-3 py-1">
      <span className="sr-only">Loading the full card…</span>
      {[0.32, 0.24, 0.4].map((w) => (
        <div key={w} className="flex items-center gap-2 border-b border-surface-700 pb-3">
          <div className={clsx(bar, "size-3")} />
          <div className={bar} style={{ width: `${w * 100}%` }} />
        </div>
      ))}
    </div>
  );
}

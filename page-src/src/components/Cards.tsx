// The open item: its header (link, title, stage, head, state), the orchestrator's body, the
// card's choices, shown texts, media and checklist, then the buttons the payload lists. Every
// word here is the payload's: nothing is a desk's own.
import clsx from "clsx";
import { ChevronRight, CircleAlert, File as FileIcon, Image as ImageIcon, Info, MessageSquarePlus, TriangleAlert, Video } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import {
  answerOf,
  ARM_MS,
  arr,
  choose,
  BODY_SHOWN,
  BRING_BACK,
  btnId,
  cardStatus,
  CUT_MSG,
  cutAtLine,
  did,
  humanize,
  kindRound,
  mediaName,
  mediaOf,
  msgOf,
  ENDED,
  NEED_STATES,
  ordered,
  posterOf,
  primaryOf,
  refOf,
  shownImage,
  roundOf,
  stageWords,
  tickedButton,
  tickedOf,
  titleOf,
  UNDO,
  unanswered,
  when,
  type CardStatus,
} from "../model";
import type { CardAction, FormQuestion, HistoryEntry, InlineComment, Item, MediaItem, Related as RelatedRow } from "../types";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { Actions, RowActions } from "./Actions";
import { hasFolds } from "../sanitize";
import { type Folds, Markdown } from "./Markdown";
import { NoteSheet } from "./NoteSheet";
import { OpenSession } from "./OpenSession";
import { Button, Chip, CopyLink, Fold, Msg, ShortLink } from "./ui";

const isCut = (c: Item) => !!(c.cut || c.card?.cut);

/** The header: the item's link and title, then its stage, card kind, head and session. */
function Head({ d, s, c, row }: { d: Desk; s: Item; c: Item; row: ReactNode }) {
  const p = d.s.payload;
  const ref = refOf(s);
  const { stage, kind } = stageWords(p, { ...c, stage: c.stage || s.stage });
  return (
    <>
      <header>
        <h3 className="m-0 text-[15px] leading-snug font-semibold text-balance text-text-primary select-text">
          {s.url?.startsWith("https://") ? (
            <ShortLink url={s.url} label={ref} className="mr-1 align-baseline" />
          ) : (
            <span data-ref className="mr-1 font-mono text-xs font-medium text-text-secondary">
              {ref}
            </span>
          )}{" "}
          <span>{titleOf(s)}</span>
        </h3>
        <p className="mt-1 mb-0 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-[13px] text-text-secondary">
          {stage && (
            <span data-stage className="font-medium text-text-primary">
              {stage}
            </span>
          )}
          {kind && <span data-kind-label>· {kind}</span>}
          {s.author && <span data-author>· {s.author}</span>}
          {s.head7 && (
            <span data-head title="The head this card's decision is bound to">
              · <code className="font-mono text-xs text-text-secondary">{s.head7}</code>
            </span>
          )}
          {s.session && !s.sessionGone && (
            // on a phone the session button sits in the card's top bar (App Back)
            <OpenSession d={d} id={s.session} className="ml-1.5 max-[719px]:hidden">
              Open session
            </OpenSession>
          )}
        </p>
      </header>
      {/* outside the header: a sticky row sticks within its parent, here the whole card */}
      {row}
    </>
  );
}

/** Related items and sessions under the header: the PR a stack sits on, a new review at work. */
function Related({ d, s }: { d: Desk; s: Item }) {
  const l = arr<RelatedRow>(s.related).filter((r) => r && r.label);
  if (!l.length) return null;
  const known = new Set(arr(d.s.payload?.items).map((it) => it.key));
  return (
    <ul data-related className="m-0 mt-2 list-none space-y-1 p-0 text-[13px] text-text-secondary">
      {l.map((r, i) => (
        <li key={i} data-related-row={r.label} className="flex flex-wrap items-center gap-x-1.5 gap-y-1">
          <span className="font-medium text-text-primary">{r.label}</span>
          {arr(r.items).map((x, j) =>
            x.key && known.has(x.key) ? (
              <button
                key={j}
                type="button"
                data-related-key={x.key}
                onClick={() => d.dispatch({ type: "select", key: x.key!, view: true })}
                className="cursor-pointer font-mono text-xs text-text-secondary underline-offset-2 hover:text-text-primary hover:underline focus-visible:outline-2 focus-visible:outline-accent-500"
              >
                #{x.num}
              </button>
            ) : x.url?.startsWith("https://") ? (
              <ShortLink key={j} url={x.url} label={`#${x.num}`} />
            ) : (
              <span key={j} className="font-mono text-xs">
                #{x.num}
              </span>
            ),
          )}
          {r.text && <span>{r.text}</span>}
          {r.session && (
            <OpenSession d={d} id={r.session} className="ml-1">
              Open session
            </OpenSession>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Where folds in a body keep their open state while the page is open. */
function foldsOf(d: Desk, id: string): Folds {
  return { id, open: d.s.open, set: (key, open) => d.dispatch({ type: "toggle", key, open }) };
}

/** The orchestrator's markdown and HTML, cut at a line past BODY_SHOWN with the rest under
 *  "more", unless it has folds of its own: then it shows whole. Before it writes one, a card says so. */
function Body({ d, k, text, card }: { d: Desk; k: string; text: string; card: boolean }) {
  if (!text.trim())
    return card ? (
      <p data-body="none" className="mt-3 mb-0 text-sm text-text-muted italic">
        No note yet
      </p>
    ) : null;
  const [shown, rest] = hasFolds(text) ? [text, ""] : cutAtLine(text, BODY_SHOWN);
  const key = `${k}:more`;
  const more = !!d.s.open[key];
  return (
    <div data-body className="card-brief mt-3 text-sm select-text">
      <Markdown text={more || !rest ? text : shown} folds={foldsOf(d, `${k}:body`)} />
      {rest && (
        <button
          type="button"
          aria-expanded={more}
          onClick={() => d.dispatch({ type: "toggle", key, open: !more })}
          className="mt-1 cursor-pointer text-[13px] text-text-secondary underline-offset-2 hover:text-text-primary hover:underline focus-visible:outline-2 focus-visible:outline-accent-500 tap:min-h-11"
        >
          {more ? "less" : "more"}
        </button>
      )}
    </div>
  );
}

const PANEL: Record<CardStatus["tone"], string> = {
  err: "border-status-error/40 bg-status-error/10",
  warn: "border-status-warning/40 bg-status-warning/10",
  info: "border-surface-700 bg-surface-850",
};

/** The item's state, and its result or refusal verbatim. */
function StatusPanel({ st }: { st: CardStatus }) {
  const Icon = st.tone === "err" ? CircleAlert : st.tone === "warn" ? TriangleAlert : Info;
  return (
    <section
      aria-label={st.title}
      role={st.tone === "err" ? "alert" : undefined}
      data-status-panel={st.tone}
      className={clsx("mb-3 rounded-lg border px-3 py-2 text-[13px]", PANEL[st.tone])}
    >
      <h4 className="m-0 flex items-center gap-2 text-[13px] font-semibold text-text-primary">
        <Icon
          size={15}
          aria-hidden
          className={clsx("flex-none", st.tone === "err" ? "text-status-error-text" : st.tone === "warn" ? "text-status-warning" : "text-text-secondary")}
        />
        {st.title}
      </h4>
      {st.text && (
        <p data-status-text className="m-0 mt-1 pl-6 whitespace-pre-wrap text-text-primary select-text [overflow-wrap:anywhere] max-sm:pl-0">
          {st.text}
        </p>
      )}
    </section>
  );
}

/** The card's options, side by side, the orchestrator's pick marked. */
function Choices({ d, c }: { d: Desk; c: Item }) {
  const l = arr(c.card?.choices);
  if (!l.length) return null;
  return (
    <section aria-label="Options" className="mt-4">
      <h4 className="m-0 mb-1.5 text-xs font-medium text-text-secondary">Options</h4>
      <ul className="m-0 grid list-none grid-cols-[repeat(auto-fit,minmax(12rem,1fr))] gap-2 p-0">
        {l.map((x) => (
          <li
            key={x.id}
            data-choice={x.id}
            data-pick={x.pick || undefined}
            className={clsx(
              "rounded-lg border px-3 py-2 text-[13px] select-text",
              x.pick ? "border-accent-500/70 bg-surface-850" : "border-surface-700",
            )}
          >
            <p className="m-0 flex items-center gap-2 font-semibold text-text-primary">
              <span className="min-w-0 flex-1">{x.label}</span>
              {x.pick && <Chip className="mr-0">Recommended</Chip>}
            </p>
            {x.text && (
              <div className="mt-1 text-text-primary">
                <Markdown text={x.text} folds={foldsOf(d, `${c.key}:choice:${x.id}`)} />
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** One question of a question card: its header, its text, an answer per option (one, or any
 *  for a multi question), and Other in the maintainer's own words. Real radios and checkboxes,
 *  so Tab, the arrow keys and Space work as anywhere. */
function FormQ({ d, k, q, off }: { d: Desk; k: string; q: FormQuestion; off: boolean }) {
  const a = answerOf(d.s.forms, k, q.id);
  const multi = !!q.multi;
  const set = (label: string | null, on: boolean) =>
    d.dispatch({ type: "form", key: k, qid: q.id, value: choose(a, multi, label, on) });
  const name = `${k}:${q.id}`;
  const type = multi ? "checkbox" : "radio";
  const box = (on: boolean) =>
    clsx(
      "rounded-lg border transition-colors",
      on ? "border-accent-500/70 bg-surface-850" : "border-surface-700 hover:bg-surface-850",
    );
  const input = "mt-0.5 size-4 flex-none accent-brand-500 tap:size-5";
  return (
    <fieldset data-question={q.id} disabled={off} className="m-0 min-w-0 border-0 p-0">
      <legend className="mb-1.5 p-0 text-sm text-text-primary">
        <span data-header className="mr-2 inline-block rounded bg-surface-800 px-1.5 py-0.5 align-[1px] text-[11px] font-medium text-text-secondary">
          {q.header}
        </span>
        <span className="font-medium">{q.text}</span>
        {multi && <span className="ml-1.5 text-[13px] text-text-secondary">Pick any</span>}
      </legend>
      <div className="grid gap-1.5">
        {q.options.map((o) => {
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
                {o.text && <span className="block text-[13px] text-text-secondary">{o.text}</span>}
              </span>
            </label>
          );
        })}
        <div data-option="Other" className={clsx(box(!!a.otherOn), "px-3 py-1.5 tap:py-2")}>
          <label className="flex min-h-6 cursor-pointer items-start gap-2.5 tap:min-h-9">
            <input type={type} name={name} checked={!!a.otherOn} onChange={(e) => set(null, e.target.checked)} className={input} />
            <span className="text-sm font-medium text-text-primary">Other</span>
          </label>
          <input
            type="text"
            value={a.other}
            maxLength={1000}
            aria-label={`${q.header}: your own answer`}
            placeholder="Your own answer"
            data-other={q.id}
            onChange={(e) => {
              const text = e.target.value;
              const next = text.trim() ? choose(a, multi, null, true) : a;
              d.dispatch({ type: "form", key: k, qid: q.id, value: { ...next, other: text } });
            }}
            className="mt-1.5 block h-8 w-full rounded-lg border border-surface-700 bg-surface-900 px-2.5 text-sm text-text-primary placeholder:text-text-dim focus-visible:outline-2 focus-visible:outline-accent-500 tap:h-11 tap:text-base"
          />
        </div>
      </div>
    </fieldset>
  );
}

/** A question card's form; Submit acts once every question has an answer. */
function Form({ d, c, off }: { d: Desk; c: Item; off: boolean }) {
  const qs = arr(c.card?.questions);
  if (!qs.length) return null;
  const left = unanswered(c, d.s.forms);
  return (
    <section aria-label="Questions" data-form className="mt-4 grid max-w-2xl gap-5">
      {qs.map((q) => (
        <FormQ key={q.id} d={d} k={c.key} q={q} off={off} />
      ))}
      {left.length > 0 && !off && (
        <p data-form-left className="m-0 text-[13px] text-text-secondary">
          {qs.length > 1 ? `Answer each question to submit: ${left.join(", ")} left.` : "Pick an answer to submit."}
        </p>
      )}
    </section>
  );
}

/** A question card already answered: each question and the answer it got. */
function Answered({ c }: { c: Item }) {
  const qs = arr(c.card?.questions);
  if (!qs.length) return null;
  return (
    <section aria-label="Questions" data-form="read" className="mt-4 grid gap-2">
      {qs.map((q) => (
        <p key={q.id} className="m-0 text-sm text-text-primary">
          <span className="mr-2 inline-block rounded bg-surface-800 px-1.5 py-0.5 text-[11px] font-medium text-text-secondary">{q.header}</span>
          {q.text}
        </p>
      ))}
    </section>
  );
}

/** A task card's steps, each command in a block to copy. */
function Steps({ c }: { c: Item }) {
  const l = arr(c.card?.steps);
  if (!l.length) return null;
  return (
    <section aria-label="Steps" data-steps className="mt-4">
      <h4 className="m-0 mb-1.5 text-xs font-medium text-text-secondary">Steps</h4>
      <ol className="m-0 list-none space-y-2.5 p-0">
        {l.map((x, i) => (
          <li key={i} data-step className="flex gap-2.5 text-sm">
            <span aria-hidden className="mt-px w-4 flex-none text-right font-mono text-xs text-text-muted">
              {i + 1}
            </span>
            <div className="min-w-0 flex-1">
              {x.text && <p className="m-0 text-text-primary select-text [overflow-wrap:anywhere]">{x.text}</p>}
              {x.command && (
                <div data-command className={clsx("flex items-center gap-1 rounded-lg border border-surface-700 bg-surface-850 py-1 pr-1 pl-3", x.text && "mt-1")}>
                  <pre className="m-0 min-w-0 flex-1 py-0.5 font-mono text-[13px] whitespace-pre-wrap text-text-primary select-text [overflow-wrap:anywhere]">
                    {x.command}
                  </pre>
                  <CopyLink url={x.command} />
                </div>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** What the card acts on: the PR it names, a stack bottom first, the issue a comment goes on. */
function Targets({ c }: { c: Item }) {
  const l = arr(c.card?.targets);
  if (!l.length) return null;
  const stack = l.length > 1;
  return (
    <section aria-label="Acts on" data-targets className="mt-3">
      <h4 className="m-0 mb-1 text-xs font-medium text-text-secondary">{stack ? "Acts on, bottom first" : "Acts on"}</h4>
      <ol className={clsx("m-0 list-none p-0", stack ? "space-y-1" : "")}>
        {l.map((t, i) => (
          <li key={i} data-target={t.label} className="flex min-w-0 flex-wrap items-baseline gap-x-2 text-[13px]">
            {stack && (
              <span aria-hidden className="w-4 flex-none text-right font-mono text-xs text-text-muted">
                {i + 1}
              </span>
            )}
            {t.url ? (
              <a
                href={t.url}
                target="_blank"
                rel="noreferrer"
                className="font-mono text-xs font-medium text-text-primary underline decoration-surface-600 underline-offset-2 hover:decoration-text-secondary focus-visible:outline-2 focus-visible:outline-accent-500 tap:inline-flex tap:min-h-11 tap:items-center"
              >
                {t.label}
              </a>
            ) : (
              <span className="font-mono text-xs font-medium text-text-primary">{t.label}</span>
            )}
            {t.text && <span className="min-w-0 text-text-secondary [overflow-wrap:anywhere]">{t.text}</span>}
            {t.head7 && <span className="font-mono text-xs text-text-muted">{t.head7}</span>}
          </li>
        ))}
      </ol>
    </section>
  );
}

const PR_STATE: Record<string, string> = { open: "Open", merged: "Merged", closed: "Closed" };

/** The item's pull requests, when it has several. */
function Prs({ c }: { c: Item }) {
  const l = arr(c.prs);
  if (!l.length) return null;
  return (
    <section aria-label="Pull requests" data-prs className="mt-4">
      <h4 className="m-0 mb-1.5 text-xs font-medium text-text-secondary">
        Pull requests <span className="font-mono text-text-muted">{l.length}</span>
      </h4>
      <ul className="m-0 list-none space-y-1 p-0">
        {l.map((x, i) => (
          <li key={i} data-pr={x.label} className="flex min-w-0 flex-wrap items-baseline gap-x-2 text-[13px]">
            {x.url ? (
              <a
                href={x.url}
                target="_blank"
                rel="noreferrer"
                className="font-mono text-xs font-medium text-text-primary underline decoration-surface-600 underline-offset-2 hover:decoration-text-secondary focus-visible:outline-2 focus-visible:outline-accent-500 tap:inline-flex tap:min-h-11 tap:items-center"
              >
                {x.label}
              </a>
            ) : (
              <span className="font-mono text-xs text-text-primary">{x.label}</span>
            )}
            {x.base && <span className="text-text-secondary">into {x.base}</span>}
            <span className="text-xs text-text-muted">
              {[x.draft ? "Draft" : "", x.state ? PR_STATE[x.state] : x.url ? "" : "No PR yet"].filter(Boolean).join(" · ")}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

const ROLE: Record<string, string> = { work: "Work session", review: "Review session", job: "Session" };

/** The item's context at the top of every card: what the work is, where it came from, and what
 *  is happening now (the orchestrator's line, each session's aoe status, the last updates).
 *  Open unless the maintainer folded it on this item. */
function Context({ d, c }: { d: Desk; c: Item }) {
  const x = c.context;
  if (!x || !(x.about || x.origin || x.now)) return null;
  const key = `${c.key}:context-folded`;
  const open = !d.s.open[key];
  const recent = arr(c.updates).slice(-3).reverse();
  const sessions = arr(x.sessions);
  const row = "flex gap-3 max-sm:flex-col max-sm:gap-0.5";
  const dt = "w-14 flex-none pt-px text-xs font-medium text-text-secondary";
  return (
    <section aria-label="Context" data-context className="mt-3 rounded-lg border border-surface-700 bg-surface-850 px-3">
      <details
        open={open}
        onToggle={(e) => {
          const o = e.currentTarget.open;
          if (o !== open) d.dispatch({ type: "toggle", key, open: !o });
        }}
      >
        <summary className="flex min-h-9 cursor-pointer list-none items-center gap-1.5 text-[13px] font-medium text-text-secondary hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 tap:min-h-11 [&::-webkit-details-marker]:hidden">
          <ChevronRight size={14} aria-hidden className={clsx("flex-none transition-transform", open && "rotate-90")} />
          Context
        </summary>
        <dl className="m-0 grid min-w-0 gap-2.5 pb-3 text-[13px]">
          {x.about && (
            <div data-ctx="about" className={row}>
              <dt className={dt}>About</dt>
              <dd className="m-0 min-w-0 flex-1 text-text-primary select-text">
                <Markdown text={x.about} folds={foldsOf(d, `${c.key}:about`)} />
              </dd>
            </div>
          )}
          {x.origin && (
            <div data-ctx="origin" className={row}>
              <dt className={dt}>From</dt>
              <dd className="m-0 min-w-0 flex-1 text-text-primary select-text">
                <Markdown text={x.origin} />
                {x.originUrl && <ShortLink url={x.originUrl} className="mt-0.5 tap:min-h-11" />}
              </dd>
            </div>
          )}
          {(x.now || sessions.length > 0 || recent.length > 0) && (
            <div data-ctx="now" className={row}>
              <dt className={dt}>Now</dt>
              <dd className="m-0 min-w-0 flex-1 space-y-1 text-text-primary select-text">
                {x.now && <Markdown text={x.now} />}
                {sessions.map((s) => (
                  <p key={s.id} data-ctx-session={s.id} className="m-0 text-text-secondary">
                    {ROLE[s.role || ""] || "Session"} <span className="font-mono text-xs">{s.id.slice(0, 8)}</span>
                    {s.status ? `: ${s.status}` : ""}
                  </p>
                ))}
                {recent.length > 0 && (
                  <ol aria-label="Latest updates" className="m-0 list-none space-y-0.5 p-0">
                    {recent.map((u, i) => (
                      <li key={i} data-ctx-update className="flex gap-2 max-sm:flex-col max-sm:gap-0">
                        <time dateTime={u.at} className="flex-none text-xs text-text-muted tabular-nums">
                          {when(u.at)}
                        </time>
                        <span className="min-w-0 [overflow-wrap:anywhere]">{u.text}</span>
                      </li>
                    ))}
                  </ol>
                )}
              </dd>
            </div>
          )}
        </dl>
      </details>
    </section>
  );
}

/** The orchestrator's updates on the item, newest first. */
function Updates({ c }: { c: Item }) {
  const l = arr(c.updates).slice().reverse();
  if (!l.length) return null;
  return (
    <section aria-label="Updates" data-updates className="mt-4">
      <h4 className="m-0 mb-1.5 text-xs font-medium text-text-secondary">
        Updates <span className="font-mono text-text-muted">{l.length}</span>
      </h4>
      <ol className="m-0 list-none space-y-1.5 p-0">
        {l.map((u, i) => (
          <li key={i} data-update className="flex gap-3 text-[13px] max-sm:flex-col max-sm:gap-0">
            <time dateTime={u.at} className="w-28 flex-none text-xs text-text-muted tabular-nums max-sm:w-auto">
              {when(u.at)}
            </time>
            <span className="min-w-0 flex-1 text-text-primary select-text [overflow-wrap:anywhere]">{u.text}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Review comments on lines of the diff: each one's file and line, then its text. */
function InlineList({ l }: { l: InlineComment[] }) {
  return (
    <ol data-inline className="m-0 list-none space-y-2 p-0">
      {l.map((x, i) => (
        <li key={i} className="border-t border-surface-700 pt-2 first:border-t-0 first:pt-0">
          <p className="m-0 mb-0.5 font-mono text-xs text-text-secondary [overflow-wrap:anywhere]">
            {x.path}
            {x.line ? `:${x.line}` : ""}
          </p>
          <Markdown text={x.text || ""} />
        </li>
      ))}
    </ol>
  );
}

/** The texts a click posts, verbatim: plain as written, markdown rendered, inline comments listed. */
function ShownTexts({ d, c }: { d: Desk; c: Item }) {
  const l = arr(c.card?.shown).filter((x) => (Array.isArray(x.text) ? x.text.length : x.text));
  if (!l.length) return null;
  return (
    <>
      {l.map((x) => (
        <section key={x.field} aria-label={x.label} data-shown={x.field} className="mt-4">
          <h4 className="m-0 mb-1 text-xs font-medium text-text-secondary">{x.label}</h4>
          <div className="rounded-lg border border-surface-700 bg-surface-850 px-4 py-3 text-sm select-text">
            {Array.isArray(x.text) ? (
              <InlineList l={x.text} />
            ) : x.format === "plain" ? (
              <pre data-plain className="m-0 font-mono text-[13px] whitespace-pre-wrap [overflow-wrap:anywhere]">
                {x.text}
              </pre>
            ) : (
              <Markdown text={x.text} folds={foldsOf(d, `${c.key}:shown:${x.field}`)} />
            )}
          </div>
        </section>
      ))}
    </>
  );
}

const MEDIA_ICON = { video: Video, image: ImageIcon, file: FileIcon };

/** The session's media pick. Only data: images render (the frame's CSP loads nothing else and
 *  plays no video): a video shows its poster frame, its caption, its link and why. */
function Media({ d, k }: { d: Desk; k: string }) {
  const items = mediaOf(d.s.payload, k);
  const [big, setBig] = useState<number | null>(null);
  const shown = big !== null && items[big] && shownImage(items[big]) ? items[big] : null;
  useEffect(() => {
    if (!shown) return;
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        setBig(null);
      }
    };
    addEventListener("keydown", key, true);
    return () => removeEventListener("keydown", key, true);
  }, [shown]);
  if (!items.length) return null;
  const caption = (m: MediaItem) =>
    m.caption && (
      <span data-media-caption className="block text-[13px] text-text-primary">
        {m.caption}
      </span>
    );
  return (
    <section aria-label="Images and videos" className="mt-4">
      <h4 className="m-0 mb-1 text-xs font-medium text-text-secondary">Images and videos</h4>
      <ul className="m-0 list-none space-y-2 p-0">
        {items.map((m, i) => {
          const Icon = MEDIA_ICON[m.kind] || FileIcon;
          if (shownImage(m))
            return (
              <li key={i} data-media-item={m.kind}>
                <figure className="m-0 inline-block max-w-full overflow-hidden rounded-lg border border-surface-700 bg-surface-850">
                  <button
                    type="button"
                    aria-expanded={big === i}
                    aria-label={`${m.caption || mediaName(m)}: view full size`}
                    title={m.caption || mediaName(m)}
                    onClick={() => setBig(big === i ? null : i)}
                    className="block cursor-zoom-in focus-visible:outline-2 focus-visible:outline-accent-500"
                  >
                    <img src={m.src} alt={m.caption || mediaName(m)} loading="lazy" data-media-img className="block max-h-60 max-w-full object-contain" />
                  </button>
                  {m.caption && <figcaption className="border-t border-surface-700 px-2 py-1 text-left">{caption(m)}</figcaption>}
                </figure>
              </li>
            );
          return (
            <li key={i} data-media-item={m.kind} className="flex items-start gap-2 text-[13px]">
              {posterOf(m) ? (
                <span className="relative flex-none overflow-hidden rounded-md border border-surface-700">
                  <img src={posterOf(m)} alt={`A frame of ${m.caption || mediaName(m)}`} data-media-poster loading="lazy" className="block h-16 w-auto max-w-32 object-cover" />
                  <Icon size={14} aria-hidden className="absolute right-1 bottom-1 rounded bg-black/60 p-0.5 text-white" />
                </span>
              ) : (
                <Icon size={14} aria-hidden className="mt-0.5 flex-none text-text-secondary" />
              )}
              <span className="min-w-0 flex-1">
                {caption(m) || <span className="block truncate text-text-primary">{mediaName(m)}</span>}
                {m.why && (
                  <span data-media-why className="block text-xs text-text-secondary">
                    {m.why}
                  </span>
                )}
              </span>
              {m.link?.startsWith("https://") && <CopyLink url={m.link} />}
            </li>
          );
        })}
      </ul>
      {shown && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={shown.caption || mediaName(shown)}
          data-media-full
          onClick={() => setBig(null)}
          className="fixed inset-0 z-50 flex cursor-zoom-out overflow-auto bg-black/80 p-4"
        >
          <img src={shown.src} alt={shown.caption || mediaName(shown)} className="m-auto max-w-none" />
        </div>
      )}
    </section>
  );
}

/** The card's checklist: what the click carries ticked. */
function Ticks({ d, c, off }: { d: Desk; c: Item; off: boolean }) {
  const l = arr(c.card?.ticks);
  if (!l.length) return null;
  const on = tickedOf(c, d.s.ticks);
  const set = (id: string, v: boolean) =>
    d.dispatch({ type: "tick", key: c.key, value: v ? [...on, id] : on.filter((x) => x !== id) });
  return (
    <section aria-label="Checklist" data-ticks className="mt-4">
      <h4 className="m-0 mb-1 text-xs font-medium text-text-secondary">Checklist</h4>
      <ul className="m-0 list-none p-0">
        {l.map((t) => (
          <li key={t.id} className="flex items-center gap-1">
            <label className="flex min-h-8 min-w-0 flex-1 cursor-pointer items-center gap-2 text-sm tap:min-h-11">
              <input
                type="checkbox"
                checked={on.includes(t.id)}
                disabled={off}
                onChange={(e) => set(t.id, e.target.checked)}
                className="size-4 flex-none accent-brand-500 tap:size-5"
              />
              <span className="min-w-0 [overflow-wrap:anywhere]">
                {t.label}
                {t.text && <span className="block text-xs text-text-secondary">{t.text}</span>}
              </span>
            </label>
            {t.url?.startsWith("https://") && <CopyLink url={t.url} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The switches the card's buttons need on before they act. */
function Switches({ d, c, off }: { d: Desk; c: Item; off: boolean }) {
  const l = arr(c.card?.actions).filter((a) => a.switch);
  if (!l.length) return null;
  const on = d.s.switches[c.key] || {};
  return (
    <div data-switches className="mt-4 space-y-1">
      {l.map((a) => (
        <label key={btnId(a)} className="flex min-h-8 cursor-pointer items-start gap-2 text-[13px] text-text-primary tap:min-h-11">
          <input
            type="checkbox"
            role="switch"
            aria-checked={!!on[a.action]}
            checked={!!on[a.action]}
            disabled={off}
            onChange={(e) => d.dispatch({ type: "switch", key: c.key, action: a.action, on: e.target.checked })}
            className="mt-0.5 size-4 flex-none accent-status-error tap:size-5"
          />
          <span className="min-w-0 [overflow-wrap:anywhere]">{a.switch}</span>
        </label>
      ))}
    </div>
  );
}

const choiceLabel = (h: HistoryEntry) =>
  typeof h.choice === "string" ? h.choice : h.choice?.label || h.choice?.id || "";

/** The item's closed cards, newest first. */
function History({ d, c }: { d: Desk; c: Item }) {
  const l = arr(c.history).slice().reverse();
  if (!l.length) return null;
  const key = `${c.key}:history`;
  return (
    <div className="mt-4" data-history>
      <Fold
        open={!!d.s.open[key]}
        onToggle={(o) => d.dispatch({ type: "toggle", key, open: o })}
        label="History"
        chips={<Chip className="mr-0">{l.length}</Chip>}
      >
        <ol className="m-0 list-none space-y-2 p-0">
          {l.map((h, i) => (
            <li key={i} className="border-t border-surface-700 pt-2 text-[13px] first:border-t-0 first:pt-0">
              <p className="m-0 flex flex-wrap items-baseline gap-x-1.5 text-text-secondary">
                <span className="font-medium text-text-primary">
                  {kindRound(d.s.payload, h.kind, roundOf(c.history, h.kind, l.length - 1 - i))}
                </span>
                {h.action && <span>· {h.label || humanize(h.action)}{choiceLabel(h) ? `: ${choiceLabel(h)}` : ""}</span>}
                {h.at && <span className="text-xs text-text-muted">{when(h.at)}</span>}
              </p>
              {h.note && <p className="m-0 mt-0.5 whitespace-pre-wrap text-text-primary [overflow-wrap:anywhere]">Your note: {h.note}</p>}
              {h.result && <p className="m-0 mt-0.5 whitespace-pre-wrap text-text-secondary [overflow-wrap:anywhere]">{h.result}</p>}
            </li>
          ))}
        </ol>
      </Fold>
    </div>
  );
}

/** The card pane: the card scrolls in its own box; on a phone its buttons stay pinned below. */
function Pane({ top, children, bar }: { top?: ReactNode; children: ReactNode; bar: ReactNode }) {
  return (
    <>
      {top}
      <div className="scroll-box min-h-0 flex-1 px-5 py-4 max-sm:px-4">{children}</div>
      {bar && (
        <div
          data-actions
          className={clsx(
            "flex-none border-t border-surface-700 bg-surface-900 px-5 py-3",
            "max-[719px]:float-control max-[719px]:mx-2 max-[719px]:mt-1 max-[719px]:mb-[calc(0.5rem+env(safe-area-inset-bottom,0px))] max-[719px]:rounded-2xl max-[719px]:px-3 max-[719px]:py-2",
          )}
        >
          {bar}
        </div>
      )}
    </>
  );
}

/** The decision controls: the buttons (the bar), the note box, the message. */
function useControls(d: Desk, s: Item, head: boolean) {
  const { s: st, dispatch, ro } = d;
  const k = s.key;
  const F = d.full(k);
  const c = F || s;
  const state = s.state || "open";
  const note = st.notes[k] || "";
  const noted = !!note.trim();
  const cut = !!F && isCut(F);
  const off = (!!st.busy[k] && !st.busy[k].loading) || ro || !st.connected;
  const arming = useArming(d, k);
  const quiet: boolean | "quiet" = !off && arming ? "quiet" : false;
  const tapped = st.busy[k]?.loading ? st.busy[k]?.action : undefined;
  const sending = tapped ? undefined : st.busy[k]?.action;
  const msg = msgOf(st, k);
  const [sheetFor, setSheetFor] = useState<string | null>(null);
  // a button that fills while a note is typed (Send back) takes over from the recommended one
  const prim = (noted && arr(c.card?.actions).find((a) => a.on_note)) || primaryOf(c);
  const acts = (() => {
    const l = ordered(c);
    return prim && l[0] !== prim ? [prim, ...l.filter((a) => a !== prim)] : l;
  })().filter((b) => tickedButton(c, b, st.ticks).show);
  const switches = st.switches[k] || {};
  const wantsNote = acts.some((a) => a.note && a.note !== "none");
  const sheetKey = `${k}:sheet`;
  const noteKey = `${k}:note`;

  // the tap focuses the (already mounted) sheet's field itself, so iOS raises its keyboard
  const openSheet = (b: CardAction | null) => {
    const t = document.querySelector<HTMLTextAreaElement>(`textarea[data-note-sheet-field="${CSS.escape(k)}"]`);
    if (t) {
      t.focus({ preventScroll: true });
      t.setSelectionRange(t.value.length, t.value.length);
    }
    setSheetFor(b ? btnId(b) : null);
    dispatch({ type: "toggle", key: sheetKey, open: true });
  };

  const btn = (b: CardAction, o: { inSheet?: boolean } = {}) => {
    const id = btnId(b);
    const main = prim === b;
    const needsNote = b.note === "required" && !noted && !b.variant;
    const switchOff = !!b.switch && !switches[b.action];
    const formLeft = !!b.form && unanswered(c, st.forms).length > 0;
    const tb = tickedButton(c, b, st.ticks);
    return (
      <Button
        key={id}
        aria-label={tb.label}
        main={main || (o.inSheet && noted)}
        tone={b.tone || "say"}
        data-kind={b.group || "decide"}
        data-action={b.action}
        data-choice={b.choice}
        data-variant={b.variant}
        data-primary={(main && !o.inSheet) || undefined}
        data-tone={b.tone}
        aria-keyshortcuts={main && !o.inSheet ? "Control+Enter Meta+Enter" : undefined}
        disabled={sending === id ? false : off || cut || switchOff || formLeft || !tb.ok || (o.inSheet && needsNote)}
        title={formLeft ? "Answer every question first" : undefined}
        pending={sending === id ? "sending" : tapped === id ? "quiet" : quiet}
        // on a phone a button that needs a note opens the note sheet first, with the button in it
        onClick={() => (!head && !o.inSheet && needsNote ? openSheet(b) : d.decide(k, b))}
      >
        {tapped === id ? "Loading the card…" : tb.label}
      </Button>
    );
  };

  const status = sending ? (
    <p role="status" className="m-0 mt-2 text-xs text-text-secondary" data-click-status>
      Sending…
    </p>
  ) : !F && NEED_STATES.includes(state) && !off ? (
    <p role="status" className="m-0 mt-2 text-xs text-text-secondary" data-click-status>
      Loading the card…
    </p>
  ) : null;
  const m = msg ? <Msg className="mt-2">{msg}</Msg> : null;

  const noteArea = (
    <textarea
      autoFocus={st.open[noteKey] === true && !st.notes[k]}
      value={note}
      onChange={(e) => dispatch({ type: "note", key: k, text: e.target.value })}
      rows={2}
      placeholder="Note (optional for most buttons)"
      aria-label={`Note on ${refOf(s)}`}
      data-note={k}
      disabled={ro}
      className="block min-h-16 w-full resize-y rounded-lg border border-surface-700 bg-surface-850 px-3 py-2 text-sm text-text-primary placeholder:text-text-dim focus-visible:outline-2 focus-visible:outline-accent-500 tap:text-base"
    />
  );
  const noteOpen = noted || !!st.open[noteKey];
  const addNote =
    head && wantsNote && !noteOpen && !ro ? (
      <Button key="note" className="border-transparent bg-transparent text-text-secondary" onClick={() => dispatch({ type: "toggle", key: noteKey, open: true })}>
        <MessageSquarePlus size={13} aria-hidden />
        Add a note
      </Button>
    ) : null;

  // on a phone: the note as typed, Edit note, and the sheet (mounted while closed)
  const sheetBtn = acts.find((a) => btnId(a) === sheetFor) || null;
  const phoneNote =
    !head && wantsNote && !ro ? (
      <div className="mt-4">
        {noted && (
          <p data-note-text className="m-0 mb-2 rounded-lg border border-surface-700 bg-surface-850 px-3 py-2 text-sm whitespace-pre-wrap text-text-primary [overflow-wrap:anywhere]">
            {note}
          </p>
        )}
        <Button className="border-transparent bg-transparent text-text-secondary" onClick={() => openSheet(null)}>
          <MessageSquarePlus size={13} aria-hidden />
          {noted ? "Edit note" : "Add a note"}
        </Button>
        <NoteSheet
          open={!!st.open[sheetKey]}
          title={`Note · ${refOf(s)}${sheetBtn ? ` · ${sheetBtn.label}` : ""}`}
          heading={`Note · ${refOf(s)}`}
          sub={titleOf(s)}
          label={`Note on ${refOf(s)}`}
          placeholder={sheetBtn?.note === "required" ? "Your note (needed for this button)" : "Your note (optional)"}
          noteKey={k}
          value={note}
          onChange={(text) => dispatch({ type: "note", key: k, text })}
          onClose={() => dispatch({ type: "toggle", key: sheetKey, open: false })}
          action={sheetBtn ? btn(sheetBtn, { inSheet: true }) : undefined}
        />
      </div>
    ) : null;

  const told = (text: ReactNode, ...x: ReactNode[]) => (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <p className="m-0 min-w-0 flex-1 basis-60 text-[13px] font-medium">{text}</p>
        {x}
      </div>
      {m}
    </>
  );
  const one = (action: typeof UNDO | typeof BRING_BACK, label: string) => (
    <Button
      key={action}
      main={action === BRING_BACK}
      data-primary={action === BRING_BACK || undefined}
      disabled={sending === action ? false : off}
      pending={sending === action ? "sending" : false}
      onClick={() => d.undo(k, action)}
    >
      {label}
    </Button>
  );
  const d0 = did(s.decision, arr(c.card?.actions));

  let bar: ReactNode = null;
  if (state === "decided") bar = told(<span data-queued>Queued: {d0 || "your decision"}.</span>, one(UNDO, "Undo"));
  else if (state === "working") bar = told(<span data-working>Working: {d0 || "your decision"}.</span>);
  else if (k.startsWith("skip:")) bar = told(<span data-skipped>Not looked at.</span>, one(BRING_BACK, "Bring back"));
  else if (state === "set_aside" && !acts.some((a) => a.action === BRING_BACK)) bar = told(<span>Set aside.</span>, one(BRING_BACK, "Bring back"));
  // a card's own buttons, in any state its desk offers them in (a desk with states of its own)
  else if (acts.length && !ENDED.includes(state)) {
    const row = acts.map((b) => btn(b));
    bar = (
      <>
        {head ? <RowActions end={addNote}>{row}</RowActions> : <Actions>{row}</Actions>}
        {cut && <Msg className="mt-2">{CUT_MSG} No click acts on it.</Msg>}
        {status}
        {m}
      </>
    );
  } else if (msg) bar = m;

  const pre = NEED_STATES.includes(state) ? (
    <>
      {F && <Form d={d} c={F} off={off || cut} />}
      <Ticks d={d} c={c} off={off || cut} />
      <Switches d={d} c={c} off={off || cut} />
      {phoneNote}
    </>
  ) : null;
  return { bar, pre, note: head && wantsNote && noteOpen && NEED_STATES.includes(state) ? noteArea : null };
}

export function CardView({ d, s, top }: { d: Desk; s: Item; top?: ReactNode }) {
  const head = !usePhone();
  const F = d.full(s.key);
  const c = F || s;
  const a = useControls(d, s, head);
  const status = cardStatus({ ...c, ...s }, arr(c.card?.actions));
  const row =
    head && a.bar ? (
      <div data-actions className="sticky -top-4 z-10 -mx-5 mt-2 border-b border-surface-700 bg-surface-900 px-5 pt-2.5 pb-2.5">
        {a.bar}
        {a.note && <div className="mt-2">{a.note}</div>}
      </div>
    ) : null;
  const waiting = !F && NEED_STATES.includes(s.state || "open");
  return (
    <Pane top={top} bar={head ? null : a.bar}>
      <article aria-label={`${refOf(s)} ${titleOf(s)}`}>
        {status && <StatusPanel st={status} />}
        {F && isCut(F) && (
          <Msg className="mb-3" >
            {CUT_MSG}
          </Msg>
        )}
        <Head d={d} s={s} c={c} row={row} />
        <Related d={d} s={s} />
        {F && <Context d={d} c={F} />}
        {c.idea && (
          <section aria-label="What you asked for" className="mt-3 rounded-r-lg border-l-2 border-accent-500 bg-surface-850 px-4 py-2 text-[13px]">
            <h4 className="m-0 mb-1 text-xs font-medium text-text-secondary">What you asked for</h4>
            <p className="m-0 whitespace-pre-wrap text-text-primary select-text [overflow-wrap:anywhere]">{c.idea}</p>
          </section>
        )}
        {F && <Targets c={F} />}
        {F && <Body d={d} k={s.key} text={F.card?.body || ""} card={!!F.card} />}
        {F && <Choices d={d} c={F} />}
        {F && !NEED_STATES.includes(s.state || "open") && <Answered c={F} />}
        {F && <Steps c={F} />}
        {F && <ShownTexts d={d} c={F} />}
        <Media key={s.key} d={d} k={s.key} />
        {waiting && <Skeleton />}
        {a.pre}
        {F && <Prs c={F} />}
        {F && <Updates c={F} />}
        {F && <History d={d} c={F} />}
      </article>
    </Pane>
  );
}

/** An item the selection moved to on its own keeps its buttons inert for a beat (ARM_MS), so a
 *  second click meant for the item before never lands on it. */
function useArming(d: Desk, key: string) {
  const armed = d.s.armed;
  const [over, setOver] = useState<object | null>(null);
  useEffect(() => {
    if (!armed || armed.key !== key) return;
    const left = Math.max(0, ARM_MS - (Date.now() - armed.at));
    const t = setTimeout(() => setOver(armed), left + 20);
    return () => clearTimeout(t);
  }, [armed, key]);
  return !!armed && armed.key === key && over !== armed;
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

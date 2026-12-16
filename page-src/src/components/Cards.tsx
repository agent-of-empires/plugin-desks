// The open item: its header, context, the orchestrator's body and media, then the ask (a form,
// the buttons it named, or a reply alone) with a reply box, the orchestrator's updates and the
// closed cards. Every word on the card is the payload's.
import clsx from "clsx";
import { ChevronRight, File as FileIcon, Image as ImageIcon, Undo2, Video } from "lucide-react";
import { useEffect, useState } from "react";
import {
  answerOf,
  answerParams,
  ARM_MS,
  arr,
  BODY_SHOWN,
  buttonsOf,
  choose,
  CUT_MSG,
  cutAtLine,
  deskTitle,
  draftKey,
  manyDesks,
  mediaName,
  mediaOf,
  msgOf,
  posterOf,
  refOf,
  replyEdits,
  replyLink,
  replyMax,
  replyName,
  replyWhere,
  shownImage,
  stageLabel,
  STATE_WORD,
  titleOf,
  unanswered,
  watchAttention,
  watchLine,
  when,
} from "../model";
import type { CardReply, FormQuestion, HistoryRecord, Item, MediaItem } from "../types";
import type { Desk } from "../useDesk";
import { hasFolds } from "../sanitize";
import { lift, usePhone } from "../usePhone";
import { useScroll } from "../useScroll";
import { type Folds, Markdown } from "./Markdown";
import { OpenSession } from "./OpenSession";
import { DeskIcon } from "./Tabs";
import { Button, Chip, CopyLink, Fold, Msg, ShortLink } from "./ui";
import { Updates } from "./Updates";

/** The header: the item's link, its PR's when that is another one, and its title, then its stage, state, card and session. */
function Head({ d, s, c }: { d: Desk; s: Item; c: Item }) {
  const ref = refOf(s);
  const stage = stageLabel(d.s.payload, c.stage || s.stage);
  const st = s.state || "open";
  const phone = usePhone();
  const many = manyDesks(d.s);
  return (
    <header>
      <h3 className="m-0 text-[15px] leading-snug font-semibold text-balance text-text-primary select-text">
        {s.url?.startsWith("https://") ? (
          <ShortLink url={s.url} label={ref} className="mr-1 align-baseline" />
        ) : (
          <span data-ref className="mr-1 font-mono text-xs font-medium text-text-secondary">
            {ref}
          </span>
        )}{" "}
        {c.prUrl && <ShortLink url={c.prUrl} className="mr-1 align-baseline" />}
        <span>{titleOf(s)}</span>
      </h3>
      <p className="mt-1 mb-0 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-[13px] text-text-secondary">
        {many && (
          <span data-desk-mark className="inline-flex items-center gap-1">
            <DeskIcon name={d.s.payload?.desk?.icon} size={13} />
            {deskTitle(d.s.payload)} ·
          </span>
        )}
        {stage && (
          <span data-stage className="font-medium text-text-primary">
            {stage}
          </span>
        )}
        {(STATE_WORD[st] || st) !== stage && (
          <span data-state={st}>
            {stage && "· "}
            {STATE_WORD[st] || st}
          </span>
        )}
        {c.card?.n ? <span data-card-n>· Card {c.card.n}</span> : null}
        {s.author && <span data-author>· {s.author}</span>}
        {s.session && !s.sessionGone && (
          // a phone has no room for tabs: there it opens in place of the page
          <OpenSession d={d} id={s.session} newTab={!phone} className="ml-1.5">
            Open session
          </OpenSession>
        )}
      </p>
      {watchLine(c.watch) && (
        <p
          data-watch={watchAttention(c.watch) ? "attention" : c.watch?.state}
          title={c.watch?.error ? `The last read failed: ${c.watch.error}` : c.watch?.at ? `Read ${when(c.watch.at)}` : undefined}
          className={clsx(
            "m-0 mt-1 text-[13px]",
            watchAttention(c.watch) ? "text-status-error-text" : "text-text-secondary",
          )}
        >
          {watchLine(c.watch)}
        </p>
      )}
      {s.result && ["done", "dropped", "active"].includes(st) && (
        <p data-result className="m-0 mt-2 text-[13px] whitespace-pre-wrap text-text-primary select-text [overflow-wrap:anywhere]">
          {s.result}
        </p>
      )}
    </header>
  );
}

/** Where folds in a body keep their open state while the page is open. */
function foldsOf(d: Desk, id: string): Folds {
  return { id, open: d.s.open, set: (key, open) => d.dispatch({ type: "toggle", key, open }) };
}

/** The orchestrator's markdown and HTML, cut at a line past BODY_SHOWN with the rest under
 *  "more", unless it has folds of its own: then it shows whole. */
function Body({ d, k, text }: { d: Desk; k: string; text: string }) {
  if (!text.trim()) return null;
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

/** One question of a card's form: its header, its text, an answer per option (one, or any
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

const ROLE: Record<string, string> = { work: "Work session", review: "Review session", job: "Session" };

/** The item's context at the top of its card: what the work is, where it came from, and what
 *  is happening now (the orchestrator's line, each session's aoe status). Open unless the
 *  maintainer folded it on this item. */
function Context({ d, c }: { d: Desk; c: Item }) {
  const x = c.context;
  if (!x || !(x.about || x.origin || x.now)) return null;
  const key = `${c.key}:context-folded`;
  const open = !d.s.open[key];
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
          {(x.now || sessions.length > 0) && (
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
              </dd>
            </div>
          )}
        </dl>
      </details>
    </section>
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

const FIELD =
  "block min-h-16 w-full resize-y rounded-lg border border-surface-700 bg-surface-850 px-3 py-2 text-sm text-text-primary placeholder:text-text-dim focus-visible:outline-2 focus-visible:outline-accent-500 tap:text-base";

/** A review round's drafted replies, or a drafted review's text and inline comments: each one's place and
 *  link, its text in a box to edit, and Skip.
 *  What is sent is only what changed; the rest posts as drafted. */
function Replies({ d, c, off }: { d: Desk; c: Item; off: boolean }) {
  const dk = draftKey(c);
  const rs = arr(c.card?.replies);
  const mine = d.s.edits[dk] || {};
  const review = rs.some((r) => r.kind);
  const changed = Object.values(mine).filter((e) => e.skip || e.body !== undefined).length;
  const set = (r: CardReply, v: { body?: string; skip?: boolean } | null) => d.dispatch({ type: "reply", key: dk, i: r.i, value: v });
  return (
    <section aria-label={review ? "Drafted review" : "Drafted replies"} data-replies className="grid gap-2">
      <h4 className="m-0 text-xs font-medium text-text-secondary">
        {review ? "Drafted review" : rs.length === 1 ? "1 drafted reply" : `${rs.length} drafted replies`}
        {changed > 0 && <span data-replies-changed> · {changed} changed</span>}
      </h4>
      <ol className="m-0 grid list-none gap-2 p-0">
        {rs.map((r) => {
          const e = mine[r.i] || {};
          const link = replyLink(c, r);
          const edited = e.body !== undefined && e.body.trim() !== r.body;
          return (
            <li
              key={r.i}
              data-reply-item={r.i}
              data-skipped={e.skip || undefined}
              className={clsx("rounded-lg border px-3 py-2", e.skip ? "border-surface-700 opacity-60" : "border-surface-700 bg-surface-850")}
            >
              <p className="m-0 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-text-secondary">
                <span className="font-medium text-text-primary">{replyName(r)}</span>
                {replyWhere(r) && <span data-reply-where className="[overflow-wrap:anywhere]">{replyWhere(r)}</span>}
                {link && <ShortLink url={link} label="what it answers" />}
                {edited && !e.skip && <Chip className="mr-0">Edited</Chip>}
                <span className="ml-auto flex items-center gap-2">
                  {edited && !e.skip && (
                    <button
                      type="button"
                      data-reply-reset={r.i}
                      disabled={off}
                      onClick={() => set(r, null)}
                      className="cursor-pointer text-xs underline-offset-2 hover:text-text-primary hover:underline tap:min-h-11"
                    >
                      Use the draft
                    </button>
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
              <textarea
                value={e.body ?? r.body}
                rows={Math.min(8, Math.max(2, (e.body ?? r.body).split("\n").length))}
                maxLength={replyMax(r)}
                disabled={off || !!e.skip}
                onFocus={lift}
                onChange={(ev) => set(r, { body: ev.target.value })}
                aria-label={[replyName(r), replyWhere(r)].filter(Boolean).join(": ")}
                data-reply-body={r.i}
                className={clsx(FIELD, "mt-1.5 min-h-12 font-[inherit]", review && "field-sizing-content max-h-[60vh]")}
              />
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** The open card's ask: the form and Submit, the named buttons (and, once a reply is typed, a
 *  button that sends it alone), or Send; a reply box always.
 *  Ctrl+Enter presses the filled button (App.tsx). */
function Ask({ d, c }: { d: Desk; c: Item }) {
  const { s: st, ro } = d;
  const k = c.key;
  const dk = draftKey(c);
  const reply = st.drafts[dk] || "";
  const qs = arr(c.card?.questions);
  const bs = buttonsOf(c);
  const busy = st.busy[k];
  const off = !!busy || ro || !st.connected;
  const arming = useArming(d, k);
  const quiet = !off && arming ? "quiet" : false;
  const ok = "params" in answerParams(c, st.forms, reply, undefined, st.edits);
  const left = qs.length ? unanswered(c, st.forms) : [];
  const edits = replyEdits(c, st.edits);
  const repliesOk = !("msg" in edits);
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
      className="max-w-full stack:h-auto! stack:min-h-8 stack:py-1 stack:whitespace-normal! phone:h-auto! phone:min-h-11 phone:min-w-[40%] phone:flex-1 phone:py-1.5 phone:whitespace-normal!"
    >
      {label}
    </Button>
  );
  const only = !qs.length && !bs.length;
  return (
    <section aria-label="Your answer" data-ask className="mt-4 grid max-w-2xl gap-3">
      {c.card?.outdated && (
        <p data-outdated className="m-0 text-[13px] text-status-warning">
          Outdated: the PR got new commits after this card was written. You can still answer; the orchestrator checks the PR first.
        </p>
      )}
      {arr(c.card?.replies).length > 0 && <Replies d={d} c={c} off={off} />}
      {qs.length > 0 && (
        <div data-form className="grid gap-5">
          {qs.map((q) => (
            <FormQ key={q.id} d={d} k={dk} q={q} off={off} />
          ))}
        </div>
      )}
      <textarea
        value={reply}
        rows={only ? 3 : 2}
        onFocus={lift}
        onChange={(e) => d.dispatch({ type: "draft", key: dk, text: e.target.value })}
        placeholder={only ? "Write your reply" : "Reply in your own words (optional)"}
        aria-label={`Reply on ${refOf(c)}`}
        data-reply={k}
        disabled={ro}
        className={FIELD}
      />
      <div data-actions className="flex flex-wrap items-center gap-2">
        {qs.length > 0
          ? btn("Submit", true, "submit", undefined, ok)
          : bs.length
            ? bs.map((b) => btn(b.label, !!b.rec, b.label, b.label, repliesOk))
            : btn("Send", true, "submit", undefined, ok)}
        {bs.length > 0 && reply.trim() && btn("Send reply only", false, "submit", undefined, ok)}
        {"msg" in edits && !off && (
          <p data-replies-left className="m-0 text-[13px] text-text-secondary">
            {edits.msg}
          </p>
        )}
        {left.length > 0 && !reply.trim() && !off && (
          <p data-form-left className="m-0 text-[13px] text-text-secondary">
            {qs.length > 1 ? `Answer each question or write a reply: ${left.join(", ")} left.` : "Pick an answer or write a reply."}
          </p>
        )}
      </div>
      {busy && (
        <p role="status" data-click-status className="m-0 text-xs text-text-secondary">
          Sending…
        </p>
      )}
    </section>
  );
}

/** What the maintainer sent, while the orchestrator has not read it: and Undo. */
function Sent({ d, s, c }: { d: Desk; s: Item; c: Item }) {
  const a = c.answer;
  const busy = d.s.busy[s.key];
  return (
    <section aria-label="Your answer" data-sent className="mt-4 max-w-2xl rounded-lg border border-surface-700 bg-surface-850 px-3 py-2.5 text-[13px]">
      {!a ? (
        <p className="m-0 font-medium text-text-primary">Sent.</p>
      ) : (
        <>
          {a.button && (
            <p className="m-0 font-medium text-text-primary">
              You answered: <span data-sent-button>{a.button}</span>.
            </p>
          )}
          {arr(a.answers).length > 0 && (
            <>
              <p className="m-0 font-medium text-text-primary">You answered:</p>
              <ul className="m-0 mt-1 list-none space-y-0.5 p-0">
                {arr(a.answers).map((x) => (
                  <li key={x.id} data-sent-answer={x.id} className="text-text-primary [overflow-wrap:anywhere]">
                    <span className="mr-2 inline-block rounded bg-surface-800 px-1.5 py-0.5 text-[11px] font-medium text-text-secondary">{x.header}</span>
                    {[...arr(x.picks), ...(x.other ? [`Other: ${x.other}`] : [])].join(", ")}
                  </li>
                ))}
              </ul>
            </>
          )}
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
            <p data-sent-text className="m-0 mt-1 whitespace-pre-wrap text-text-primary select-text [overflow-wrap:anywhere]">
              Your words: {a.text}
            </p>
          )}
        </>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 text-xs text-text-secondary">The orchestrator has not read it yet.</span>
        <Button
          small
          disabled={busy ? busy.action !== "undo" : d.ro || !d.s.connected}
          pending={busy?.action === "undo" ? "sending" : false}
          onClick={() => void d.undo(s.key)}
        >
          <Undo2 size={13} aria-hidden />
          Undo
        </Button>
      </div>
    </section>
  );
}

const CLOSED: Record<string, string> = {
  answered: "Answered",
  replaced: "Replaced",
  withdrawn: "Withdrawn",
  ended: "Ended",
  "set aside": "Set aside",
};

/** One closed card: its body folded, what the maintainer answered, what the orchestrator reported doing. */
function Record({ d, k, h }: { d: Desk; k: string; h: HistoryRecord }) {
  const key = `${k}:card:${h.n}`;
  const a = h.answer;
  const qs = arr(h.questions);
  return (
    <li data-record={h.n} className="border-t border-surface-700 pt-2 text-[13px] first:border-t-0 first:pt-0">
      <p className="m-0 flex flex-wrap items-baseline gap-x-1.5 text-text-secondary">
        <span className="font-medium text-text-primary">Card {h.n}</span>
        {h.closed && <span>· {CLOSED[h.closed] || h.closed}</span>}
        {h.replies ? <span data-record-replies>· {h.replies === 1 ? "1 reply" : `${h.replies} replies`}</span> : null}
        {(h.closedAt || h.at) && <span className="text-xs text-text-muted">{when(h.closedAt || h.at)}</span>}
      </p>
      {(h.body?.trim() || qs.length > 0) && (
        <div className="[&>details]:border-t-0">
          <Fold open={!!d.s.open[key]} onToggle={(o) => d.dispatch({ type: "toggle", key, open: o })} label="The card">
            {h.body?.trim() && (
              <div className="card-brief select-text">
                <Markdown text={h.body} folds={foldsOf(d, `${key}:body`)} />
              </div>
            )}
            {qs.map((q) => (
              <p key={q.id} className="m-0 mt-1 text-text-primary">
                <span className="mr-2 inline-block rounded bg-surface-800 px-1.5 py-0.5 text-[11px] font-medium text-text-secondary">{q.header}</span>
                {q.text}
              </p>
            ))}
          </Fold>
        </div>
      )}
      {(a?.button || a?.summary) && (
        <p data-record-answer className="m-0 mt-0.5 text-text-primary [overflow-wrap:anywhere]">
          You answered: {a.button || a.summary}
        </p>
      )}
      {a?.review && (
        <p data-record-review className="m-0 mt-0.5 text-text-primary [overflow-wrap:anywhere]">
          Drafted review: {a.review}.
        </p>
      )}
      {a?.text && <p className="m-0 mt-0.5 whitespace-pre-wrap text-text-primary [overflow-wrap:anywhere]">Your words: {a.text}</p>}
      {arr(h.reports).map((r, i) => (
        <div key={i} data-report className="mt-1 min-w-0 text-text-secondary [overflow-wrap:anywhere]">
          <span className="text-xs font-medium text-text-primary">Orchestrator</span>{" "}
          <time dateTime={r.at} className="text-xs text-text-muted">
            {when(r.at)}
          </time>
          <Markdown text={r.text} />
        </div>
      ))}
    </li>
  );
}

/** The item's closed cards, newest first. */
function History({ d, c }: { d: Desk; c: Item }) {
  const l = arr(c.history).slice().reverse();
  if (!l.length) return null;
  return (
    <section aria-label="History" data-history className="mt-6 max-w-2xl">
      <h4 className="m-0 mb-2 text-xs font-medium text-text-secondary">
        History <span className="font-mono text-text-muted">{l.length}</span>
      </h4>
      <ol className="m-0 list-none space-y-2 p-0">
        {l.map((h, i) => (
          <Record key={`${h.n}-${i}`} d={d} k={c.key} h={h} />
        ))}
      </ol>
    </section>
  );
}

/** What the orchestrator takes "this" to mean. It stays in view above the scrolling card, so it is
 *  seen while typing in the split pane. It sends nothing to the orchestrator. Not on a phone, where
 *  the orchestrator covers the desk and the card's bar has no room for it. */
function About({ d }: { d: Desk }) {
  const orch = d.s.payload?.orch?.session;
  if (!orch) return null;
  const aside = d.s.aside === d.sel.key;
  const { session } = d.s.pane;
  return (
    <div className="flex flex-none flex-wrap items-center gap-x-2.5 gap-y-1 border-b border-surface-700 px-5 py-1.5 text-xs text-text-secondary max-sm:px-4 phone:hidden">
      <div
        role="radiogroup"
        aria-labelledby="about-label"
        data-about-switch
        title="Sends nothing. It sets what the orchestrator takes “this” to mean when you type to it, until you open another card."
        className="mr-auto flex flex-wrap items-center gap-x-2.5 gap-y-1"
      >
        <span id="about-label">To the orchestrator, “this” is</span>
        <span className="inline-flex rounded-lg border border-surface-700 p-0.5">
          {([["This card", false], ["Anything else", true]] as const).map(([label, on]) => (
            <label
              key={label}
              className="cursor-pointer rounded-md px-2 py-0.5 hover:text-text-primary has-checked:bg-surface-700 has-checked:font-medium has-checked:text-text-primary has-focus-visible:outline-2 has-focus-visible:outline-accent-500 has-disabled:cursor-default tap:py-2.5"
            >
              <input
                type="radio"
                name="about"
                className="sr-only"
                checked={aside === on}
                disabled={d.ro}
                onChange={() => d.dispatch({ type: "aside", on })}
              />
              {label}
            </label>
          ))}
        </span>
      </div>
      <OpenSession d={d} id={orch}>
        {/* the split pane shows another session, such as another desk's orchestrator */}
        {session ? `Show the ${deskTitle(d.s.payload).replace(/ desk$/, "")} orchestrator` : "Open orchestrator"}
      </OpenSession>
    </div>
  );
}

export function CardView({ d, s }: { d: Desk; s: Item }) {
  const F = d.full(s.key);
  const c = F || s;
  const st = s.state || "open";
  const cut = !!F?.card?.cut;
  const asks = !!F?.card && !cut && st === "open";
  const sent = st === "answered";
  const msg = msgOf(d.s, s.key);
  const ref = useScroll<HTMLDivElement>(`${d.s.desk}:card`, s.key);
  return (
    <>
      <About d={d} />
      <div ref={ref} className="scroll-box min-h-0 flex-1 px-5 py-4 max-sm:px-4">
        <article aria-label={`${refOf(s)} ${titleOf(s)}`}>
          <Head d={d} s={s} c={c} />
          {F && <Context d={d} c={F} />}
          {F && <Body d={d} k={s.key} text={F.card?.body || ""} />}
          <Media key={s.key} d={d} k={s.key} />
          {!F && <Skeleton />}
          {cut && <Msg className="mt-4">{CUT_MSG}</Msg>}
          {asks && <Ask d={d} c={F} />}
          {sent && <Sent d={d} s={s} c={c} />}
          {msg && <Msg className="mt-2">{msg}</Msg>}
          {F && <Updates d={d} c={F} />}
          {F && <History d={d} c={F} />}
        </article>
      </div>
    </>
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

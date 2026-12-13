import clsx from "clsx";
import {
  Bot,
  CircleAlert,
  File as FileIcon,
  Image as ImageIcon,
  Info,
  MessageSquarePlus,
  TriangleAlert,
  Video,
} from "lucide-react";
import { Children, createContext, useContext, useEffect, useState, type ReactNode } from "react";
import {
  ARM_MS,
  arr,
  AS,
  BODY_SHOWN,
  cardStatus,
  cutAtLine,
  decideOf,
  mediaBy,
  mediaName,
  mediaOf,
  posterOf,
  newReviewDue,
  parked,
  POSTS,
  primaryOf,
  reviewed,
  REVIEWS,
  rewritesOf,
  shownImage,
  titleOf,
  type CardStatus,
  type Run,
  ciItems,
  ciPicked,
  did,
  isCi,
  names,
  jumpLabel,
  LABEL,
  multiRepo,
  picked,
  skipKey,
  staleOf,
  unusable,
  clock,
} from "../model";
import type { Card, MediaItem, Skip } from "../types";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { Actions, RowActions } from "./Actions";
import { Markdown } from "./Markdown";
import { NoteSheet } from "./NoteSheet";
import { OpenSession } from "./OpenSession";
import { Button, Chip, CopyLink, Fold, Msg, ShortLink } from "./ui";

const Code = ({ children }: { children: ReactNode }) => (
  <code className="font-mono text-xs text-text-secondary">{children}</code>
);

/** The card's repository, shown only when the desk watches several. */
function RepoLine({ d, repo }: { d: Desk; repo?: string }) {
  if (!repo || !multiRepo(d.s.payload)) return null;
  return <p className="m-0 mb-1 font-mono text-xs text-text-secondary">{repo}</p>;
}

/** The header code owns: `#N title` (the number copies the link), the head the decision is
 *  bound to, the repository when several are watched, then the buttons (HeadRow). Every other
 *  word about the item is the orchestrator's body. */
function Head({ d, s }: { d: Desk; s: Card }) {
  const ci = isCi(s);
  const meta = s.session ? (
    // on a phone the session button sits in the card's top bar (App Back) instead
    <OpenSession d={d} id={s.session} className="ml-1.5 max-[719px]:hidden">
      Open review session
    </OpenSession>
  ) : null;
  return (
    <header>
      <RepoLine d={d} repo={s.repo} />
      <h3 className="m-0 text-[15px] leading-snug font-semibold text-balance text-text-primary">
        {ci ? (
          <>
            Fork CI <Chip className="ml-1 align-[2px]">{ciItems(s).length}</Chip>
          </>
        ) : (
          <>
            <ShortLink url={s.url} label={`#${s.num}`} className="mr-1 align-baseline" />{" "}
            <span className={clsx(titleOf(s) !== String(s.title || "").trim() && "text-text-secondary")}>{titleOf(s)}</span>
          </>
        )}
      </h3>
      {((!ci && s.head7) || meta) && (
        <p className="mt-1 mb-0 flex flex-wrap items-center gap-x-1.5 text-[13px] text-text-secondary">
          {!ci && s.head7 && (
            <span data-head title="The head this card's decision is bound to">
              <Code>{s.head7}</Code>
            </span>
          )}
          {meta}
        </p>
      )}
    </header>
  );
}

/** The body the orchestrator owns: its markdown, cut at a line past BODY_SHOWN with the rest
 *  under "more". Before it writes one the card says so and nothing else. */
function Brief({ d, s, c }: { d: Desk; s: Card; c: Card }) {
  const text = c.brief || s.brief || "";
  if (!text)
    return (
      <p data-brief="none" className="mt-3 mb-0 text-sm text-text-muted italic">
        No note yet
      </p>
    );
  const [shown, rest] = cutAtLine(text, BODY_SHOWN);
  const k = `${s.key}:more`;
  const more = !!d.s.open[k];
  return (
    <div data-brief="orchestrator" className="card-brief mt-3 text-sm select-text">
      <Markdown text={more || !rest ? text : shown} />
      {rest && (
        <button
          type="button"
          aria-expanded={more}
          onClick={() => d.dispatch({ type: "toggle", key: k, open: !more })}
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

/** The card's state, and for a result or a refusal the guard's own words, verbatim. */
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
          className={clsx(
            "flex-none",
            st.tone === "err" ? "text-status-error-text" : st.tone === "warn" ? "text-status-warning" : "text-text-secondary",
          )}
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

const foldOf = (d: Desk, s: Card, name: string) => ({
  open: !!d.s.open[`${s.key}:${name}`],
  onToggle: (o: boolean) => d.dispatch({ type: "toggle", key: `${s.key}:${name}`, open: o }),
});

const DraftBody = ({ text }: { text: string }) => (
  <div data-draft className="mt-1 rounded-lg border border-surface-700 bg-surface-850 px-4 py-3 text-sm">
    <Markdown text={text} />
  </div>
);

function QAList({ c }: { c: Card }) {
  const l = arr(c.qa);
  const waiting = c.state === "with_reviewer" ? c.decision : null;
  const asked = waiting ? (waiting.rewrite ? `Rewrite as ${AS[waiting.rewrite] || waiting.rewrite}` : "") + (waiting.rewrite && waiting.reason ? ": " : "") + (waiting.reason || "") : "";
  if (!l.length && !asked) return null;
  return (
    <div className="mt-4 rounded-r-lg border-l-2 border-accent-500 bg-surface-850 px-4 py-2">
      <h4 className="m-0 mb-1 text-xs font-medium text-text-secondary">Your notes</h4>
      {l.map((x, i) => (
        <div key={i} className="mb-2 last:mb-0">
          <p className="m-0 font-semibold whitespace-pre-wrap">{x.q}</p>
          <p className="m-0 whitespace-pre-wrap text-text-secondary">{x.a}</p>
        </div>
      ))}
      {asked && (
        <div className="mb-2 last:mb-0">
          <p className="m-0 font-semibold whitespace-pre-wrap">{asked}</p>
        </div>
      )}
    </div>
  );
}

function Ticks({ children }: { children: ReactNode }) {
  return <div className="mt-2 grid">{children}</div>;
}

function Tick({
  checked,
  disabled,
  onChange,
  children,
}: {
  checked: boolean;
  disabled?: boolean;
  onChange: (v: boolean) => void;
  children: ReactNode;
}) {
  return (
    <label className="flex min-h-8 cursor-pointer items-center gap-2 text-sm tap:min-h-11">
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="size-4 flex-none accent-brand-500 tap:size-5"
      />
      <span>{children}</span>
    </label>
  );
}

const Btns = Actions;
const Pre = ({ children }: { children: ReactNode }) =>
  Children.toArray(children).length ? (
    <div className="mt-4 space-y-3 border-t border-surface-700 pt-4">{children}</div>
  ) : null;

/** On a desktop or tablet the card's buttons sit under its title (HeadRow), sticky while the
 *  card scrolls; on a phone they stay in the floating bar at the bottom (Pane). */
const RowCtx = createContext<ReactNode>(null);
const HeadRow = () => <>{useContext(RowCtx)}</>;
const State = ({ children }: { children: ReactNode }) => (
  <p className="m-0 min-w-0 flex-1 basis-60 text-[13px] font-medium">
    {children}
  </p>
);

/** A card's decision controls: `pre` (note box, ticks, hints) scrolls with the card; `bar`
 *  (the buttons and their messages) stays pinned at the bottom of the card pane. */
function actions(d: Desk, c: Card, head = false): { pre: ReactNode; bar: ReactNode; note: ReactNode } {
  const holder: { note: ReactNode } = { note: null };
  return { ...buildActions(d, c, head, holder), note: holder.note };
}

function buildActions(d: Desk, c: Card, head: boolean, holder: { note: ReactNode }): { pre: ReactNode; bar: ReactNode } {
  const { s, dispatch, ro } = d;
  const k = c.key;
  const st = c.state || "open";
  const dec = c.decision || {};
  const F = d.full(k);
  const cut = F?.bodyCut;
  const note = s.notes[k] || "";
  const noted = !!note.trim();
  // a click ignored while the card loads (busy.loading) greys nothing: it only relabels its button
  const off = (!!s.busy[k] && !s.busy[k].loading) || ro || !s.connected;
  // nothing posts unseen: until the full card is here a click on a posting button waits for it
  // (store.decide queues it) and the bar says the card is loading
  const loading = !F && !isCi(c) && !parked(c);
  // a card that slid into place after a decision waits a beat, so a second click meant for the
  // card before never posts this one
  const arming = !!s.armed && s.armed.key === k && Date.now() - s.armed.at < ARM_MS;
  const pending: boolean | "quiet" = !off && arming ? "quiet" : false;
  const postOff = off || !!cut;
  const msg = s.msgs[k] || s.payload?.ctx?.msgs?.[k];
  const m = msg ? <Msg>{msg}</Msg> : null;
  // one filled button, coloured by what it does (model.primaryOf)
  const prim = primaryOf(c, note);
  // the pressed button spins until the worker answers; the others wait, greyed
  const tapped = s.busy[k]?.loading ? s.busy[k]?.action : undefined;
  const sending = tapped ? undefined : s.busy[k]?.action;
  const line =
    sending ? (POSTS.includes(sending) ? "Queuing…" : "Sending…")
    : loading && !off ? "Loading the card…"
    : "";
  const status = line ? (
    <p role="status" className="m-0 mt-2 text-xs text-text-secondary" data-click-status>
      {line}
    </p>
  ) : null;
  // a button: what it does (kind: decide posts, send goes to the reviewer, aside parks or brings
  // back); its label is all it says
  // o.inSheet: the note sheet's copy, which decides (the bar's Send back opens the sheet)
  const b = (a: string, text: string, kind: "decide" | "send" | "aside", o: { rewrite?: string; short?: string; inSheet?: boolean } = {}) => {
    const id = o.rewrite ? `${a}:${o.rewrite}` : a;
    const main = prim?.action === a && !o.rewrite;
    const post = POSTS.includes(a);
    return (
      <Button
        aria-label={text}
        key={id}
        main={main}
        tone={prim?.tone}
        data-kind={kind}
        data-primary={main || undefined}
        data-tone={main ? prim?.tone : undefined}
        aria-keyshortcuts={main ? "Control+Enter Meta+Enter" : undefined}
        disabled={sending === id ? false : post ? postOff : off || (o.inSheet && a === "send_back" && !noted)}
        pending={sending === id ? "sending" : tapped === id ? "quiet" : post ? pending : false}
        // on a phone, Send back with no note yet opens the note sheet, with Send back in it
        onClick={() => (!head && !o.inSheet && a === "send_back" && !o.rewrite && !noted ? openSheet() : d.decide(k, a, o.rewrite))}
      >
        {tapped === id ? (
          "Loading the card…"
        ) : (
          <>
            {o.short ? (
              <>
                <span data-full>{text}</span>
                <span data-short>{o.short}</span>
              </>
            ) : (
              text
            )}
          </>
        )}
      </Button>
    );
  };
  // in the header the note box sits open under the buttons; on a phone the note is typed in a
  // sheet at the top of the frame (NoteSheet), and the card shows it with Edit note
  const noteKey = `${k}:note`;
  const sheetKey = `${k}:sheet`;
  const noteOpen = noted || (head ? s.open[noteKey] !== false : !!s.open[noteKey]);
  // the tap focuses the (already mounted) sheet's field itself, so iOS raises its keyboard
  const openSheet = () => {
    const t = document.querySelector<HTMLTextAreaElement>(`textarea[data-note-sheet-field="${CSS.escape(k)}"]`);
    if (t) {
      t.focus({ preventScroll: true });
      t.setSelectionRange(t.value.length, t.value.length);
    }
    dispatch({ type: "toggle", key: sheetKey, open: true });
  };
  let boxed = false;
  const box = (ph: string, act: "send_back" | "review_again") => {
    boxed = true;
    if (!head) {
      const title = `${act === "review_again" ? "Note for the new review" : "Note to the reviewer"} · #${c.num}`;
      return (
        <>
          {noted && (
            <p data-note-text className="m-0 mb-2 rounded-lg border border-surface-700 bg-surface-850 px-3 py-2 text-sm whitespace-pre-wrap text-text-primary [overflow-wrap:anywhere]">
              {note}
            </p>
          )}
          {!ro && (
            <Button className="border-transparent bg-transparent text-text-secondary" onClick={openSheet}>
              <MessageSquarePlus size={13} aria-hidden />
              {noted ? "Edit note" : "Add a note"}
            </Button>
          )}
          {!ro && (
            <NoteSheet
              open={!!s.open[sheetKey]}
              title={title}
              heading={`Note · #${c.num}`}
              sub={titleOf(c)}
              label={`Note to the reviewer on #${c.num}`}
              placeholder={ph}
              noteKey={k}
              value={note}
              onChange={(text) => dispatch({ type: "note", key: k, text })}
              onClose={() => dispatch({ type: "toggle", key: sheetKey, open: false })}
              action={b(act, act === "send_back" ? "Send back" : LABEL[act], "send", { inSheet: true })}
            />
          )}
        </>
      );
    }
    holder.note = noteOpen ? noteArea(ph) : null;
    return null;
  };
  const noteBtn = () =>
    head && !noteOpen && !ro ? (
      <Button
        key="note"
        className="border-transparent bg-transparent text-text-secondary"
        onClick={() => dispatch({ type: "toggle", key: noteKey, open: true })}
      >
        <MessageSquarePlus size={13} aria-hidden />
        Add a note
      </Button>
    ) : null;
  const noteArea = (ph: string) => (
    <textarea
      autoFocus={s.open[noteKey] === true && !s.notes[k]}
      value={note}
      onChange={(e) => dispatch({ type: "note", key: k, text: e.target.value })}
      rows={2}
      placeholder={ph}
      aria-label={`Note to the reviewer on #${c.num}`}
      data-note={k}
      disabled={ro}
      className="block min-h-16 w-full resize-y rounded-lg border border-surface-700 bg-surface-850 px-3 py-2 text-sm text-text-primary placeholder:text-text-dim focus-visible:outline-2 focus-visible:outline-accent-500 tap:text-base"
    />
  );
  const told = (text: ReactNode, ...x: ReactNode[]) => (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <State>{text}</State>
        {x}
      </div>
      {m && <div className="mt-2">{m}</div>}
    </>
  );
  const bar = (...x: ReactNode[]) => (
    <>
      {head ? <RowActions end={boxed ? noteBtn() : null}>{x}</RowActions> : <Btns>{x}</Btns>}
      {status}
      {m && <div className="mt-2">{m}</div>}
    </>
  );
  const aside = b("set_aside", LABEL.set_aside, "aside");

  if (st === "decided") return { pre: null, bar: told(<span data-queued>Queued: {did(dec)}.</span>, b("undo", LABEL.undo, "aside")) };
  if (st === "working") return { pre: null, bar: told(<span data-working>Working: {did(dec)}.</span>) };
  if (st === "done") return { pre: null, bar: told(<span data-done>Done: {did(dec)}.</span>) };
  if (st === "closed" && c.closed?.revive === "asked") return { pre: null, bar: told(<span data-reviving>Bringing back…</span>) };
  if (parked(c)) return { pre: null, bar: bar(b("bring_back", LABEL.bring_back, "aside")) };
  if (st === "with_reviewer") return { pre: null, bar: bar(aside) };
  // a draft that can't post (new commits, or none came back): a new review is the way on
  if (reviewed(c) && unusable(c)) {
    const a = c.again;
    const newSess =
      a?.state === "running" && a.session ? (
        <OpenSession key="new" d={d} id={a.session} className="ml-auto max-sm:ml-0">
          Open new review session
        </OpenSession>
      ) : null;
    return {
      pre: <Pre>{newReviewDue(c) && box("Note for the new review (optional)", "review_again")}</Pre>,
      bar: bar(...(newReviewDue(c) ? [b("review_again", LABEL.review_again, "send")] : []), aside, newSess),
    };
  }
  const pk = picked(c, s.picks);
  const nd = pk.length;
  const decide = decideOf(c).map((a) => {
    if (a === "ci_approve") {
      const n = ciPicked(c, s.picks).length;
      return b(a, n ? `Approve CI runs for ${n} PR${n > 1 ? "s" : ""}` : "Tick a pull request first", "decide");
    }
    if (a === "merge") return b(a, c.queue ? "Add to the merge queue" : "Merge", "decide");
    if (a === "approve_queue") return b(a, c.queue ? "Approve and queue" : "Approve and merge", "decide");
    if (REVIEWS.includes(a) && nd)
      return b(a, `${LABEL[a]} and dismiss ${names(pk)}'s review`, "decide", { short: `${LABEL[a]} + dismiss` });
    if (a === "dismiss_stale") return b(a, nd ? `Dismiss ${names(pk)}'s review` : "Tick a review to dismiss", "decide");
    return b(a, LABEL[a] || a, "decide");
  });
  if (nd && !c.dismissOnly && c.kind === "pr") decide.push(b("dismiss_stale", `Dismiss ${names(pk)}'s review`, "decide"));
  const send = reviewed(c)
    ? [b("send_back", LABEL.send_back, "send"), ...rewritesOf(c).map((r) => b("send_back", `Rewrite as ${AS[r]}`, "send", { rewrite: r }))]
    : [];
  const setPick = (l: string, on: boolean) => dispatch({ type: "pick", key: k, value: on ? [...pk, l] : pk.filter((x) => x !== l) });
  return {
    pre: (
      <Pre>
        {c.kind === "pr" && staleOf(c).length > 0 && (
          <Ticks>
            {staleOf(c).map((x) => (
              <Tick key={x.login} checked={pk.includes(String(x.login))} disabled={off} onChange={(v) => setPick(String(x.login), v)}>
                Dismiss {x.login}'s stale review
              </Tick>
            ))}
          </Ticks>
        )}
        {reviewed(c) && box("Note (optional)", "send_back")}
        {c.kind === "merge" && c.admin?.why && decideOf(c).includes("merge_admin") && (
          // the orchestrator's stated reason and the rule it bypasses, as it wrote them
          <div data-admin className="m-0 space-y-1 text-[13px] text-text-primary select-text [overflow-wrap:anywhere]">
            <p className="m-0 whitespace-pre-wrap">{c.admin.why}</p>
            {c.admin.bypasses && <p className="m-0 whitespace-pre-wrap">{c.admin.bypasses}</p>}
          </div>
        )}
      </Pre>
    ),
    bar: bar(...decide, ...send, aside),
  };
}

function Inline({ c }: { c: Card }) {
  const inl = arr(c.inline);
  if (!inl.length) return null;
  return (
    <ul className="mt-2 mb-0 list-none p-0">
      {inl.map((i, n) => (
        <li key={n} className="border-t border-surface-700 py-2 text-[13px] first:border-t-0">
          <code className="mb-0.5 block font-mono text-xs text-text-secondary">
            {i.path}:{i.line}
          </code>
          <Markdown text={i.text} />
        </li>
      ))}
    </ul>
  );
}

const DRAFT: Record<string, string> = { pr: "Drafted review", issue: "Drafted reply", stale: "Drafted comment" };

/** The review session's draft, folded under the body: what a click posts. */
function Draft({ d, s, c }: { d: Desk; s: Card; c: Card }) {
  const decline = s.draftFor === "decline" && !!c.declineDraft;
  const text = decline ? c.declineDraft! : c.body;
  if (!text) return null;
  const inl = decline ? [] : arr(c.inline);
  const st = s.state || "open";
  // open while it is what a click posts, or all that is left of a closed card; folded once it
  // can't post or is decided
  const live = ["open", "failed", "set_aside", "closed"].includes(st) && !s.headMoved;
  const shut = `${s.key}:draft-shut`;
  const fold = live
    ? { open: !d.s.open[shut], onToggle: (o: boolean) => d.dispatch({ type: "toggle", key: shut, open: !o }) }
    : foldOf(d, s, "draft");
  const posted = st === "done" && POSTS.includes(s.decision?.action || "") && s.decision?.action !== "merge";
  return (
    <div className="mt-3">
      <Fold
        {...fold}
        label={
          posted ? "What was posted"
          : s.headMoved ? "Old draft (can't be posted)"
          : decline ? "Drafted decline"
          : `${DRAFT[s.kind || "pr"] || "Draft"}${st === "closed" ? " (read only)" : ""}`
        }
        chips={inl.length > 0 && <Chip className="mr-0">{inl.length} inline</Chip>}
      >
        <DraftBody text={text} />
        {!decline && <Inline c={c} />}
      </Fold>
    </div>
  );
}

const NOT_SHOWN: Record<MediaItem["kind"], string> = {
  video: "Videos can't play inside aoe; copy the link to watch it.",
  image: "Too large to show here; copy the link to open it.",
  file: "Copy the link to open it.",
};
const MEDIA_ICON = { video: Video, image: ImageIcon, file: FileIcon };

/** The screenshots and videos the review picked to show the change, in its order, each with
 *  its caption and who posted it. No pick, no block. Only data: images render: the frame's CSP
 *  loads nothing else and plays no video, so a video shows its poster frame (when the worker
 *  made one) beside its link, and the rest are a line with the link to copy. */
function Media({ d, s }: { d: Desk; s: Card }) {
  const items = mediaOf(d.s.payload, s.key);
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
  return (
    <section aria-label="Images and videos" className="mt-3">
      <h4 className="m-0 mb-1 text-xs font-medium text-text-secondary">Images and videos</h4>
      <ul className="m-0 list-none space-y-2 p-0">
        {items.map((m, i) => {
          const Icon = MEDIA_ICON[m.kind] || FileIcon;
          const by = mediaBy(m) && (
            <span data-media-by className="block text-xs text-text-secondary">
              {mediaBy(m)}
            </span>
          );
          const caption = m.caption && (
            <span data-media-caption className="block text-[13px] text-text-primary">
              {m.caption}
            </span>
          );
          if (shownImage(m))
            return (
              <li key={i} data-media-item={m.kind}>
                <figure className="m-0 inline-block max-w-full overflow-hidden rounded-lg border border-surface-700 bg-surface-850">
                  <button
                    type="button"
                    aria-expanded={big === i}
                    aria-label={`${m.caption || mediaName(m)}: view full size`}
                    title={m.caption || m.alt || mediaName(m)}
                    onClick={() => setBig(big === i ? null : i)}
                    className="block cursor-zoom-in focus-visible:outline-2 focus-visible:outline-accent-500"
                  >
                    <img src={m.src} alt={m.caption || m.alt || ""} loading="lazy" data-media-img className="block max-h-60 max-w-full object-contain" />
                  </button>
                  {(caption || by) && (
                    <figcaption className="border-t border-surface-700 px-2 py-1 text-left">
                      {caption}
                      {by}
                    </figcaption>
                  )}
                </figure>
              </li>
            );
          return (
            <li key={i} data-media-item={m.kind} data-media-link={m.kind} className="flex items-start gap-2 text-[13px]">
              {posterOf(m) ? (
                <span className="relative flex-none overflow-hidden rounded-md border border-surface-700">
                  <img src={posterOf(m)} alt={`A frame of ${m.caption || mediaName(m)}`} data-media-poster loading="lazy" className="block h-16 w-auto max-w-32 object-cover" />
                  <Icon size={14} aria-hidden className="absolute right-1 bottom-1 rounded bg-black/60 p-0.5 text-white" />
                </span>
              ) : (
                <Icon size={14} aria-hidden className="mt-0.5 flex-none text-text-secondary" />
              )}
              <span className="min-w-0 flex-1">
                {caption || (
                  <span className="block truncate text-text-primary" title={m.link}>
                    {mediaName(m)}
                  </span>
                )}
                {by}
                <span className="block text-xs text-text-secondary">{m.why || NOT_SHOWN[m.kind] || NOT_SHOWN.file}</span>
              </span>
              <CopyLink url={m.link} />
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
          <img src={shown.src} alt={shown.caption || shown.alt || ""} className="m-auto max-w-none" />
        </div>
      )}
    </section>
  );
}

/** One row per fork PR: the tick, its short link and title, and chips; no prose. */
function CiList({ d, s, c }: { d: Desk; s: Card; c: Card }) {
  const it = ciItems(c.items ? c : s);
  const p = ciPicked(s, d.s.picks);
  const off = (!!d.s.busy[s.key] && !d.s.busy[s.key].loading) || d.ro || !d.s.connected;
  const set = (n: string, on: boolean) =>
    d.dispatch({ type: "pick", key: "ci:" + s.key, value: on ? [...p, n] : p.filter((x) => x !== n) });
  return (
    <ul className="mt-3 mb-0 list-none p-0" aria-label="Pull requests">
      {it.map((i) => (
        <li key={String(i.num)} className="border-t border-surface-700 first:border-t-0">
          <label className="flex min-h-10 cursor-pointer flex-wrap items-center gap-x-2 text-sm tap:min-h-11 max-sm:py-1">
            <input
              type="checkbox"
              checked={p.includes(String(i.num))}
              disabled={off}
              onChange={(e) => set(String(i.num), e.target.checked)}
              aria-label={`Approve CI for #${i.num}`}
              className="size-4 flex-none accent-brand-500 tap:size-5"
            />
            <ShortLink url={i.url} className="flex-none" />
            <span className="min-w-0 flex-1 truncate" title={i.title}>
              {i.title}
            </span>
          </label>
        </li>
      ))}
    </ul>
  );
}

/** Every kind alike: the header, the orchestrator's body, then the draft (or the fork CI list). */
function Body({ d, s, c }: { d: Desk; s: Card; c: Card }) {
  return (
    <>
      <Head d={d} s={s} />
      {/* outside the header: a sticky row sticks within its parent, here the whole card */}
      <HeadRow />
      {s.pinned && s.state === "open" && <p className="mt-3 mb-0 text-[13px] text-text-secondary">Brought back by you.</p>}
      <Brief d={d} s={s} c={c} />
      <Media key={s.key} d={d} s={s} />
      {isCi(s) ? <CiList d={d} s={s} c={c} /> : <Draft d={d} s={s} c={c} />}
    </>
  );
}

/** The card pane: the card scrolls in its own box, its buttons stay pinned below it. */
function Pane({
  top,
  children,
  bar,
}: {
  top?: ReactNode;
  children: ReactNode;
  bar: ReactNode;
}) {
  return (
    <>
      {top}
      <div className="scroll-box min-h-0 flex-1 px-5 py-4 max-sm:px-4">
        {children}
      </div>
      {bar && (
        <div
          data-actions
          className={clsx(
            "flex-none border-t border-surface-700 bg-surface-900 px-5 py-3",
            // a phone: aoe's floating control, opaque, clear of the home indicator
            "max-[719px]:float-control max-[719px]:mx-2 max-[719px]:mt-1 max-[719px]:mb-[calc(0.5rem+env(safe-area-inset-bottom,0px))] max-[719px]:rounded-2xl max-[719px]:px-3 max-[719px]:py-2",
          )}
        >
          {bar}
        </div>
      )}
    </>
  );
}

export function CardView({ d, s, top }: { d: Desk; s: Card; top?: ReactNode }) {
  useArmed(d, s.key);
  const head = !usePhone();
  const c = d.full(s.key) || s;
  const st = s.state || "open";
  const a = actions(d, s, head);
  const status = cardStatus({ ...c, ...s });
  const failed = status ? <StatusPanel st={status} /> : null;
  const F = d.full(s.key);
  const wait =
    !F && !isCi(s) && st !== "done" ? null : F?.bodyCut ? (
      <Msg className="mb-3">
        The draft was cut to fit the page; open the review session to read it.
        Posting is off for this card.
      </Msg>
    ) : null;
  const row = head && a.bar ? (
    <div
      data-actions
      className="sticky -top-4 z-10 -mx-5 mt-2 border-b border-surface-700 bg-surface-900 px-5 pt-2.5 pb-2.5"
    >
      {a.bar}
      {a.note && <div className="mt-2">{a.note}</div>}
    </div>
  ) : null;
  return (
    <RowCtx.Provider value={row}>
    <Pane top={top} bar={head ? null : a.bar}>
      <article aria-label={jumpLabel(s)}>
        {failed}
        {wait}
        <Body d={d} s={s} c={c} />
        {!F && !isCi(s) && st !== "done" && <Skeleton />}
        <QAList c={c} />
        {a.pre}
      </article>
    </Pane>
    </RowCtx.Provider>
  );
}

/** Render again when an auto-advanced card's beat is over, so its buttons come alive. */
function useArmed(d: Desk, key: string) {
  const [, tick] = useState(0);
  const armed = d.s.armed;
  useEffect(() => {
    if (!armed || armed.key !== key) return;
    const left = ARM_MS - (Date.now() - armed.at);
    if (left <= 0) return;
    const t = setTimeout(() => tick((n) => n + 1), left + 20);
    return () => clearTimeout(t);
  }, [armed, key]);
}

/** Where the folds and the draft go, while the full card is on its way. */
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

/** A row's one action under the card pane, with its helper line and any message. */
function OneAction({ d, k, children, help }: { d: Desk; k: string; children: ReactNode; help: string }) {
  const msg = d.s.msgs[k] || d.s.payload?.ctx?.msgs?.[k];
  return (
    <>
      <Btns>{children}</Btns>
      <p data-help-line className="m-0 mt-1.5 text-xs text-text-secondary">
        {help}
      </p>
      {msg && <Msg className="mt-2">{msg}</Msg>}
    </>
  );
}

/** A pull request or issue the orchestrator chose not to look at. */
export function SkipView({ d, k, top }: { d: Desk; k: Skip; top?: ReactNode }) {
  const key = skipKey(k);
  const off = d.ro || !d.s.connected || (!!d.s.busy[key] && !d.s.busy[key].loading);
  return (
    <Pane
      top={top}
      bar={
        <OneAction d={d} k={key} help="Asks the orchestrator to look at it.">
          <Button
            main
            disabled={off}
            onClick={() => d.bringBack(key, { repo: k.repo, kind: k.kind, num: k.num })}
            aria-label={`Bring back ${k.kind} #${k.num}`}
          >
            Bring back
          </Button>
        </OneAction>
      }
    >
      <article aria-label={`Not looked at: ${k.kind} #${k.num}`}>
        <RepoLine d={d} repo={k.repo} />
        <h3 className="m-0 text-[15px] font-semibold text-text-primary">
          <span className="font-mono text-text-secondary">
            {k.kind === "issue" ? "Issue " : ""}#{k.num}
          </span>{" "}
          {k.kind === "issue" ? "Issue not looked at" : "Pull request not looked at"}
        </h3>
        <div className="mt-3">
          <p className="m-0 flex items-start gap-2 rounded-lg bg-surface-850 px-3 py-2 text-[13px] text-text-primary">
            <Bot size={15} className="mt-0.5 flex-none text-accent-500" aria-label="Orchestrator" />
            <span className="min-w-0 [overflow-wrap:anywhere]">{k.reason || "No reason given."}</span>
          </p>
        </div>
      </article>
    </Pane>
  );
}

/** A review session at work on an item with no card yet: its card comes when it is done. */
export function RunView({ d, r, top }: { d: Desk; r: Run; top?: ReactNode }) {
  return (
    <Pane
      top={top}
      bar={
        <OneAction d={d} k={`open:${r.id}`} help="Its card shows up in Needs you when the review is done.">
          <OpenSession d={d} id={r.id} main>
            Open review session
          </OpenSession>
        </OneAction>
      }
    >
      <article aria-label={`Reviewing #${r.num ?? ""}`}>
        <RepoLine d={d} repo={r.repo} />
        <h3 className="m-0 text-[15px] font-semibold text-text-primary">
          {r.num ? <span className="mr-1 font-mono text-text-secondary">#{r.num}</span> : null}
          {r.title}
        </h3>
        <p className="mt-1 mb-0 text-[13px] text-text-secondary">
          {r.author ? `${r.author} · ` : ""}
          Reviewing{r.since ? ` since ${clock(r.since)}` : ""}. No card yet.
        </p>
      </article>
    </Pane>
  );
}

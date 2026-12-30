// The page as an app shell filling the frame: the desks as tabs (in aoe's own header where it draws them),
// then the overview of them all, or a desk: its card list and the shown card, or the desk's own page, side by side, each scrolling in its own
// box. On a wide frame the overview shows a card itself, beside what waits. In a narrow frame on a desktop
// the list sits above the card, and on a phone the two are views with a bar under the card (usePhone.ts). The page
// itself never scrolls.
import clsx from "clsx";
import { ArrowLeft, ChevronLeft, ChevronRight, type LucideIcon, SquareArrowOutUpRight } from "lucide-react";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { AskSaid } from "./components/AskDesk";
import { CardView, SessionGone } from "./components/Cards";
import { DeskOff, Elsewhere } from "./components/DeskOff";
import { DeskPage } from "./components/DeskPage";
import { OrchSaid } from "./components/OrchButton";
import { NoneListed } from "./components/NoneListed";
import { ReadsWait } from "./components/ReadsWait";
import { HomeView } from "./components/Home";
import { GroupView } from "./components/Labels";
import { InstructionsView } from "./components/Instructions";
import { Shortcuts } from "./components/Keys";
import { SetUpPage } from "./components/SetUp";
import { ListColumn } from "./components/Split";
import { Manage } from "./components/Manage";
import { AllDesks, Overview } from "./components/Overview";
import { TextSheet } from "./components/TextSheet";
import { openSheet } from "./sheet";
import { Button, Msg, Note } from "./components/ui";
import { ImagesCtx } from "./links";
import { askBox } from "./drafts";
import { ALL, allNew, arr, askedAbout, askedText, askKey, askOf, CARD_GONE, CARD_UNREAD, deskRow, deskTitle, HOME, inAll, MANAGE, placeIn, queueOf, refOf, roundsOf, selOf, titleOf, wentTo, type Action, type DeskState } from "./model";
import type { DeskStore } from "./store";
import { diskFull, warningsOf } from "./warnings";
import { WarningBanner } from "./components/Warnings";
import { UndoRow, UndoStatus } from "./components/UndoBanner";
import { useAnswered } from "./components/timing";
import { useDesk, type Desk } from "./useDesk";
import { isPhone, usePhone } from "./usePhone";

/** The desk that the key `n` asks now, if any: on All with no card or label open, where the desks are listed. */
function askedBy(s: DeskState, n: number) {
  if (s.desk !== ALL || s.group || allNew(s) || isPhone()) return;
  const id = arr(s.desks?.rows)[n - 1]?.id;
  return id && askOf(s, id).asks ? id : undefined;
}

/** Under the card on a phone, in reach of the thumb: back, the card's place among all that wait, a question about the
 *  card, the card's session, and the card before and after. */
function CardBar({ d }: { d: Desk }) {
  const q = queueOf(d.s);
  const at = placeIn(q, d.s.desk, d.sel.key);
  const desk = askOf(d.s, d.s.desk);
  const it = d.sel.entry?.item;
  const session = it?.session && !it.sessionGone && d.s.pane.session !== it.session ? it.session : undefined;
  // a failed open is said over the bar, in full: beside the button it would crowd the bar
  const err = session && d.s.msgs[`open:${session}`];
  const ask = () =>
    it &&
    openSheet({
      title: desk.title,
      asks: `Ask the ${desk.name} about ${refOf(it)} ${titleOf(it)}`,
      done: "Send",
      value: askedText(d.s, it.key),
      box: { placeholder: `Your question about ${refOf(it)}` },
      sends: true,
      attach: { files: d.files, box: askBox(askKey(d.s.desk, it.key)) },
      keep: (text) => d.dispatch({ type: "typed", desk: askKey(d.s.desk, it.key), text }),
      put: (text) => {
        void d.ask(it.key, askedAbout(d.full(it.key) || it), text.trim());
        return true;
      },
    });
  const back = d.s.fromAll ? "Back to all desks" : "Back to the cards";
  const step = (by: 1 | -1, label: string, Icon: LucideIcon) => (
    <Button small onClick={() => d.dispatch({ type: "step", by })} disabled={!q[at + by]} aria-label={label}>
      <Icon size={15} aria-hidden />
    </Button>
  );
  const tight = "min-w-11 @max-[24rem]:px-2!";
  return (
    <div data-card-bar className="@container flex-none border-t border-surface-700 pb-(--safe-bottom)">
      {err && (
        <p role="alert" className="m-0 px-3 pt-1.5 text-xs text-status-error-text">
          {err}
        </p>
      )}
      <div className="px-2 py-1.5">
        <UndoRow d={d}>
          <div className="flex items-center gap-1 *:[button]:flex-none @min-[24rem]:gap-1.5">
            <Button small onClick={() => d.dispatch({ type: "back" })} aria-label={back} className={tight}>
              <ArrowLeft size={15} aria-hidden />
            </Button>
            {/* with no room for all of it, the count wraps out of sight: the buttons keep their size */}
            <span className="flex h-4 min-w-0 flex-1 flex-wrap overflow-hidden font-mono text-xs whitespace-nowrap text-text-secondary tabular-nums before:h-4 before:content-['']">
              <span>{at >= 0 ? `${at + 1} of ${q.length}` : ""}</span>
            </span>
            {it && !d.ro && (
              <Button small aria-label={`Ask the ${desk.name}`} onClick={ask} className={tight}>
                Ask
              </Button>
            )}
            {session && (
              // a phone has no room for tabs: it opens in place of the page
              <Button small onClick={() => d.openSession(session)} className="tap:px-2.5! @max-[24rem]:px-2!">
                <SquareArrowOutUpRight size={13} aria-hidden className="@max-[24rem]:hidden" />
                Work session
              </Button>
            )}
            {/* in two lines where a wide font leaves no room for one */}
            {it && <SessionGone s={it} className="min-w-0 px-1" />}
            {at >= 0 && step(-1, "Previous card", ChevronLeft)}
            {at >= 0 && step(1, "Next card", ChevronRight)}
          </div>
        </UndoRow>
      </div>
    </div>
  );
}

function Detail({ d, className }: { d: Desk; className?: string }) {
  const e = d.sel.entry;
  const phone = usePhone();
  if (d.s.payload && d.sel.key === HOME)
    return <HomeView d={d} />;
  let body;
  if (!d.s.payload) body = <Note className="p-5">Loading…</Note>;
  else if (!e && wentTo(d.s)) body = <Note className="p-5">{{ card: CARD_GONE, round: CARD_GONE, unread: CARD_UNREAD, "": "Loading…" }[wentTo(d.s)?.gone ?? ""]}</Note>;
  else if (e) body = <CardView key={`${d.s.desk}:${e.key}`} d={d} s={e.item} />;
  else
    body = (
      <div className="grid flex-1 place-items-center p-6">
        <Note>Nothing needs you.</Note>
      </div>
    );
  return (
    <main
      aria-label="Card"
      // folding the phone then leaves the card, not the list
      onClickCapture={() => d.dispatch({ type: "view", view: "card" })}
      className={clsx(
        "card-shadow flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900",
        className,
      )}
    >
      {body}
      {phone && <CardBar d={d} />}
    </main>
  );
}

const PHONE_SHEET = "phone:rounded-t-[28px] phone:rounded-b-none phone:border-x-0 phone:border-b-0";

export default function App({ store }: { store: DeskStore }) {
  const d = useDesk(store);
  const { s } = d;
  const p = s.payload;
  const dispatch = useRef(d.dispatch);
  const gAt = useRef(0);
  const [shortcuts, setShortcuts] = useState(false);
  const closeShortcuts = useCallback(() => setShortcuts(false), []);
  // keyboard moves put focus on the selected row (or the card) and announce it; mouse and auto-advance do not
  const statusRef = useRef<HTMLParagraphElement>(null);
  const focusSelected = useCallback(() => {
    const st = store.get();
    const sel = selOf(st);
    const phone = isPhone();
    let target: HTMLElement | null = null;
    if (inAll(st)) {
      const key = `${st.desk}:${sel.key}`;
      target = [...document.querySelectorAll<HTMLElement>('nav[aria-label="What waits"] [data-key]')].find((el) => el.dataset.key === key) ?? null;
    } else if (!(phone && st.view === "card")) {
      target = [...document.querySelectorAll<HTMLElement>('nav[aria-label="Cards"] [data-key]')].find((el) => el.dataset.key === sel.key) ?? null;
    }
    // a list folded to its line (beside a session) keeps the focus that line was given
    if (!target && !document.activeElement?.closest?.("[data-list-line]"))
      target = document.querySelector<HTMLElement>('main[aria-label="Card"] article h3');
    target?.focus({ preventScroll: true });
    const it = sel.entry?.item;
    if (statusRef.current) statusRef.current.textContent = it ? `Selected card: ${refOf(it)} ${titleOf(it)}` : "";
  }, [store]);
  // arrows, j/k, g g and G, and Cmd/Ctrl+arrows move through the cards; `?` lists the shortcuts; Esc leaves a phone's card and Instructions.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // no key is for the card behind it, wherever the focus is
      if (document.querySelector("[data-message-desks]")) return;
      const t = e.target as HTMLElement | null;
      // the card behind a text sheet, or behind words still being spoken, takes no key for its answer
      const behind = !!document.querySelector("[data-sheet], [data-recording]");
      // u, or Ctrl/Cmd+Z outside a text field, takes back the answer the card shows, or the last one given
      const undoKey = e.key === "u" ? !e.metaKey && !e.ctrlKey : e.key === "z" && (e.metaKey || e.ctrlKey) && !e.shiftKey;
      if (undoKey && !e.altKey && !t?.matches?.("textarea,input,select,[contenteditable]")) {
        // the open card's own comes first
        const b = document.querySelector<HTMLButtonElement>("main [data-undo]") ?? document.querySelector<HTMLButtonElement>("[data-undo]");
        if (b && !b.disabled && !behind) {
          e.preventDefault();
          if (!e.repeat) b.click();
        }
        return;
      }
      const typing = !!t?.matches?.("textarea,input,select,[contenteditable]");
      const inDialog = !!t?.closest?.('[role="dialog"], [role="menu"]');
      const modal = () => !!document.querySelector("[data-sheet],[data-media-full],[data-shortcuts]");
      const send = (a: Action) => {
        const before = store.get();
        flushSync(() => dispatch.current(a));
        if (store.get() !== before) focusSelected();
      };
      const go = (to: "prev" | "next" | "first" | "last") => send({ type: "go", to });
      // Ctrl/Cmd+Enter, from the reply box or anywhere on the card, presses the filled button:
      // whatever the card recommends, never a fixed Approve; in a question about the card it sends the question
      if (
        e.key === "Enter" &&
        !t?.closest?.("[data-ask-about]") &&
        !behind &&
        // with a question open the keys may be meant for it, unless they come from the card's own answer
        (!document.querySelector("[data-ask-about]") || !!t?.closest?.("[data-ask], [data-actions]")) &&
        (e.metaKey || e.ctrlKey) &&
        !e.altKey &&
        !e.shiftKey &&
        store.get().page === "desk"
      ) {
        const b = document.querySelector<HTMLButtonElement>(
          'main [data-primary="true"]',
        );
        if (b && !b.disabled && b.getAttribute("aria-disabled") !== "true") {
          e.preventDefault();
          // a held key still comes here once its question is sent and the box is gone
          if (!e.repeat) b.click();
        }
        return;
      }
      // ? opens the keyboard shortcuts, outside fields and other dialogs
      if (e.key === "?" && !typing && !inDialog && !e.metaKey && !e.ctrlKey && !e.altKey) {
        if (e.repeat || modal()) return;
        e.preventDefault();
        setShortcuts(true);
        return;
      }
      // 1 to 9 ask a desk's orchestrator from All while no card is open, in the order of the desks; also from its tab, just clicked
      if (/^[1-9]$/.test(e.key) && store.get().desk === ALL && !store.get().group) {
        if (inDialog || modal() || e.repeat || typing || e.metaKey || e.ctrlKey || e.altKey) return;
        const id = askedBy(store.get(), +e.key);
        if (!id) return;
        e.preventDefault();
        dispatch.current({ type: "asking", at: { desk: id, at: "list" } });
        return;
      }
      if (typing || inDialog || modal() || t?.matches?.("[role=separator],[role=tab]") || e.altKey) return;
      // Instructions: Esc goes back to the desk's cards
      if (store.get().page === "instructions") {
        if (e.key === "Escape") {
          e.preventDefault();
          send({ type: "page", page: "desk" });
        }
        return;
      }
      if (store.get().page !== "desk") return;
      // Cmd/Ctrl + Up/Down: the first or last card, as a desktop list
      if ((e.metaKey || e.ctrlKey) && !e.shiftKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
        e.preventDefault();
        go(e.key === "ArrowUp" ? "first" : "last");
        return;
      }
      if (e.metaKey || e.ctrlKey) return;
      if (e.key === "Escape") {
        const st = store.get();
        if (isPhone() && st.page === "desk" && st.view === "card") {
          e.preventDefault();
          send({ type: "back" });
        }
        return;
      }
      // vim: gg first, G last, j/k next and previous along with the arrows
      if (e.key === "g" && !e.shiftKey) {
        e.preventDefault();
        if (e.repeat) return;
        const now = Date.now();
        if (now - gAt.current < 800) {
          gAt.current = 0;
          go("first");
        } else gAt.current = now;
        return;
      }
      if (e.key === "G" && e.shiftKey) {
        e.preventDefault();
        gAt.current = 0;
        go("last");
        return;
      }
      const to =
        e.key === "ArrowUp" || e.key === "ArrowLeft" || e.key === "k"
          ? "prev"
          : e.key === "ArrowDown" || e.key === "ArrowRight" || e.key === "j"
            ? "next"
            : null;
      gAt.current = 0;
      if (!to || store.get().page !== "desk") return;
      e.preventDefault();
      go(to);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [store, focusSelected]);

  // a desk that is off says so and can be turned on; what needs the maintainer is the banner under the
  // tabs, and what passes by itself a badge beside the status (components/Warnings.tsx)
  const { desk, view, page } = s;
  const about = page === "about";
  const all = inAll(s);
  const warnings = s.off || desk === MANAGE ? [] : warningsOf(d).filter((w) => !w.badge && !(about && w.key.startsWith("stopped:")) && !(w.setup && page === "desk" && !all)); // its page says it itself
  // a phone has no home: its card list is the home
  const phone = usePhone();
  const noCard = phone && !!p && view === "card" && d.sel.key === HOME;
  useEffect(() => {
    if (noCard) d.dispatch({ type: "view", view: "list" });
  }, [noCard, d]);
  const retryMsg = s.msgs.retry || p?.ctx?.msgs?.retry;
  const group = s.group?.shown && page === "desk" && <GroupView key={s.group.label} d={d} className={PHONE_SHEET} />;
  const title = desk === ALL || all ? "All desks" : desk === MANAGE ? "Manage desks" : p ? deskTitle(p) : s.off?.title || deskRow(s)?.title || "Desk";
  const card = view === "card";
  const went = wentTo(s);
  const read = d.sel.entry && d.full(d.sel.key); // its History shows only then
  const marked = went && read && roundsOf(read, went).some((h) => h.n === went.n);
  const arming = useAnswered(d, HOME);
  // a card on the page has the row for Undo in the bar under it
  const bar = page === "desk" && !s.off && !group && (phone ? card && !noCard : !!d.sel.entry);
  // the open desk's own; on All the card's desk's, and what each desk said to a question, or why its orchestrator did
  // not open (a desk's own page says that itself)
  const news = (
    <>
      <WarningBanner warnings={warnings} footer={retryMsg && !about ? <Msg>{retryMsg}</Msg> : null} />
      {[desk, ...(all ? arr(s.desks?.rows).map((r) => r.id).filter((id) => id !== desk) : [])].map((id) => (
        <Fragment key={id}>
          <AskSaid d={d} desk={id} className="flex-none px-4 pb-1.5" />
          {!about && <OrchSaid d={d} desk={id} className="flex-none px-4 pb-1.5" />}
        </Fragment>
      ))}
    </>
  );
  if (s.desks?.elsewhere) return <Elsewhere>{s.desks.elsewhere}</Elsewhere>;
  return (
    <ImagesCtx value={!!s.ctx.webImages}>
      <div className="flex h-full flex-col overflow-hidden bg-page text-sm text-text-primary">
        <h1 className="sr-only">{title}</h1>
        {/* the page moved on by itself: said, since focus does not follow */}
        <p role="status" className="sr-only">
          {s.armed && s.armed.key === d.sel.entry?.key ? `Next card: ${titleOf(d.sel.entry.item)}` : ""}
          {marked ? `Card ${went.n} of its History is marked.` : ""}
        </p>
        <p ref={statusRef} data-said role="status" className="sr-only" />
        <div className="h-2 flex-none" />
        <UndoStatus d={d} />
        <NoneListed d={d} />
        <WarningBanner warnings={diskFull(s.desks?.diskLeft)} />
        <ReadsWait d={d} />
        {s.unmoved && <Msg className="flex-none px-4 pb-1.5">{s.unmoved}</Msg>}
        {!all && news}
        <div id="desk" className={clsx("flex min-h-0 flex-1 gap-2 px-2 pb-[max(0.5rem,var(--safe-bottom))] stack:flex-col phone:px-0 phone:pb-0", arming && "pointer-events-none")}>
          {!desk ? (
            <Note className="p-3">Loading…</Note>
          ) : all || (desk === ALL && s.wide) ? (
            <AllDesks d={d}>
              {group || all && (
                <div className="flex min-h-0 min-w-0 flex-1 flex-col">
                  <div className="-mx-2 flex-none">{news}</div>
                  <Detail d={d} />
                </div>
              )}
            </AllDesks>
          ) : group && (phone || desk === ALL) ? (
            group
          ) : desk === ALL ? (
            <Overview d={d} />
          ) : desk === MANAGE ? (
            <Manage d={d} className={PHONE_SHEET} />
          ) : s.off ? (
            <DeskOff key={desk} d={d} className={PHONE_SHEET} />
          ) : page === "instructions" ? (
            <InstructionsView d={d} className={PHONE_SHEET} />
          ) : p?.ctx?.setup && !arr(p.items).length && !about && !group ? (
            <SetUpPage key={desk} d={d} />
          ) : (
            <>
              {!(about && phone) && <ListColumn d={d} cardOpen={card} />}
              {/* a box not on the screen can't be scrolled to where it was left */}
              {about && p ? <DeskPage key={desk} d={d} /> : group || (card || !phone) && <Detail d={d} className={PHONE_SHEET} />}
            </>
          )}
        </div>
        {!bar && (
          <div className="flex-none px-2 pb-[max(0.5rem,var(--safe-bottom))] empty:hidden phone:pt-1.5">
            <UndoRow d={d} />
          </div>
        )}
      </div>
      <TextSheet />
      {shortcuts && <Shortcuts asks={[1, 2, 3, 4, 5, 6, 7, 8, 9].some((n) => askedBy(s, n))} onClose={closeShortcuts} />}
    </ImagesCtx>
  );
}

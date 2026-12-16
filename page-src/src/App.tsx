// The page as an app shell filling the frame: the desks as tabs (in aoe's own header where it draws them),
// then the overview of them all, or a desk: its card list and the shown card side by side, each scrolling in its own
// box. On a wide frame a card opened from the overview shows there, beside what waits. In a narrow frame on a desktop
// the list sits above the card, and on a phone the two are views with a bar under the card (usePhone.ts). The page
// itself never scrolls.
import clsx from "clsx";
import { Check, ChevronLeft, ChevronRight, MessageSquare, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { CardView } from "./components/Cards";
import { DeskOff } from "./components/DeskOff";
import { HomeView } from "./components/Home";
import { InstructionsView } from "./components/Instructions";
import { ListColumn } from "./components/Split";
import { Manage } from "./components/Manage";
import { AllDesks, Overview } from "./components/Overview";
import { TabBar } from "./components/Tabs";
import { Button, Msg, Note } from "./components/ui";
import { LinksCtx } from "./links";
import { ALL, arr, deskRow, deskTitle, HOME, inAll, MANAGE, placeIn, queueOf } from "./model";
import type { DeskStore } from "./store";
import { warningsOf } from "./warnings";
import { WarningBanner } from "./components/Warnings";
import { useDesk, type Desk } from "./useDesk";
import { isPhone, usePhone } from "./usePhone";

/** Under the card on a phone, in reach of the thumb: back, the card's place among all that wait, the desk's
 *  orchestrator, and the one before and after. */
function CardBar({ d }: { d: Desk }) {
  const q = queueOf(d.s);
  const at = placeIn(q, d.s.desk, d.sel.key);
  const orch = d.s.payload?.orch?.session;
  // a failed open is said over the bar, in full: beside the button it would crowd the bar
  const err = orch ? d.s.msgs[`open:${orch}`] : undefined;
  const step = (by: 1 | -1, label: string, Icon: LucideIcon) => (
    <Button small onClick={() => d.dispatch({ type: "step", by })} disabled={!q[at + by]} aria-label={label}>
      <Icon size={15} aria-hidden />
    </Button>
  );
  return (
    <div data-card-bar className="hidden flex-none border-t border-surface-700 phone:block">
      {err && (
        <p role="alert" className="m-0 px-3 pt-1.5 text-xs text-status-error-text">
          {err}
        </p>
      )}
      <div className="flex items-center gap-2 px-2 py-1.5">
        <Button small onClick={() => d.dispatch({ type: "back" })} aria-label={d.s.fromAll ? "Back to all desks" : "Back to the cards"}>
          <ChevronLeft size={15} aria-hidden />
          {d.s.fromAll ? "All" : "Cards"}
        </Button>
        <span className="mr-auto font-mono text-xs whitespace-nowrap text-text-secondary tabular-nums">
          {at >= 0 ? `${at + 1} of ${q.length}` : ""}
        </span>
        {orch && (
          <Button small aria-label="Open orchestrator" onClick={() => d.openSession(orch)}>
            <MessageSquare size={14} aria-hidden />
            Ask
          </Button>
        )}
        {at >= 0 && step(-1, "Previous card", ChevronLeft)}
        {at >= 0 && step(1, "Next card", ChevronRight)}
      </div>
    </div>
  );
}

function Detail({ d, phone, className }: { d: Desk; phone: boolean; className?: string }) {
  const e = d.sel.entry;
  if (d.s.payload && d.sel.key === HOME)
    return <HomeView d={d} className={className} />;
  let body;
  if (!d.s.payload) body = <Note className="p-5">Loading…</Note>;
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
      className={clsx(
        "card-shadow flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900",
        className,
      )}
    >
      {body}
      {phone && <Sent d={d} />}
      <CardBar d={d} />
    </main>
  );
}

const SENT_MS = 6000;

/** The answer just sent, while the next card is open already: where it went, and Undo. On a phone it has a row of
 *  its own, over the card's bar, so that it covers none of the next card's buttons; its space stays until the next tap
 *  or scroll, so that none of them moves away under a finger. */
function Sent({ d }: { d: Desk }) {
  const { sent } = d.s;
  const { dispatch } = d;
  const row = useRef<HTMLDivElement>(null);
  const [space, setSpace] = useState(0);
  useEffect(() => {
    if (!sent) return;
    const t = setTimeout(() => {
      setSpace(row.current!.offsetHeight);
      dispatch({ type: "sent", sent: null });
    }, Math.max(0, sent.at + SENT_MS - Date.now()));
    return () => clearTimeout(t);
  }, [sent, dispatch]);
  useEffect(() => {
    if (sent || !space) return;
    const free = () => setSpace(0);
    addEventListener("click", free); // not before: it would move what the tap is on
    addEventListener("scroll", free, true);
    return () => {
      removeEventListener("click", free);
      removeEventListener("scroll", free, true);
    };
  }, [sent, space]);
  return (
    <div
      ref={row}
      role="status"
      style={!sent && space ? { height: space } : undefined}
      className={clsx("pointer-events-none fixed inset-x-2 bottom-4 z-30 flex flex-none justify-center phone:static", sent && "phone:px-2 phone:py-1.5")}
    >
      {sent && (
        <div data-undo className="float-control pointer-events-auto flex min-w-0 items-center gap-2.5 rounded-xl py-1.5 pr-1.5 pl-3 text-[13px]">
          <Check size={14} aria-hidden className="flex-none text-status-running" />
          <span className="min-w-0 truncate">Sent to the {arr(d.s.desks?.rows).find((r) => r.id === sent.desk)?.title || "desk"}</span>
          <Button small onClick={() => void d.undoSent()}>
            Undo
          </Button>
        </div>
      )}
    </div>
  );
}

const PHONE_SHEET = "phone:rounded-t-[28px] phone:rounded-b-none phone:border-x-0 phone:border-b-0";

export default function App({ store }: { store: DeskStore }) {
  const d = useDesk(store);
  const { s } = d;
  const p = s.payload;
  const dispatch = useRef(d.dispatch);
  // up and down (and left and right) move through the list, except while typing
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      // Ctrl/Cmd+Enter, from the reply box or anywhere on the card, presses the filled button:
      // whatever the card recommends, never a fixed Approve
      if (
        e.key === "Enter" &&
        (e.metaKey || e.ctrlKey) &&
        !e.altKey &&
        !e.shiftKey &&
        store.get().page !== "instructions"
      ) {
        const b = document.querySelector<HTMLButtonElement>(
          'main [data-primary="true"]',
        );
        if (b && !b.disabled && b.getAttribute("aria-disabled") !== "true") {
          e.preventDefault();
          b.click();
        }
        return;
      }
      if (
        store.get().page === "instructions" ||
        t?.matches?.("textarea,input,select,[role=separator],[role=tab]") ||
        e.metaKey ||
        e.ctrlKey ||
        e.altKey
      )
        return;
      // [ hides or shows the card list on a desktop
      if (e.key === "[") {
        if (isPhone() || !store.get().payload || inAll(store.get())) return;
        e.preventDefault();
        const hide = !store.get().layout.collapsed;
        store.setLayout({ collapsed: hide });
        return;
      }
      if (e.key === "Escape" && inAll(store.get())) {
        e.preventDefault();
        dispatch.current({ type: "back" });
        return;
      }
      const to =
        e.key === "ArrowUp" || e.key === "ArrowLeft"
          ? "prev"
          : e.key === "ArrowDown" || e.key === "ArrowRight"
            ? "next"
            : null;
      if (!to) return;
      e.preventDefault();
      dispatch.current({ type: "go", to });
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [store]);

  // a desk that is off says so and can be turned on; what needs the maintainer is the banner under the
  // tabs, and what passes by itself a badge beside the status (components/Warnings.tsx)
  const { desk, view, page } = s;
  const all = inAll(s);
  const warnings = s.off || desk === MANAGE ? [] : warningsOf(d).filter((w) => !w.badge);
  // a phone has no home: its card list is the home
  const phone = usePhone();
  const noCard = phone && !!p && view === "card" && d.sel.key === HOME;
  useEffect(() => {
    if (noCard) d.dispatch({ type: "view", view: "list" });
  }, [noCard, d]);
  const retryMsg = s.msgs.retry || p?.ctx?.msgs?.retry;
  const title = desk === ALL || all ? "All desks" : desk === MANAGE ? "Manage desks" : p ? deskTitle(p) : s.off?.title || deskRow(s)?.title || "Desk";
  const card = view === "card";
  const onCard = phone && card && page === "desk" && !s.off && desk !== ALL && desk !== MANAGE && d.sel.key !== HOME;
  const banner = <WarningBanner warnings={warnings} footer={retryMsg ? <Msg>{retryMsg}</Msg> : null} />;
  return (
    <LinksCtx value={s.links ? store.openUrl : null}>
      <div className="flex h-full flex-col overflow-hidden bg-surface-950 text-sm text-text-primary">
        <h1 className="sr-only">{title}</h1>
        {s.ctx.headerTabs ? <div className="h-2 flex-none" /> : <TabBar d={d} />}
        {!all && banner}
        <div id="desk" className="flex min-h-0 flex-1 gap-2 px-2 pb-2 stack:flex-col phone:px-0 phone:pb-0">
          {!desk ? (
            <Note className="p-3">Loading…</Note>
          ) : all || (desk === ALL && s.wide) ? (
            <AllDesks d={d}>
              {all && (
                <div className="flex min-h-0 min-w-0 flex-1 flex-col">
                  {/* the card's desk's own */}
                  <div className="-mx-2 flex-none">{banner}</div>
                  <Detail d={d} phone={false} />
                </div>
              )}
            </AllDesks>
          ) : desk === ALL ? (
            <Overview d={d} />
          ) : desk === MANAGE ? (
            <Manage d={d} className={PHONE_SHEET} />
          ) : s.off ? (
            <DeskOff d={d} className={PHONE_SHEET} />
          ) : page === "instructions" ? (
            <InstructionsView d={d} className={PHONE_SHEET} />
          ) : (
            <>
              <ListColumn d={d} cardOpen={card} />
              {/* a box not on the screen can't be scrolled to where it was left */}
              {(card || !phone) && <Detail d={d} phone={phone} className={PHONE_SHEET} />}
            </>
          )}
        </div>
        {!onCard && <Sent d={d} />}
      </div>
    </LinksCtx>
  );
}

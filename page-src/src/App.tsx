// The desk as an app shell filling the frame: a top bar, then the card list and the shown
// card side by side, each scrolling in its own box. Below 720px the list and the card are two
// views with a back button. The page itself never scrolls.
import clsx from "clsx";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useRef } from "react";
import { CardView } from "./components/Cards";
import { Chooser, DeskOff, DesksHome } from "./components/Desks";
import { HomeView } from "./components/Home";
import { InstructionsView } from "./components/Instructions";
import { ListPane } from "./components/List";
import { OpenSession } from "./components/OpenSession";
import { TopBar } from "./components/Orch";
import { Button, Msg, Note } from "./components/ui";
import { HOME, modeOf } from "./model";
import type { DeskStore } from "./store";
import { sharedWarnings, warningsOf } from "./warnings";
import { WarningBanner } from "./components/Warnings";
import { useDesk, type Desk } from "./useDesk";
import { usePhone } from "./usePhone";

/** The card pane's header on a phone: back to the list, the position in it, and the item's
 *  session when it has one. */
function Back({ d, session }: { d: Desk; session?: string }) {
  const at = d.list.findIndex((e) => e.key === d.sel.key);
  // a failed open is said under the bar, in full: beside the button it would crowd the bar
  const err = session ? d.s.msgs[`open:${session}`] : undefined;
  return (
    <div data-card-bar className="flex-none min-[720px]:hidden">
      <div className="flex items-center gap-2 border-b border-surface-700 px-2 py-1.5">
        <Button
          small
          onClick={() => d.dispatch({ type: "view", view: "list" })}
          aria-label="Back to the cards"
        >
          <ChevronLeft size={15} aria-hidden />
          Cards
        </Button>
        <span className="mr-auto font-mono text-xs whitespace-nowrap text-text-secondary tabular-nums">
          {at >= 0 ? `${at + 1} of ${d.list.length}` : ""}
        </span>
        {session && (
          <OpenSession
            d={d}
            id={session}
            label="Open session"
            icon={15}
            errorElsewhere
          >
            Session
          </OpenSession>
        )}
        <Button
          small
          onClick={() => d.dispatch({ type: "go", to: "prev" })}
          disabled={at <= 0}
          aria-label="Previous card"
        >
          <ChevronLeft size={15} aria-hidden />
        </Button>
        <Button
          small
          onClick={() => d.dispatch({ type: "go", to: "next" })}
          disabled={at < 0 || at >= d.list.length - 1}
          aria-label="Next card"
        >
          <ChevronRight size={15} aria-hidden />
        </Button>
      </div>
      {err && (
        <p
          role="alert"
          className="m-0 border-b border-surface-700 px-3 py-1.5 text-xs text-status-error-text"
        >
          {err}
        </p>
      )}
    </div>
  );
}

function Detail({ d, className }: { d: Desk; className?: string }) {
  const e = d.sel.entry;
  if (d.s.payload && d.sel.key === HOME)
    return <HomeView d={d} className={className} />;
  const back = <Back d={d} session={e?.item.sessionGone ? undefined : e?.item.session} />;
  let body;
  if (!d.s.payload) body = <Note className="p-5">Loading…</Note>;
  else if (e) body = <CardView key={e.key} d={d} s={e.item} top={back} />;
  else
    body = (
      <>
        {back}
        <div className="grid flex-1 place-items-center p-6">
          <Note>Nothing needs you.</Note>
        </div>
      </>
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
    </main>
  );
}

const PHONE_SHEET =
  "max-[719px]:rounded-t-[28px] max-[719px]:rounded-b-none max-[719px]:border-x-0 max-[719px]:border-b-0";

export default function App({ store }: { store: DeskStore }) {
  const d = useDesk(store);
  const { s } = d;
  const p = s.payload;
  const dispatch = useRef(d.dispatch);
  // up and down (and left and right) move through the list, except while typing
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      // Ctrl/Cmd+Enter, from the note box or anywhere on the card, presses the primary button:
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
        t?.matches?.("textarea,input,select") ||
        e.metaKey ||
        e.ctrlKey ||
        e.altKey
      )
        return;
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

  // which view: the chooser (no desk on yet, or Choose desks), the Desks Home, a desk that is
  // off, or the desk shown
  const ix = s.index;
  const mode = modeOf(s);
  // what needs the maintainer, in the banner under the top bar (components/Warnings.tsx)
  const warnings = mode === "desk" ? warningsOf(d) : sharedWarnings(ix, s.err);
  // a phone has no home: its card list is the home
  const phone = usePhone();
  const noCard = phone && !!p && s.view === "card" && d.sel.key === HOME;
  useEffect(() => {
    if (noCard) d.dispatch({ type: "view", view: "list" });
  }, [noCard, d]);
  const retryMsg = s.msgs.retry || p?.ctx?.msgs?.retry;

  const card = s.view === "card";
  const ins = s.page === "instructions";
  return (
    <div className="flex h-full flex-col overflow-hidden bg-surface-950 text-sm text-text-primary">
      <TopBar d={d} footer={retryMsg ? <Msg>{retryMsg}</Msg> : null} />
      <WarningBanner warnings={warnings} footer={retryMsg ? <Msg>{retryMsg}</Msg> : null} />
      {mode !== "desk" ? (
        <div className="flex min-h-0 flex-1 px-2 pb-2 max-[719px]:px-0 max-[719px]:pb-0">
          {mode === "choose" ? (
            <Chooser d={d} className={PHONE_SHEET} />
          ) : mode === "home" ? (
            <DesksHome d={d} className={PHONE_SHEET} />
          ) : (
            <DeskOff d={d} className={PHONE_SHEET} />
          )}
        </div>
      ) : ins ? (
        <div className="flex min-h-0 flex-1 px-2 pb-2 max-[719px]:px-0 max-[719px]:pb-0">
          <InstructionsView
            d={d}
            className="max-[719px]:rounded-t-[28px] max-[719px]:rounded-b-none max-[719px]:border-x-0 max-[719px]:border-b-0"
          />
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 gap-2 px-2 pb-2 max-[719px]:px-0 max-[719px]:pb-0">
          <ListPane
            d={d}
            className={clsx(
              "w-[clamp(18rem,28vw,24rem)] flex-none max-[719px]:w-full max-[719px]:flex-1 max-[719px]:px-2",
              card && "max-[719px]:hidden",
            )}
          />
          <Detail
            d={d}
            className={clsx(
              !card && "max-[719px]:hidden",
              "max-[719px]:rounded-t-[28px] max-[719px]:rounded-b-none max-[719px]:border-x-0 max-[719px]:border-b-0",
            )}
          />
        </div>
      )}
    </div>
  );
}

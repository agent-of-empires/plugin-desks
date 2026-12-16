// The desk as an app shell filling the frame: a top bar, then the card list and the shown
// card side by side, each scrolling in its own box; in a narrow frame on a desktop the list sits
// above the card, and on a phone the two are views with a back button (usePhone.ts). The page
// itself never scrolls.
import clsx from "clsx";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useRef } from "react";
import { AllDesks } from "./components/AllDesks";
import { CardView } from "./components/Cards";
import { DeskOff } from "./components/DeskOff";
import { HomeView } from "./components/Home";
import { InstructionsView } from "./components/Instructions";
import { ListColumn } from "./components/Split";
import { OpenSession } from "./components/OpenSession";
import { TopBar } from "./components/Orch";
import { Elsewhere } from "./components/Switcher";
import { Button, Msg, Note } from "./components/ui";
import { ALL, elsewhere, HOME } from "./model";
import type { DeskStore } from "./store";
import { warningsOf } from "./warnings";
import { WarningBanner } from "./components/Warnings";
import { useDesk, type Desk } from "./useDesk";
import { isPhone, usePhone } from "./usePhone";

/** The card pane's header on a phone: back to the list, the position in it, and the item's
 *  session when it has one. */
function Back({ d, session }: { d: Desk; session?: string }) {
  const at = d.list.findIndex((e) => e.key === d.sel.key);
  // a failed open is said under the bar, in full: beside the button it would crowd the bar
  const err = session ? d.s.msgs[`open:${session}`] : undefined;
  return (
    <div data-card-bar className="hidden flex-none phone:block">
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
        t?.matches?.("textarea,input,select,[role=separator]") ||
        e.metaKey ||
        e.ctrlKey ||
        e.altKey
      )
        return;
      // [ hides or shows the card list on a desktop
      if (e.key === "[") {
        if (isPhone()) return;
        e.preventDefault();
        const hide = !store.get().layout.collapsed;
        store.setLayout({ collapsed: hide });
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

  // a desk that is off says so and can be turned on; what needs the maintainer is the banner under the top
  // bar, and what passes by itself a badge in it (components/Warnings.tsx)
  const all = s.desk === ALL;
  const off = !!s.off;
  const warnings = off || all ? [] : warningsOf(d);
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
      <TopBar key={off ? "off" : all ? ALL : "on"} d={d} notices={warnings.filter((w) => w.badge)} footer={retryMsg ? <Msg>{retryMsg}</Msg> : null} />
      {elsewhere(s) && <Elsewhere d={d} />}
      <WarningBanner warnings={warnings.filter((w) => !w.badge)} footer={retryMsg ? <Msg>{retryMsg}</Msg> : null} />
      {all ? (
        <div className="flex min-h-0 flex-1 px-2 pb-2 phone:px-0 phone:pb-0">
          <AllDesks d={d} className={PHONE_SHEET} />
        </div>
      ) : off ? (
        <div className="flex min-h-0 flex-1 px-2 pb-2 phone:px-0 phone:pb-0">
          <DeskOff d={d} className={PHONE_SHEET} />
        </div>
      ) : ins ? (
        <div className="flex min-h-0 flex-1 px-2 pb-2 phone:px-0 phone:pb-0">
          <InstructionsView d={d} className={PHONE_SHEET} />
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 gap-2 px-2 pb-2 stack:flex-col phone:px-0 phone:pb-0">
          <ListColumn d={d} cardOpen={card} />
          <Detail
            d={d}
            className={clsx(!card && "phone:hidden", PHONE_SHEET)}
          />
        </div>
      )}
    </div>
  );
}

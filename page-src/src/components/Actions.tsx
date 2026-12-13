import { Ellipsis } from "lucide-react";
import {
  Children,
  cloneElement,
  isValidElement,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactElement,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { usePhone } from "../usePhone";
import { Button } from "./ui";


/** A card's buttons. On a phone: the primary (the recommended action, marked data-primary;
 * else the first) and More, which opens a bottom sheet with the rest, so no button is cut
 * off at the edge. */
export function Actions({ children }: { children: ReactNode }) {
  const phone = usePhone();
  const all = Children.toArray(children).filter(isValidElement);
  const [open, setOpen] = useState(false);
  const more = useRef<HTMLButtonElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const at = Math.max(0, all.findIndex((x) => !!(x.props as Record<string, unknown>)["data-primary"]));
  const lead = all[at];
  const rest = all.filter((_, i) => i !== at);
  const show = open && phone && rest.length > 0;

  useEffect(() => {
    if (!show) return;
    sheet.current?.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        setOpen(false);
      }
    };
    addEventListener("keydown", key, true);
    const back = more.current;
    const node = sheet.current;
    return () => {
      removeEventListener("keydown", key, true);
      // back to More, unless an action moved focus on (Send back's note sheet, with the keyboard up)
      const f = document.activeElement;
      if (!f || f === document.body || node?.contains(f)) back?.focus();
    };
  }, [show]);

  if (!phone || all.length < 2)
    return <div className="flex flex-wrap items-center gap-2">{all}</div>;

  return (
    <div className="flex items-center gap-2">
      {/* data-lead: the short label of a combined action; a label still too long wraps to
          two lines in the button, which grows from its 44px */}
      <div data-lead className="flex min-w-0 flex-1 [&>button]:w-full [&>button]:min-w-0 [&>button]:h-auto! [&>button]:min-h-11 [&>button]:py-1.5 [&>button]:text-center [&>button]:leading-tight [&>button]:whitespace-normal!">
        {lead}
      </div>
      <Button
        ref={more}
        aria-haspopup="dialog"
        aria-expanded={show}
        onClick={() => setOpen(true)}
        title={`${rest.length} more`}
      >
        <Ellipsis size={16} aria-hidden />
        More
      </Button>
      {show &&
        createPortal(
          <div className="fixed inset-0 z-50 flex flex-col justify-end" data-sheet>
            <div
              className="absolute inset-0 bg-black/45"
              onClick={() => setOpen(false)}
              aria-hidden
            />
            <div
              ref={sheet}
              role="dialog"
              aria-modal="true"
              aria-label="More actions"
              className="float-control relative max-h-[80%] overflow-y-auto overscroll-contain rounded-t-[28px] border-b-0 px-4 pt-2 pb-[calc(1rem+env(safe-area-inset-bottom,0px))]"
              // any action closes the sheet; the card shows what it did. Opening a session does not:
              // it leaves the page, or its failure shows beside the button, here
              onClickCapture={(e) => {
                const t = e.target as Element;
                if (t.closest("button") && !t.closest("[data-keep-sheet]")) setTimeout(() => setOpen(false));
              }}
            >
              <div className="mx-auto mb-2 h-1 w-9 rounded-full bg-surface-600" aria-hidden />
              <div className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-2 [&>button]:w-full [&>button]:h-auto! [&>button]:min-h-11 [&>button]:py-1.5 [&>button]:text-center [&>button]:leading-tight [&>button]:whitespace-normal! [&>span]:col-span-full [&>span]:ml-0! [&>span>button]:min-h-11 [&>span>button]:flex-1">
                {headed(rest)}
                <Button onClick={() => setOpen(false)}>Cancel</Button>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </div>
  );
}

const HEADING: Record<string, string> = { decide: "Decide", send: "Send back", aside: "Set aside" };

/** The sheet's buttons under the three headings of what they do (their data-kind). */
function headed(rest: ReactElement[]) {
  let last = "";
  return rest.flatMap((x) => {
    const k = String((x.props as Record<string, unknown>)["data-kind"] || "");
    if (!HEADING[k] || k === last) return [x];
    last = k;
    return [
      <h3 key={`h-${k}`} className="col-span-full m-0 mt-1 text-xs font-medium text-text-secondary first:mt-0">
        {HEADING[k]}
      </h3>,
      x,
    ];
  });
}

const GAP = 8;
const MORE_W = 84;

const isAside = (x: ReactElement) => (x.props as Record<string, unknown>)["data-kind"] === "aside";

/** A card's buttons in its header (720 px and up): one row, the recommended button first, and
 *  what does not fit under More, a menu; set aside buttons (data-kind aside) are always there.
 *  A hidden copy of the row measures the buttons, so the split follows their real widths. */
export function RowActions({ children, end }: { children: ReactNode; end?: ReactNode }) {
  const kids = Children.toArray(children).filter(isValidElement);
  const at = kids.findIndex((x) => !!(x.props as Record<string, unknown>)["data-primary"]);
  const all = at > 0 ? [kids[at], ...kids.filter((_, i) => i !== at)] : kids;
  // a lone button stays in the row, whatever it does
  const always = all.length > 1 ? all.filter(isAside) : [];
  const order = all.filter((x) => !always.includes(x));
  const box = useRef<HTMLDivElement>(null);
  const meas = useRef<HTMLDivElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const moreRef = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState(order.length);
  const [open, setOpen] = useState(false);
  const sig = all.map((x) => String(x.key)).join("|");
  const hasEnd = !!end;

  useLayoutEffect(() => {
    const el = box.current;
    const m = meas.current;
    if (!el || !m) return;
    const calc = () => {
      const w = [...m.children].map((c) => (c as HTMLElement).offsetWidth);
      const avail = el.clientWidth - (endRef.current ? endRef.current.offsetWidth + GAP : 0) - (always.length ? MORE_W + GAP : 0);
      const total = w.reduce((a, x, i) => a + x + (i ? GAP : 0), 0);
      // nothing measured (not laid out yet, or no layout at all): show every button
      if (total <= avail || el.clientWidth <= 0) return setFit(w.length);
      let used = 0;
      let n = 0;
      for (let i = 0; i < w.length; i++) {
        const next = used + w[i] + (i ? GAP : 0);
        if (next + (always.length ? 0 : GAP + MORE_W) > avail) break;
        used = next;
        n++;
      }
      setFit(Math.max(1, n));
    };
    calc();
    if (typeof ResizeObserver === "undefined") return; // jsdom, an old browser: measured once
    const ro = new ResizeObserver(calc);
    ro.observe(el);
    return () => ro.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sig, hasEnd]);

  useEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLElement>("button:not(:disabled)")?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        setOpen(false);
        moreRef.current?.focus();
      }
    };
    const away = (e: MouseEvent) => {
      if (!menu.current?.contains(e.target as Node) && !moreRef.current?.contains(e.target as Node)) setOpen(false);
    };
    addEventListener("keydown", key, true);
    addEventListener("mousedown", away, true);
    return () => {
      removeEventListener("keydown", key, true);
      removeEventListener("mousedown", away, true);
    };
  }, [open]);

  const shown = order.slice(0, fit);
  const rest = [...order.slice(fit), ...always];
  return (
    <div ref={box} className="relative min-w-0">
      <div data-row className="flex flex-nowrap items-center gap-2">
        {shown}
        {rest.length > 0 && (
          <Button
            ref={moreRef}
            aria-haspopup="menu"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            title={`${rest.length} more`}
          >
            <Ellipsis size={16} aria-hidden />
            More
          </Button>
        )}
        {end && (
          <div ref={endRef} className="ml-auto flex-none">
            {end}
          </div>
        )}
      </div>
      {open && rest.length > 0 && (
        <div
          ref={menu}
          role="menu"
          aria-label="More actions"
          className="float-control absolute top-full right-0 z-20 mt-1 flex min-w-52 flex-col gap-1 rounded-xl p-1.5 [&>button]:w-full [&>button]:justify-start [&>span]:w-full [&>span>button]:flex-1 [&>span>button]:justify-start"
          // any action closes the menu; opening a session keeps it, to show a failure beside it
          onClickCapture={(e) => {
            const t = e.target as Element;
            if (t.closest("button") && !t.closest("[data-keep-sheet]")) setTimeout(() => setOpen(false));
          }}
        >
          {rest.map((x) => cloneElement(x as ReactElement<Record<string, unknown>>, { role: "menuitem" }))}
        </div>
      )}
      {/* the measuring copy: after the row, never seen, never in the accessibility tree */}
      <div
        ref={meas}
        aria-hidden
        inert
        className="pointer-events-none invisible absolute top-0 left-0 flex flex-nowrap gap-2"
      >
        {order.map((x) =>
          cloneElement(x as ReactElement<Record<string, unknown>>, {
            key: `m-${String(x.key)}`,
            "data-primary": undefined,
            "aria-keyshortcuts": undefined,
            onClick: undefined,
            "data-measure": true,
          }),
        )}
      </div>
    </div>
  );
}

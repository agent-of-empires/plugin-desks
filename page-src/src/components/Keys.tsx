// The keyboard shortcuts, on `?`: a modal the page's arrows and shortcuts cannot reach through. `Esc` or `?` closes it and
// focus goes back to where it was. The labels name the key a Mac or another desktop keyboard has.
import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { Button } from "./ui";

const MOD = typeof navigator !== "undefined" && /Mac|iPhone|iPad|iPod/.test(navigator.platform || navigator.userAgent) ? "⌘" : "Ctrl";

type Row = [keys: string, what: string];
type Group = { name: string; rows: Row[] };

const ASKS = "1–9";
const SHORTCUTS: Group[] = [
  {
    name: "Cards",
    rows: [
      ["↓ or j", "Next card"],
      ["↑ or k", "Previous card"],
      ["gg", "First card"],
      ["G", "Last card"],
      [`${MOD}↓ / ${MOD}↑`, "Last / first card"],
      ["Enter", "Open the focused row, or press the focused button"],
      [`${MOD}Enter`, "Send the card's main answer or button"],
      ["u", "Take back the answer the card shows"],
      [`${MOD}Z`, "Take back the answer, outside a text field"],
      ["Esc", "Close a card on a phone"],
    ],
  },
  {
    name: "Lists and desks",
    rows: [
      ["← / →", "Move between desk tabs (when a tab has focus)"],
      [ASKS, "Ask a desk's orchestrator, from All while no card is open"],
      ["? ", "Show these shortcuts"],
      ["Esc", "Close a menu or dialog; leave Instructions"],
    ],
  },
];

const KBD = "inline-flex min-w-7 items-center justify-center rounded-md border border-surface-700 bg-surface-850 px-1.5 py-0.5 font-mono text-xs text-text-primary";

/** The shortcuts dialog. Mounted only while open, so its cleanup puts focus back where it was. `asks`: 1 to 9 work now. */
export function Shortcuts({ asks, onClose }: { asks: boolean; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;
    box.current?.focus({ preventScroll: true });
    // capture: the page behind listens for arrows, Esc, g, j, k and ?; none may reach it
    const key = (e: KeyboardEvent) => {
      // a second ? closes these and goes on to aoe, whose own shortcuts are behind them
      if (e.key === "?") {
        onClose();
        return;
      }
      e.stopPropagation();
      if (e.key === "Escape") {
        onClose();
        return;
      }
      if (e.key === "Tab") {
        const all = [...box.current!.querySelectorAll<HTMLElement>("button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex='-1'])")];
        if (!all.length) return;
        const i = all.indexOf(document.activeElement as HTMLElement);
        const to = i < 0 ? (e.shiftKey ? all.length - 1 : 0) : (i + (e.shiftKey ? -1 : 1) + all.length) % all.length;
        e.preventDefault();
        all[to].focus();
        return;
      }
      // everything else only stops here: the arrows scroll this box, Enter and Space press its buttons, and a copy works
    };
    addEventListener("keydown", key, true);
    return () => {
      removeEventListener("keydown", key, true);
      back?.focus?.({ preventScroll: true });
    };
  }, [onClose]);
  return (
    <div
      data-shortcuts
      className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-labelledby="shortcuts-title"
        tabIndex={-1}
        className="float-control max-h-full w-[min(38rem,100%)] overflow-y-auto rounded-xl border border-surface-700 bg-surface-900 p-5 text-note text-text-primary outline-none"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="shortcuts-title" className="m-0 text-title font-semibold">
              Keyboard shortcuts
            </h2>
            <p className="mt-1 mb-0 text-xs text-text-secondary">Vim keys work too. Shortcuts stay quiet while you type in a field.</p>
            <p className="mt-1 mb-0 text-xs text-text-secondary">Press ? again for aoe's own shortcuts.</p>
          </div>
          <Button small aria-label="Close keyboard shortcuts" aria-keyshortcuts="Escape" onClick={onClose}>
            <X size={14} aria-hidden />
          </Button>
        </div>
        <div className="mt-4 grid gap-5">
          {SHORTCUTS.map((g) => (
            <section key={g.name} aria-label={g.name}>
              <h3 className="m-0 mb-1.5 text-xs font-medium text-text-secondary">{g.name}</h3>
              <dl className="m-0 grid gap-1.5">
                {g.rows.filter(([keys]) => asks || keys !== ASKS).map(([keys, what]) => (
                  <div key={keys} className="flex items-baseline gap-3">
                    <dt className="w-32 flex-none">
                      <kbd className={KBD}>{keys.trim()}</kbd>
                    </dt>
                    <dd className="m-0 min-w-0 flex-1 text-text-primary">{what}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}

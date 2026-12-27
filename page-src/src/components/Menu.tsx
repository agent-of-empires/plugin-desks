// The ⋯ button at the end of a row or a page's head, with what is needed too seldom for a button of its own.
import clsx from "clsx";
import { Ellipsis } from "lucide-react";
import { useCallback, useRef, useState, type RefObject } from "react";
import { Button, Popover } from "./ui";

export interface MenuItem {
  label: string;
  onPick: () => void;
  disabled?: boolean;
  /** it takes something away */
  stop?: boolean;
}

const STEP: Record<string, (at: number, n: number) => number> = {
  ArrowDown: (at, n) => (at + 1) % n,
  ArrowUp: (at, n) => (at - 1 + n) % n,
  Home: () => 0,
  End: (_, n) => n - 1,
};

export function Menu({ label, items, disabled, button }: { label: string; items: MenuItem[]; disabled?: boolean; button?: RefObject<HTMLButtonElement | null> }) {
  const [open, setOpen] = useState(false);
  const own = useRef<HTMLButtonElement>(null);
  const at = button || own;
  const list = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  const first = items.findIndex((x) => !x.disabled);
  return (
    <>
      <Button small ref={at} aria-label={label} title={label} aria-haspopup="menu" aria-expanded={open} disabled={disabled} onClick={() => setOpen(!open)} className="w-8 px-0! tap:w-11">
        <Ellipsis size={15} aria-hidden />
      </Button>
      <Popover menu anchor={at} open={open} onClose={close} label={label} className="min-w-44 p-1">
        <div
          ref={list}
          role="none"
          className="grid"
          onKeyDown={(e) => {
            if (e.key === "Tab") return close();
            const step = STEP[e.key];
            if (!step) return;
            e.preventDefault();
            e.stopPropagation();
            const all = [...list.current!.querySelectorAll<HTMLElement>("button:not(:disabled)")];
            all[step(all.indexOf(document.activeElement as HTMLElement), all.length)]?.focus();
          }}
        >
          {items.map((x, i) => (
            <button
              key={x.label}
              type="button"
              role="menuitem"
              autoFocus={i === first}
              disabled={x.disabled}
              onClick={() => {
                close();
                at.current?.focus({ preventScroll: true });
                x.onPick();
              }}
              className={clsx(
                "min-h-8 cursor-pointer rounded-lg px-2.5 text-left hover:bg-surface-800 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:min-h-11",
                x.stop && "text-status-error-text",
              )}
            >
              {x.label}
            </button>
          ))}
        </div>
      </Popover>
    </>
  );
}

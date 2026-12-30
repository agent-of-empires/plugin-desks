// A setting of the orchestrator's session that is chosen from a list aoe gives: its row, and under it the list with the default
// first. The cards are those of aoe's New session wizard. choosing() in places.py has the same for the terminal.
import clsx from "clsx";
import { useId, useRef, useState, type ReactNode } from "react";
import type { Listed } from "../types";
import { useUnsent } from "../useUnsent";
import { Row } from "./Row";
import { Button, FIELD } from "./ui";

/** Choices from which on they can be searched, and how many show at once. */
const LONG = 8;
const SHOWN = 30;
const CARD = "flex min-h-11 w-full min-w-0 cursor-pointer flex-wrap items-center gap-x-2 rounded-xl border px-3 py-2.5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45";
const NAME = "min-w-0 text-note font-semibold text-text-primary wrap-anywhere phone:text-title";
const FIELD_LINE = clsx(FIELD, "h-9 min-h-0! min-w-0 flex-1 py-0! tap:h-11");
const PLAIN = { autoCapitalize: "off", autoCorrect: "off", spellCheck: false, autoComplete: "off" } as const;

export interface Option {
  value: string;
  name: string;
  mark?: string;
  /** the mark says that it can't be used */
  bad?: boolean;
}

export interface List {
  plural: string;
  /** what is chosen; "": the default */
  value: string;
  blank: Option;
  /** a value of the desk's own that the list may not have (any more) */
  saved?: string;
  listed: Listed<unknown>;
  options: Option[];
  /** there is a list, and it is empty */
  none: string;
  /** why there is none, when that is the agent's doing */
  later?: string;
  /** what to type under "Other…" */
  free: string;
  disabled?: boolean;
  pick: (value: string) => void;
  again: () => void;
}

const entries = ({ value, blank, saved, listed, options }: List) => {
  const all = [blank, ...options];
  for (const v of new Set([value, saved]))
    if (v && !all.some((o) => o.value === v)) all.splice(1, 0, { value: v, name: v, mark: Array.isArray(listed) && listed.length ? "Not in the list" : undefined });
  return { all, on: all.find((o) => o.value === value) ?? blank };
};

export function Choose({ label, more, open, setOpen, ...list }: List & { label: string; more?: ReactNode; open: boolean; setOpen: (open: boolean) => void }) {
  const id = useId();
  const row = useRef<HTMLButtonElement>(null);
  const close = () => {
    setOpen(false);
    row.current?.focus();
  };
  return (
    <div data-choose={list.plural} onKeyDown={(e) => open && e.key === "Escape" && (e.stopPropagation(), close())}>
      <Row ref={row} label={label} more={more} value={entries(list).on.name} open={open} controls={id} disabled={list.disabled} onClick={() => (open ? close() : setOpen(true))} />
      {open && (
        <div id={id} className="pb-4">
          <Cards {...list} pick={(v) => (list.pick(v), close())} />
        </div>
      )}
    </div>
  );
}

/** What there is to choose from, as cards. */
export function Cards(list: List) {
  const { plural, listed, none, later, free, disabled, pick, again } = list;
  const [find, setFind] = useState("");
  const [other, setOther] = useState<string | null>(null);
  const choose = (v: string) => {
    setFind("");
    setOther(null);
    pick(v);
  };
  const { all, on } = entries(list);
  const words = find.trim().toLowerCase();
  const fits = words ? all.filter((o) => `${o.name} ${o.value}`.toLowerCase().includes(words)) : all;
  const said =
    listed === "failed" ? `The list of ${plural} could not be read.` : listed === "later" || listed === "unasked" ? later : !Array.isArray(listed) ? `Reading the ${plural}…` : listed.length ? "" : none;
  const typed = other?.trim();
  useUnsent(!!typed);
  return (
    <div role="group" aria-label={`Orchestrator ${plural}`} className="grid gap-2">
      {all.length > LONG && (
        <input type="search" {...PLAIN} aria-label={`Search ${plural}`} placeholder={`Search ${plural}`} value={find} onChange={(e) => setFind(e.target.value)} className={clsx(FIELD_LINE, "w-full")} />
      )}
      <div className="grid grid-cols-2 gap-2">
        {fits.slice(0, SHOWN).map((o) => (
          <button
            key={o.value}
            type="button"
            aria-pressed={o === on}
            disabled={disabled}
            onClick={() => choose(o.value)}
            className={clsx(CARD, o === on ? "border-brand-600 bg-brand-600/10" : "border-surface-700/60 bg-surface-900 hover:border-surface-600")}
          >
            <span className={NAME}>{o.name}</span>
            {o.mark && (
              <span className={clsx("rounded px-1.5 py-px text-xs", o.bad ? "bg-status-warning/15 text-status-warning" : "bg-surface-700 text-text-primary")}>{o.mark}</span>
            )}
          </button>
        ))}
        {other === null && (
          <button type="button" disabled={disabled} onClick={() => setOther("")} className={clsx(CARD, "border-surface-700/60 bg-surface-900 hover:border-surface-600")}>
            <span className={NAME}>Other…</span>
          </button>
        )}
      </div>
      {fits.length > SHOWN && <p className="m-0 text-xs text-text-secondary phone:text-note">{`${fits.length - SHOWN} more: search for a part of the name.`}</p>}
      {words && !fits.length && <p className="m-0 text-xs text-text-secondary phone:text-note">{`No name has “${find.trim()}” in it.`}</p>}
      {other !== null && (
        <div className="flex items-center gap-2">
          <input
            autoFocus
            {...PLAIN}
            aria-label={free}
            placeholder={free}
            maxLength={80}
            value={other}
            onChange={(e) => setOther(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.nativeEvent.isComposing || !typed) return;
              e.preventDefault(); // the row has the focus then, and would open again
              choose(typed);
            }}
            className={FIELD_LINE}
          />
          <Button disabled={!typed || disabled} onClick={() => choose(typed!)}>
            Use
          </Button>
        </div>
      )}
      <div role="status" className="flex flex-wrap items-center gap-2 text-xs text-text-secondary empty:hidden phone:text-note">
        {said}
        {listed === "failed" && (
          <Button small onClick={again}>
            Try again
          </Button>
        )}
      </div>
    </div>
  );
}

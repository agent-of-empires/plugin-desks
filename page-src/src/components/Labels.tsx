// The labels the orchestrators put on cards: a box that lists them, and the cards of the one opened, where one press
// answers all that are ticked.
import clsx from "clsx";
import { ArrowLeft, ChevronRight, Tag, Undo2 } from "lucide-react";
import { useState } from "react";
import { arr, cardId, HOLD_MS, refOf, ticked, titleOf, tooMany, wordsFor } from "../model";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { useSpeech } from "../speech";
import { AnswerBar } from "./AnswerBar";
import { SpokenField, SpokenProblem } from "./SpokenField";
import { DeskIcon } from "./Tabs";
import { useNow } from "./timing";
import { Button, Msg, Note, TooLong } from "./ui";

/** Labels listed before Show all. */
const FEW = 5;
/** How long a note on the last answer stays. */
const NOTE_MS = 30_000;
const ROW = "flex w-full cursor-pointer items-center gap-2 px-3 py-1.5 text-left text-note hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11";
const TICK = "size-4 flex-none accent-brand-500 tap:size-5";

/** The last answer to several cards, with Undo while some of it is unread. */
function Pressed({ d }: { d: Desk }) {
  const p = d.s.press;
  const now = useNow(p ? Math.max(p.end, p.said.note ? p.seen + NOTE_MS : 0) : 0);
  if (!p || (!p.left && !(p.said.note && now < p.seen + NOTE_MS))) return null;
  const hold = Math.max(0, p.end - now);
  return (
    <section aria-label="Your last answer to a label" data-pressed className="relative overflow-hidden rounded-lg bg-surface-800 inset-ring inset-ring-surface-600">
      {p.left > 0 && (
        <div className="flex h-8 items-center gap-2 pl-3 text-note text-text-primary tap:h-11">
          <span role="status" className="min-w-0 flex-1 truncate">
            {p.what} · {p.left} card{p.left > 1 && "s"} · {p.label}
          </span>
          {/* u is for the last seconds only: later it would be a surprise */}
          <Button small data-undo={hold > 0 || undefined} disabled={d.ro || !d.s.connected} onClick={() => void d.undoLabel()} className="h-full! rounded-none! border-y-0! border-r-0! font-semibold">
            <Undo2 size={14} aria-hidden />
            Undo
          </Button>
        </div>
      )}
      {p.said.note && <p role="status" className="m-0 px-3 py-1.5 text-xs text-status-warning">{p.said.note}</p>}
      {hold > 0 && <div aria-hidden className="absolute bottom-0 left-0 h-0.5 bg-status-warning transition-[width] duration-100 ease-linear" style={{ width: `${Math.min(1, hold / HOLD_MS) * 100}%` }} />}
    </section>
  );
}

export function Labels({ d, className }: { d: Desk; className?: string }) {
  const { labels, group } = d.s;
  const [all, setAll] = useState(false);
  const shown = all ? labels : labels.slice(0, FEW);
  return (
    <div className={clsx("grid gap-2 empty:hidden", className)}>
      {labels.length > 0 && (
        <section aria-label="Labels" className="overflow-hidden rounded-xl border border-surface-700 bg-surface-900">
          <h2 className="m-0 flex items-center gap-2 px-3 py-2 text-note font-medium text-text-primary">
            <Tag size={14} aria-hidden className="flex-none text-text-secondary" />
            Labels
            <span className="ml-auto truncate text-xs font-normal text-text-muted">open one to answer it at once</span>
          </h2>
          <ul className="m-0 list-none divide-y divide-surface-700 border-t border-surface-700 p-0">
            {shown.map((x) => (
              <li key={x.name}>
                <button type="button" data-label={x.name} aria-current={group?.label === x.name || undefined} disabled={d.ro} onClick={() => d.openLabel(x.name)}
                  className={clsx(ROW, group?.label === x.name && "bg-surface-800 shadow-[inset_2px_0_0_var(--color-session-active)]")}>
                  <span title={x.name} className="min-w-0 flex-1 truncate text-text-primary">{x.name}</span>
                  <span className="font-mono text-xs text-text-secondary tabular-nums">{x.n}</span>
                  <ChevronRight size={14} aria-hidden className="flex-none text-text-muted" />
                </button>
              </li>
            ))}
            {labels.length > FEW && (
              <li>
                <button type="button" onClick={() => setAll(!all)} className={clsx(ROW, "text-text-secondary")}>
                  {all ? "Show fewer" : `Show all ${labels.length}`}
                </button>
              </li>
            )}
          </ul>
        </section>
      )}
      {!group?.shown && <Pressed d={d} />}
    </div>
  );
}

/** The cards of the open label: ticked ones get the answer, and each opens as itself. */
export function GroupView({ d, className }: { d: Desk; className?: string }) {
  const phone = usePhone();
  const { group, desks, press } = d.s;
  const { label, rows, ticks, out, why } = group!;
  const field = `label:${label}`;
  const speech = useSpeech(field);
  const text = wordsFor(d.s, label);
  const on = ticked(d.s);
  const off = !!out || d.ro || !d.s.connected || speech.busy || !!tooMany(text);
  // each button once, by how many cards have it; a card has the one it recommends first
  const count = (b: string) => ticked(d.s, b).length;
  const buttons = [...new Set(on.flatMap((c) => c.buttons))].sort((a, b) => count(b) - count(a));
  const main = buttons.find((b, i) => !i && on.some((c) => c.rec === b));
  const icon = new Map(arr(desks?.rows).map((r) => [r.id, r.icon]));
  const tick = (list: typeof on, to: boolean) => d.dispatch({ type: "group", is: { ticks: { ...ticks, ...Object.fromEntries(list.map((c) => [cardId(c), to])) } } });
  const cls = "max-w-full phone:h-auto! phone:min-h-11 phone:min-w-[28%] phone:flex-1 phone:px-2! phone:whitespace-normal!";
  return (
    <main aria-label={`Cards labelled ${label}`} data-group className={clsx("card-shadow flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900", className)}>
      <div className="scroll-box flex min-h-0 flex-1 flex-col px-5 pt-3 max-sm:px-4">
        <div className="order-first flex items-center gap-2 pb-2">
          <Button small aria-label="Back" onClick={() => d.dispatch({ type: "label", label: null })} className="border-transparent! bg-transparent! px-1.5! tap:w-11">
            <ArrowLeft size={16} aria-hidden />
          </Button>
          <h2 className="m-0 min-w-0 flex-1 truncate text-title font-semibold text-text-primary">{label}</h2>
          {!!rows?.length && (
            <label className="flex flex-none cursor-pointer items-center gap-2 font-mono text-xs text-text-secondary tabular-nums tap:min-h-11">
              {on.length} of {rows.length}
              <input type="checkbox" aria-label="All cards" checked={on.length === rows.length} ref={(el) => void (el && (el.indeterminate = on.length > 0 && on.length < rows.length))}
                disabled={!!out} onChange={() => tick(rows, on.length < rows.length)} className={TICK} />
            </label>
          )}
        </div>
        {!rows?.length && !why && <Note className="py-2">{rows ? "No card has this label now." : "Loading…"}</Note>}
        <ul aria-label={label} className="m-0 list-none divide-y divide-surface-700 p-0 pb-3">
          {arr(rows).map((c) => {
            const id = cardId(c);
            return (
              <li key={id} data-row={`${c.desk}:${c.key}`} className="flex items-stretch">
                <label className="grid flex-none cursor-pointer place-items-center pr-3 tap:min-w-11 tap:pr-1">
                  <input type="checkbox" aria-label={titleOf(c)} checked={!!ticks[id]} disabled={!!out} onChange={(e) => tick([c], e.target.checked)} className={TICK} />
                </label>
                <button type="button" aria-label={`Open ${titleOf(c)}`} onClick={() => d.dispatch({ type: "card", desk: c.desk, key: c.key, fromAll: true, fromLabel: true })}
                  className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 py-2 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11">
                  <span className="min-w-0 flex-1">
                    <span className={clsx("flex items-center gap-2 text-note font-medium", ticks[id] ? "text-text-primary" : "text-text-muted")}>
                      {c.num && <b className="max-w-[7rem] flex-none truncate font-mono text-xs font-medium text-text-secondary">{refOf(c)}</b>}
                      <span title={titleOf(c)} className="min-w-0 truncate">{titleOf(c)}</span>
                    </span>
                    <span className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-text-secondary">
                      <DeskIcon name={icon.get(c.desk)} size={13} />
                      <span className="min-w-0 truncate">{c.ask}</span>
                    </span>
                  </span>
                  {!phone && <span className="max-w-[35%] flex-none truncate text-xs text-text-secondary">{c.buttons.join(" / ") || "Your words, or open it"}</span>}
                  <ChevronRight size={14} aria-hidden className="flex-none text-text-muted" />
                </button>
              </li>
            );
          })}
        </ul>
        {phone && <div className="flex-1" />}
        <AnswerBar>
          <div className={clsx("grid w-full gap-2", !phone && "max-w-[46rem]")}>
            <Pressed key={press?.by} d={d} />
            {why && <Msg>{why}</Msg>}
            {!!rows?.length && (
              <>
                <SpokenField field={field} put={(text) => d.dispatch({ type: "said", label, text })} value={text} inline rows={1} disabled={d.ro || !!out}
                  placeholder={on.length ? `Reply to all ${on.length} (optional)` : "Reply (optional)"} aria-label="Reply to the ticked cards"
                  className="field-sizing-content min-h-9.5! max-h-40 tap:min-h-12! supports-[field-sizing:content]:resize-none! phone:max-h-24" />
                <SpokenProblem field={field} />
                <TooLong text={text} />
                <div data-group-actions className="flex max-h-36 flex-wrap items-center gap-2 overflow-y-auto">
                  {buttons.map((b) => (
                    <Button key={b} main={b === main} data-primary={b === main || undefined} data-button={b} disabled={off} onClick={() => void d.answerLabel(b)} className={cls}>
                      {b} {count(b)}
                    </Button>
                  ))}
                  {text.trim() && on.length > 0 && (
                    <Button disabled={off} onClick={() => void d.answerLabel()} className={cls}>Send reply only {on.length}</Button>
                  )}
                </div>
                {on.some((c) => buttons.some((b) => !c.buttons.includes(b))) && <Note className="text-xs">A button answers the ticked cards that have it. The others stay.</Note>}
              </>
            )}
          </div>
        </AnswerBar>
      </div>
    </main>
  );
}

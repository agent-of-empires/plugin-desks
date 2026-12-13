// The Desks page's own parts: the switcher in the top bar, the combined Home (what needs you
// across the desks that are on), the chooser that turns desks on or off, and what a desk that
// is off shows. Each desk's words come from the index; nothing here knows a desk by name.
import clsx from "clsx";
import { CircleCheck, House, Inbox, Settings2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { chooserOf, deskLine, deskRow, desksOn, homeRows, needAll, refOf, titleOf } from "../model";
import type { DeskRow } from "../types";
import type { Desk } from "../useDesk";
import { Button, Msg, Note } from "./ui";

const TAB =
  "inline-flex h-7 flex-none cursor-pointer items-center gap-1.5 rounded-lg px-2 text-xs whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:h-11 tap:px-3";

function Count({ n, loud }: { n: number | string; loud?: boolean }) {
  return (
    <span
      data-count
      className={clsx(
        "inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full px-1.5 font-mono text-[11px] leading-none tabular-nums",
        loud ? "bg-status-warning/15 text-status-warning" : "bg-surface-800 text-text-muted",
      )}
    >
      {n}
    </span>
  );
}

/** Home, then each desk that is on, with what it needs of you. On a phone it scrolls sideways
 *  on its own row. */
export function DeskSwitcher({ d, className }: { d: Desk; className?: string }) {
  const ix = d.s.index;
  const on = desksOn(ix);
  if (!ix || !on.length) return null;
  const all = needAll(ix);
  const cur = d.s.desk;
  const tab = (active: boolean) =>
    clsx(TAB, active ? "bg-surface-800 font-medium text-text-bright" : "text-text-secondary hover:bg-surface-850 hover:text-text-primary");
  return (
    <nav aria-label="Desks" data-switcher className={clsx("flex min-w-0 items-center gap-0.5 overflow-x-auto", className)}>
      <button
        type="button"
        aria-current={!cur ? "page" : undefined}
        aria-label={`Home: ${all ? `${all} need you` : "nothing needs you"}`}
        onClick={() => d.switchDesk("")}
        className={tab(!cur)}
      >
        <House size={13} aria-hidden className="flex-none" />
        Home
        {all > 0 && <Count n={all} loud />}
      </button>
      {on.map((k) => {
        const need = k.setup ? 0 : k.need || 0;
        return (
          <button
            key={k.id}
            type="button"
            data-desk={k.id}
            aria-current={cur === k.id ? "page" : undefined}
            aria-label={`${k.title}: ${deskLine(k)}`}
            title={`${k.title}: ${deskLine(k)}`}
            onClick={() => d.switchDesk(k.id)}
            className={tab(cur === k.id)}
          >
            {k.title}
            {k.setup ? (
              <span className="text-[11px] text-accent-500">set up</span>
            ) : (
              need > 0 && <Count n={need} loud />
            )}
          </button>
        );
      })}
    </nav>
  );
}

function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-1">
      <div className="flex items-center gap-2 px-2">
        <h3 className="m-0 flex-1 text-xs font-medium text-text-secondary">{title}</h3>
        {aside}
      </div>
      <ul className="m-0 list-none space-y-px p-0">{children}</ul>
    </section>
  );
}

const ROW =
  "flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11";

function DeskTag({ k }: { k: DeskRow }) {
  return (
    <span data-desk-tag className="max-w-[8rem] flex-none truncate rounded border border-surface-700 px-1.5 text-[11px] leading-[18px] text-text-secondary">
      {k.title}
    </span>
  );
}

/** The combined Home: what needs you across the desks, each row opening its desk's card. */
export function DesksHome({ d, className }: { d: Desk; className?: string }) {
  const ix = d.s.index;
  const on = desksOn(ix);
  const rows = homeRows(ix);
  const setup = on.filter((k) => k.setup);
  const more = ix?.home?.more || 0;
  const n = needAll(ix);
  const calm = !n && !setup.length;
  return (
    <main
      aria-label="Desks home"
      className={clsx(
        "card-shadow flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900",
        className,
      )}
    >
      <div className="scroll-box mx-auto min-h-0 w-full max-w-3xl flex-1 space-y-5 px-5 py-5 max-sm:px-3 max-sm:py-4">
        <header className="flex items-start gap-3" data-home={calm ? "clear" : "need"}>
          <span
            aria-hidden
            className={clsx(
              "mt-0.5 grid size-9 flex-none place-items-center rounded-full",
              calm ? "bg-status-running/12 text-status-running" : "bg-status-warning/12 text-status-warning",
            )}
          >
            {calm ? <CircleCheck size={18} /> : <Inbox size={18} />}
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="m-0 text-base font-semibold text-text-primary">
              {n ? `${n} card${n === 1 ? "" : "s"} need${n === 1 ? "s" : ""} you.` : "Nothing needs you."}
            </h2>
            <p className="m-0 mt-0.5 text-[13px] text-text-secondary">
              {on.length === 1 ? `One desk is on: ${on[0].title}.` : `${on.length} desks are on.`}
            </p>
          </div>
          {rows.length > 0 && (
            <Button main onClick={() => d.switchDesk(rows[0].desk.id, rows[0].item.key)} className="flex-none max-sm:hidden">
              Open the first
            </Button>
          )}
        </header>
        {rows.length > 0 && (
          <Button main onClick={() => d.switchDesk(rows[0].desk.id, rows[0].item.key)} className="w-full sm:hidden">
            Open the first
          </Button>
        )}
        <Section title="Needs you">
          {setup.map((k) => (
            <li key={`setup:${k.id}`}>
              <button type="button" data-setup-row={k.id} onClick={() => d.switchDesk(k.id)} className={ROW}>
                <DeskTag k={k} />
                <span className="min-w-0 flex-1 truncate text-[13px] text-accent-500">Set up the {k.title} with its orchestrator</span>
              </button>
            </li>
          ))}
          {rows.map(({ desk: k, item: it }) => {
            const meta = [it.stageLabel, it.kindLabel && it.kindLabel !== it.stageLabel ? it.kindLabel : ""].filter(Boolean).join(" · ");
            return (
              <li key={`${k.id}:${it.key}`}>
                <button
                  type="button"
                  data-home-row={`${k.id}:${it.key}`}
                  aria-label={`${k.title}: ${refOf(it)} ${titleOf(it)}`}
                  onClick={() => d.switchDesk(k.id, it.key)}
                  className={clsx(ROW, "max-sm:flex-wrap max-sm:gap-y-0.5")}
                >
                  <DeskTag k={k} />
                  <b className="max-w-[9rem] flex-none truncate font-mono text-xs font-medium text-text-secondary tabular-nums">{refOf(it)}</b>
                  <span className="min-w-0 flex-1 truncate text-[13px] text-text-primary">{titleOf(it)}</span>
                  {it.state === "failed" && <span className="flex-none text-xs text-status-error-text">Failed</span>}
                  <span className="max-w-[40%] flex-none truncate text-xs text-text-muted max-sm:max-w-full max-sm:basis-full max-sm:pl-0.5">
                    {meta}
                    {it.note ? `${meta ? " · " : ""}${it.note}` : ""}
                  </span>
                </button>
              </li>
            );
          })}
          {!rows.length && !setup.length && <Note className="px-2 text-xs">Nothing needs you on any desk.</Note>}
          {more > 0 && (
            <p data-more className="m-0 px-2 pt-1 text-xs text-text-secondary">
              and {more} more in their desks
            </p>
          )}
        </Section>
        <Section
          title="Desks"
          aside={
            <Button small onClick={() => d.dispatch({ type: "choosing", open: true })}>
              <Settings2 size={13} aria-hidden />
              Choose desks
            </Button>
          }
        >
          {on.map((k) => (
            <li key={k.id}>
              <button type="button" data-desk-row={k.id} onClick={() => d.switchDesk(k.id)} className={ROW}>
                <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-text-primary">{k.title}</span>
                <span className={clsx("flex-none text-xs", k.setup ? "text-accent-500" : (k.need || 0) > 0 ? "text-status-warning" : "text-text-muted")}>
                  {deskLine(k)}
                </span>
              </button>
            </li>
          ))}
        </Section>
      </div>
    </main>
  );
}

/** Which desks are on: the first thing a new install shows, and Choose desks later. The
 *  plugin's Desks setting, when it lists them, decides instead, and the page only shows it. */
export function Chooser({ d, className }: { d: Desk; className?: string }) {
  const ix = d.s.index;
  const c = chooserOf(ix, d.ro);
  const [ticked, setTicked] = useState<string[] | null>(null);
  const now = ticked ?? c.ticked;
  const busy = !!d.s.busy.desks;
  const msg = d.s.msgs.desks || ix?.msgs?.desks || "";
  const same = [...now].sort().join(",") === [...c.ticked].sort().join(",");
  const toggle = (id: string, on: boolean) => setTicked(on ? [...new Set([...now, id])] : now.filter((x) => x !== id));
  return (
    <main
      aria-label="Choose desks"
      className={clsx(
        "card-shadow flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900",
        className,
      )}
    >
      <div className="scroll-box mx-auto flex min-h-0 w-full max-w-2xl flex-1 flex-col gap-4 px-5 py-6 max-sm:px-3 max-sm:py-4">
        <header>
          <h2 className="m-0 text-base font-semibold text-text-primary">Which desks do you want?</h2>
          <p className="m-0 mt-1 text-[13px] text-text-secondary">
            Each desk you turn on gets its own orchestrator, which sets the desk up with you in its session. A desk that is off
            starts nothing.
          </p>
        </header>
        <fieldset className="m-0 flex flex-col gap-2 border-0 p-0" disabled={c.locked || busy}>
          <legend className="sr-only">Desks</legend>
          {c.desks.map((k) => (
            <label
              key={k.id}
              data-choice={k.id}
              className={clsx(
                "flex items-start gap-3 rounded-lg border px-3 py-2.5",
                now.includes(k.id) ? "border-accent-500/50 bg-surface-850" : "border-surface-700",
                c.locked ? "cursor-default" : "cursor-pointer hover:border-surface-600",
              )}
            >
              <input
                type="checkbox"
                checked={now.includes(k.id)}
                onChange={(e) => toggle(k.id, e.target.checked)}
                className="mt-0.5 size-4 flex-none accent-accent-500 tap:size-5"
              />
              <span className="min-w-0 flex-1">
                <span className="block text-[13px] font-medium text-text-primary">{k.title}</span>
                {k.about && <span className="block text-xs text-text-secondary">{k.about}</span>}
              </span>
              {k.on && <span className="flex-none text-xs text-status-running">On</span>}
            </label>
          ))}
        </fieldset>
        {c.fromSetting && (
          <p data-from-setting className="m-0 text-[13px] text-text-secondary">
            Set in the plugin's Desks setting. Change it there to turn desks on or off.
          </p>
        )}
        {c.unknown.length > 0 && (
          <p data-unknown className="m-0 text-[13px] text-status-warning">
            The Desks setting names {c.unknown.join(", ")}, which {c.unknown.length === 1 ? "is" : "are"} no desk here.
          </p>
        )}
        {!c.fromSetting && (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              main
              disabled={c.locked || (c.first ? !now.length : same)}
              pending={busy ? "sending" : false}
              onClick={() => void d.setDesks(now)}
            >
              {c.first ? "Turn on" : "Save"}
            </Button>
            {!c.first && (
              <Button onClick={() => d.dispatch({ type: "choosing", open: false })} disabled={busy}>
                Cancel
              </Button>
            )}
            {d.ro && <span className="text-xs text-text-muted">Read-only: the desks can be chosen where you are signed in.</span>}
          </div>
        )}
        {msg &&
          (/^(Could not|Nothing|Refused)/.test(msg) ? (
            <Msg>{msg}</Msg>
          ) : (
            <p role="status" className="m-0 text-[13px] text-text-secondary">
              {msg}
            </p>
          ))}
      </div>
    </main>
  );
}

/** A desk's own page while that desk is off. */
export function DeskOff({ d, className }: { d: Desk; className?: string }) {
  const k = deskRow(d.s.index, d.s.desk);
  return (
    <main
      aria-label="Desk off"
      className={clsx(
        "card-shadow grid min-h-0 min-w-0 flex-1 place-items-center rounded-xl border border-surface-700 bg-surface-900 p-6",
        className,
      )}
    >
      <div className="max-w-md space-y-3 text-center">
        <h2 className="m-0 text-base font-semibold text-text-primary">The {k?.title || d.s.desk} is off.</h2>
        {k?.about && <p className="m-0 text-[13px] text-text-secondary">{k.about}</p>}
        <Button
          main
          onClick={() => {
            d.switchDesk("");
            d.dispatch({ type: "choosing", open: true });
          }}
        >
          Choose desks
        </Button>
      </div>
    </main>
  );
}

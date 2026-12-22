// Manage desks: the choice on a new install, and later where one is added, removed or brought back.
import clsx from "clsx";
import { ChevronLeft, Sparkles } from "lucide-react";
import { useState, type ReactNode } from "react";
import { ALL, arr, MANAGE } from "../model";
import { clearForm, formOf } from "../newDesk";
import { useSpeech } from "../speech";
import type { ManageBody, DeskRow } from "../types";
import type { Desk } from "../useDesk";
import { useUnsent } from "../useUnsent";
import { Designs, EditDesk, NewDesk } from "./Designs";
import { DeskIcon, Pager, RowState } from "./Tabs";
import { Button, Msg, Note } from "./ui";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="grid grid-cols-[minmax(0,1fr)] justify-items-start gap-2 *:w-full [&>button]:w-auto">
      <h3 className="m-0 text-note font-semibold text-text-primary">{title}</h3>
      {children}
    </section>
  );
}

const ROW = "flex min-h-11 flex-wrap items-center gap-x-2.5 gap-y-1.5 px-3 py-1.5";
const LIST = "m-0 list-none divide-y divide-surface-700 rounded-lg border border-surface-700 p-0";

const ADD = "rounded-lg border";
const TICK = "mt-0.5 size-4 flex-none accent-brand-500 tap:size-5";

const some = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** What becomes of what the desk holds. */
function left([cards, sessions]: [number, number]) {
  return [
    cards ? `Its ${some(cards, "open card")} ${cards === 1 ? "waits" : "wait"} with it.` : "",
    sessions
      ? `Its ${some(sessions, "work session")} ${sessions === 1 ? "keeps" : "keep"} running with no desk to follow ${sessions === 1 ? "it" : "them"}: stop ${sessions === 1 ? "it" : "them"} in aoe if you don't want that.`
      : "",
  ].join(" ");
}

function DeskLine({ d, r, all }: { d: Desk; r: DeskRow; all: ManageBody }) {
  const [ask, setAsk] = useState<"remove" | "edit" | null>(null);
  const toggle = (what: "remove" | "edit") => setAsk(ask === what ? null : what);
  const inert = d.ro || !d.s.connected || !!d.s.busy[MANAGE];
  return (
    <li data-desk={r.id}>
      <div className={ROW}>
        <DeskIcon name={r.icon} className="text-text-secondary" />
        <span className="min-w-0 flex-1 truncate font-medium text-text-primary">{r.title}</span>
        <RowState r={r} />
        <span className="flex gap-1.5">
          <Button small disabled={d.ro} aria-label={`Open the ${r.title}`} onClick={() => d.openDesk(r.id)}>
            Open
          </Button>
          {r.own && (
            <Button small disabled={inert} aria-label={`Edit the ${r.title}`} aria-expanded={ask === "edit"} onClick={() => toggle("edit")}>
              Edit
            </Button>
          )}
          <Button small disabled={inert} aria-label={`Remove the ${r.title}`} aria-expanded={ask === "remove"} onClick={() => toggle("remove")}>
            Remove
          </Button>
        </span>
      </div>
      {ask === "edit" && <EditDesk d={d} id={r.id} title={r.title} close={() => setAsk(null)} />}
      {ask === "remove" && (
        <div data-confirm className="grid gap-2 px-3 pb-3">
          <p className="m-0 max-w-prose">
            Remove the {r.title}? Its orchestrator session is archived. Its cards, instructions and history are kept, and you can bring
            it back here. {left(all.counts?.[r.id] || [0, 0])}
          </p>
          <div className="flex gap-2">
            <Button small main tone="stop" disabled={inert} onClick={() => void d.changeDesks("desk.remove", {}, r.id)}>
              Remove
            </Button>
            <Button small onClick={() => setAsk(null)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}

function Add({ d, all, first }: { d: Desk; all: ManageBody; first: boolean }) {
  const starters = arr(all.starters);
  // both are offered ticked on a new install; later nothing is added that was not asked for
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const on = (id: string) => picked[id] ?? first;
  const chosen = starters.filter((x) => on(x.id)).map((x) => x.id);
  const [own, setOwn] = useState(false);
  useUnsent(own || Object.keys(picked).length > 0);
  const { busy: speaking } = useSpeech("new:purpose");
  const form = own && !speaking ? formOf(d) : null;
  const start = chosen.length > 1 ? `Start ${chosen.length} desks` : chosen.length ? "Start the desk" : "";
  const busy = d.s.busy[MANAGE]?.action === "desk.add";
  return (
    <>
      {starters.map((x) => (
        <label
          key={x.id}
          data-starter={x.id}
          className={clsx(
            ADD,
            "flex cursor-pointer items-start gap-3 px-3 py-2.5",
            on(x.id) ? "border-brand-500/60 bg-surface-850" : "border-surface-700 hover:bg-surface-850",
          )}
        >
          <input
            type="checkbox"
            checked={on(x.id)}
            disabled={d.ro}
            onChange={(e) => setPicked({ ...picked, [x.id]: e.target.checked })}
            className={TICK}
          />
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-2 font-medium text-text-primary">
              <DeskIcon name={x.icon} className="text-text-secondary" />
              {x.title}
            </span>
            <span className="mt-0.5 block text-note text-text-secondary">{x.about}</span>
            {arr(all.removed).some((r) => r.id === x.id) && (
              <span className="mt-0.5 block text-xs text-status-warning">Starts empty. Bring the removed one back to keep its cards.</span>
            )}
          </span>
        </label>
      ))}
      <div data-own className={clsx(ADD, "p-0", own ? "border-brand-500/60 bg-surface-850" : "border-surface-700 hover:bg-surface-850")}>
        <label className="flex cursor-pointer items-start gap-3 px-3 py-2.5">
          <input type="checkbox" checked={own} disabled={d.ro} onChange={(e) => setOwn(e.target.checked)} className={TICK} />
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-2 font-medium text-text-primary">
              <Sparkles size={14} aria-hidden className="flex-none text-text-secondary" />
              Build your own
            </span>
            <span className="mt-0.5 block">Say what it is for, and a designer drafts the desk with you.</span>
          </span>
        </label>
        {own && <NewDesk d={d} />}
      </div>
      <Button
        main
        pending={busy ? "sending" : false}
        disabled={d.ro || !d.s.connected || (own ? !form : !chosen.length) || (!!d.s.busy[MANAGE] && !busy)}
        onClick={async () => {
          const ok = await d.changeDesks("desk.add", { starters: chosen, ...(form ? { forms: [form] } : {}) });
          if (!ok || !form) return;
          clearForm(d);
          setOwn(false);
          setPicked({});
        }}
      >
        {own ? (start ? `${start} and design one` : "Design the desk") : start || "Start the desk"}
      </Button>
    </>
  );
}

/** "20261210-140500" as a day. */
const day = (at: string) =>
  new Date(Number(at.slice(0, 4)), Number(at.slice(4, 6)) - 1, Number(at.slice(6, 8))).toLocaleDateString([], {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

function Removed({ d, all }: { d: Desk; all: ManageBody }) {
  const there = new Set(arr(d.s.desks?.rows).map((r) => r.id));
  return (
    <Section title="Removed">
      <ul className={LIST}>
        {arr(all.removed).map((r) => (
          <li key={r.folder} data-removed={r.id} className={ROW}>
            <DeskIcon name={r.icon} className="text-text-muted" />
            <span className="min-w-0 flex-1 truncate text-text-primary">{r.title}</span>
            <span className="text-xs text-text-secondary">{day(r.at)}</span>
            <Button
              small
              disabled={d.ro || !d.s.connected || !!d.s.busy[MANAGE] || there.has(r.id)}
              title={there.has(r.id) ? `Remove the ${r.title} that is there first` : undefined}
              aria-label={`Bring back the ${r.title}`}
              onClick={() => void d.changeDesks("desk.restore", { folder: r.folder })}
            >
              Bring back
            </Button>
          </li>
        ))}
      </ul>
      {!!all.older && (
        <Note className="wrap-anywhere">
          {all.older} older {all.older === 1 ? "one is" : "ones are"} in {all.where}.
        </Note>
      )}
    </Section>
  );
}

export function Manage({ d, className }: { d: Desk; className?: string }) {
  const { manage: all, desks } = d.s;
  const designs = arr(all?.designs).length > 0;
  const first = !desks?.total && !designs;
  const msg = d.s.msgs[MANAGE] || all?.msg;
  return (
    <main
      aria-label="Manage desks"
      data-desk={MANAGE}
      className={clsx(
        "card-shadow scroll-box scroll-end min-h-0 min-w-0 flex-1 rounded-xl border border-surface-700 bg-surface-900 text-note text-text-secondary",
        className,
      )}
    >
      {!all ? (
        <Note className="p-5">Loading…</Note>
      ) : (
        <div className="mx-auto max-w-2xl space-y-6 px-5 py-6 max-sm:px-3 max-sm:py-4">
          <header className="grid justify-items-start gap-1">
            {desks?.total === 1 ? (
              <Button small className="mb-2" disabled={d.ro && !d.s.bodies[desks.rows[0].id]} onClick={() => d.openDesk(desks.rows[0].id)}>
                <ChevronLeft size={15} aria-hidden />
                {desks.rows[0].title}
              </Button>
            ) : (
              !!desks?.total && (
                <Button small className="mb-2" onClick={() => d.openDesk(ALL)}>
                  <ChevronLeft size={15} aria-hidden />
                  All desks
                </Button>
              )
            )}
            <h2 className="m-0 text-base font-semibold text-text-primary">{first ? "Choose your desks" : "Manage desks"}</h2>
            <p className="m-0 max-w-prose">
              A desk is one job with an orchestrator of its own: it starts sessions, follows them, and brings you a card when it needs
              you.{first && " Pick the ones you want. You can add and remove desks at any time."}
            </p>
          </header>
          {msg && (
            <div>
              <Msg className="wrap-anywhere">{msg}</Msg>
            </div>
          )}
          {all.wait ? (
            <Note>{all.wait}</Note>
          ) : (
            <>
              {designs && (
                <Section title="Being designed">
                  <Designs d={d} all={all} className={LIST} />
                </Section>
              )}
              {!!desks?.total && (
                <Section title="Your desks">
                  <ul className={LIST}>
                    {arr(desks?.rows).map((r) => (
                      <DeskLine key={r.id} d={d} r={r} all={all} />
                    ))}
                  </ul>
                  <Pager d={d} list={desks} />
                </Section>
              )}
              <Section title={first ? "Desks to start with" : "Add a desk"}>
                <Add key={first ? "first" : "more"} d={d} all={all} first={first} />
              </Section>
              {arr(all.removed).length > 0 && <Removed d={d} all={all} />}
            </>
          )}
        </div>
      )}
    </main>
  );
}

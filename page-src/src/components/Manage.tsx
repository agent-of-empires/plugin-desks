// Manage desks: the choice on a new install, and later where one is added, removed or brought back.
import clsx from "clsx";
import { Sparkles } from "lucide-react";
import { useRef, useState, type ReactNode, type RefObject } from "react";
import { flushSync } from "react-dom";
import { ALL, arr, isShut, MANAGE, pauseOf } from "../model";
import { clearForm, formOf, runsOn, typed } from "../newDesk";
import { useSpeech } from "../speech";
import type { ManageBody, DeskRow } from "../types";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { useUnsent } from "../useUnsent";
import { Designs, NewDesk } from "./Designs";
import { Every } from "./Every";
import { Menu } from "./Menu";
import { COLUMN, PageHead } from "./PageHead";
import { RemoveDesk } from "./RemoveDesk";
import { RunsOn } from "./RunsOn";
import { Tile } from "./SetUp";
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

const ROW = "flex min-h-11 items-center gap-x-2.5 px-3 py-2";
const LIST = "m-0 list-none divide-y divide-surface-700 rounded-lg border border-surface-700 p-0";

/** What a row says: the desk's name, its status at the end, and what it is for under both. */
function Words({ title, about, end, children }: { title: string; about?: string; end?: ReactNode; children?: ReactNode }) {
  return (
    <span className="min-w-0 flex-1">
      <span className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span title={title} className="max-w-full min-w-0 truncate font-medium text-text-primary">
          {title}
        </span>
        {end}
      </span>
      {about && (
        <span title={about} className="block truncate max-sm:line-clamp-2 max-sm:whitespace-normal">
          {about}
        </span>
      )}
      {children}
    </span>
  );
}

function DeskLine({ d, r, all }: { d: Desk; r: DeskRow; all: ManageBody }) {
  const [ask, setAsk] = useState(false);
  const row = useRef<HTMLDivElement>(null);
  const inert = d.ro || !d.s.connected;
  const { paused, busy, refused } = pauseOf(d.s, r.id);
  // where its own page has no Pause: it is off, could not start, or waits for Retry
  const runs = !["off", "held", "stopped"].includes(r.state || "");
  return (
    <li data-desk={r.id}>
      <div ref={row} className={ROW}>
        <DeskIcon name={r.icon} className="text-text-secondary" />
        <Words title={r.title} about={all.about?.[r.id]} end={<RowState r={r} />} />
        <span className="flex flex-none gap-1.5">
          <Button small disabled={isShut(d.s, r.id)} aria-label={`Open the ${r.title}`} onClick={() => d.openDesk(r.id)}>
            Open
          </Button>
          <Menu
            label={`More for the ${r.title}`}
            disabled={d.ro}
            items={[
              ...(runs ? [{ label: paused ? "Resume desk" : "Pause desk", disabled: inert || busy, onPick: () => void d.setPaused(!paused, r.id) }] : []),
              {
                label: "Desk settings",
                onPick: () => {
                  d.openDesk(r.id);
                  d.dispatch({ type: "page", page: "about" });
                },
              },
              { label: "Remove desk…", stop: true, disabled: inert || !!d.s.busy[MANAGE], onPick: () => setAsk(true) },
            ]}
          />
        </span>
      </div>
      {refused && <Msg className="px-3 pb-2">{refused}</Msg>}
      {ask && (
        <RemoveDesk
          {...{ d, id: r.id, title: r.title, where: "here", holds: all.counts?.[r.id] }}
          cancel={() => {
            setAsk(false);
            row.current?.querySelector<HTMLElement>("[aria-haspopup]")?.focus();
          }}
          className="grid gap-2 px-3 pb-3"
        />
      )}
    </li>
  );
}

const StartsEmpty = ({ id }: { id?: string }) => <span id={id} className="mt-0.5 block text-xs text-status-warning">Starts empty. Bring the removed one back to keep its cards.</span>;

/** What adds a desk: `send` from the button `id`, and `button`, how each one looks meanwhile. */
function useAdd(d: Desk) {
  const [sent, setSent] = useState("");
  const sending = d.s.busy[MANAGE]?.action === "desk.add";
  return {
    button: (id: string) => ({
      pending: sending && sent === id ? ("sending" as const) : false,
      disabled: d.ro || !d.s.connected || (!!d.s.busy[MANAGE] && !(sending && sent === id)),
    }),
    send: async (id: string, params: { starters: string[]; forms?: object[] }) => {
      setSent(id);
      const runs = runsOn(d);
      const done = await d.changeDesks("desk.add", { ...params, ...runs });
      if (done) d.dispatch({ type: "added", runs, desk: MANAGE }); // the desk that was added may be shown by now
      return done;
    },
  };
}

/** The form for a desk of the maintainer's own: open with what was typed before, or by a press. */
type Own = "kept" | "pressed" | null;
interface AddProps {
  d: Desk;
  all: ManageBody;
  own: Own;
  setOwn: (own: Own) => void;
}

/** That form, with its buttons. `opener`: what opened it. */
function OwnDesk({ d, own, setOwn, add, opener }: Omit<AddProps, "all"> & { add: ReturnType<typeof useAdd>; opener: RefObject<HTMLButtonElement | null> }) {
  const phone = usePhone();
  useUnsent(true);
  const { busy: speaking } = useSpeech("new:purpose");
  const form = speaking ? null : formOf(d);
  const button = add.button("own");
  return (
    <div>
      <NewDesk d={d} focus={own === "pressed" && !phone} />
      <div className="flex gap-2 px-3 pb-3">
        <Button small main {...button} disabled={button.disabled || !form} onClick={async () => {
          if (form && (await add.send("own", { starters: [], forms: [form] }))) {
            clearForm(d);
            setOwn(null);
          }
        }}>
          Design the desk
        </Button>
        <Button
          small
          onClick={() => {
            // what was typed stays for the next time; the button is enabled first, so that it can take the focus
            flushSync(() => setOwn(null));
            opener.current?.focus();
          }}
        >
          Cancel
        </Button>
      </div>
    </div>
  );
}

/** Later: a starter that is not there, each in a row, and the maintainer's own. */
function Add({ d, all, own, setOwn }: AddProps) {
  const add = useAdd(d);
  const opener = useRef<HTMLButtonElement>(null);
  return (
    <div className="grid gap-3">
      {!own && arr(all.starters).length > 0 && <RunsOn d={d} more={RUNS} />}
      <ul className={LIST}>
        {arr(all.starters).map((x) => (
          <li key={x.id} data-starter={x.id} className={ROW}>
            <DeskIcon name={x.icon} className="text-text-secondary" />
            <Words title={x.title} about={x.about}>
              {arr(all.removed).some((r) => r.id === x.id) && <StartsEmpty />}
            </Words>
            <Button small aria-label={`Add the ${x.title}`} {...add.button(x.id)} onClick={() => void add.send(x.id, { starters: [x.id] })}>
              Add
            </Button>
          </li>
        ))}
        <li data-own>
          <div className={ROW}>
            <Sparkles size={14} aria-hidden className="flex-none text-text-secondary" />
            <Words title="Build your own" about="Say what it's for, and a designer drafts the desk with you." />
            <Button small ref={opener} aria-label="Add a desk of your own" aria-expanded={!!own} disabled={d.ro || !!own} onClick={() => setOwn("pressed")}>
              Add
            </Button>
          </div>
          {own && <OwnDesk {...{ d, own, setOwn, add, opener }} />}
        </li>
      </ul>
    </div>
  );
}

const RUNS = "Runs the orchestrators. Which agents do the work, a desk asks you in its setup.";

const DOTS: Record<string, string> = { Working: "bg-accent-500", "Needs you": "bg-status-warning" };

/** The choice on a new install: both starters are offered ticked. */
function FirstDesks({ d, all, own, setOwn }: AddProps) {
  const starters = arr(all.starters);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const on = (id: string) => picked[id] ?? true;
  const chosen = starters.filter((x) => on(x.id)).map((x) => x.id);
  useUnsent(Object.keys(picked).length > 0);
  const add = useAdd(d);
  const opener = useRef<HTMLButtonElement>(null);
  const start = add.button("start");
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <div role="group" aria-label="Desks to start with" className="grid gap-4 sm:grid-cols-2">
        {starters.map((x) => (
          <label
            key={x.id}
            data-starter={x.id}
            className={clsx(
              "grid min-w-0 cursor-pointer content-between gap-4 rounded-xl border p-5 has-focus-visible:outline-2 has-focus-visible:outline-accent-500 phone:p-4",
              on(x.id) ? "border-brand-500/70 bg-surface-850" : "border-surface-700 hover:bg-surface-850",
            )}
          >
            <span className="grid gap-3 phone:gap-2">
              <span className="flex items-center gap-3">
                <Tile icon={x.icon} />
                <span className="min-w-0 flex-1 truncate text-title font-semibold text-text-primary">{x.title}</span>
                <input
                  type="checkbox"
                  aria-label={x.title}
                  aria-describedby={`about-${x.id} empty-${x.id}`}
                  checked={on(x.id)}
                  disabled={d.ro}
                  onChange={(e) => setPicked({ ...picked, [x.id]: e.target.checked })}
                  className="size-[18px] flex-none self-start accent-brand-500 outline-none tap:size-5"
                />
              </span>
              <span id={`about-${x.id}`}>{x.about}</span>
              {arr(all.removed).some((r) => r.id === x.id) && <StartsEmpty id={`empty-${x.id}`} />}
            </span>
            {!!x.examples?.length && (
              <span className="grid gap-2 border-t border-surface-700 pt-3">
                <span className="text-xs">For example</span>
                {x.examples.map(([title, status]) => (
                  <span key={title} className="flex items-center gap-2.5 text-text-primary">
                    <span aria-hidden className={clsx("size-2 flex-none rounded-full", DOTS[status] || "bg-surface-600")} />
                    <span className="min-w-0 flex-1 truncate">{title}</span>
                    <span className={clsx("flex-none text-xs", status === "Needs you" ? "text-status-warning" : "text-text-secondary")}>{status}</span>
                  </span>
                ))}
              </span>
            )}
          </label>
        ))}
      </div>
      {!own && <RunsOn d={d} more={RUNS} />}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3 pt-2 phone:grid">
        <Button main {...start} disabled={start.disabled || !chosen.length} onClick={() => void add.send("start", { starters: chosen })}>
          {chosen.length > 1 ? `Start ${chosen.length} desks` : "Start the desk"}
        </Button>
        <button
          ref={opener}
          type="button"
          aria-expanded={!!own}
          disabled={d.ro || !!own}
          onClick={() => setOwn("pressed")}
          className="cursor-pointer rounded-sm underline decoration-surface-600 underline-offset-4 hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:min-h-11"
        >
          or design your own desk
        </button>
      </div>
      {own && <OwnDesk {...{ d, own, setOwn, add, opener }} />}
    </div>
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
  // here, since the first desk takes the choice's place while the form is on its way
  const [own, setOwn] = useState<Own>(["name", "purpose", "icon"].some((k) => typed(d, `new:${k}`)) ? "kept" : null);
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
        <div className={clsx(COLUMN, "space-y-6")}>
          <PageHead
            first={first}
            title={first ? "Choose your desks" : "Manage desks"}
            back={
              // one desk has no All
              desks?.total === 1
                ? { label: desks.rows[0].title, disabled: isShut(d.s, desks.rows[0].id), onClick: () => d.openDesk(desks.rows[0].id) }
                : desks?.total
                  ? { label: "All desks", onClick: () => d.openDesk(ALL) }
                  : undefined
            }
          >
            A desk handles one kind of job for you. It runs its own Sessions and brings you a card when it needs a decision.
            {first && " Add or remove desks any time."}
          </PageHead>
          {msg && (
            <div>
              <Msg className="wrap-anywhere">{msg}</Msg>
            </div>
          )}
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
          {!!desks?.total && all.every !== undefined && (
            <Section title="Notifications">
              <div className="flex items-center justify-between gap-4">
                <span>When they come, on every desk without a time of its own. Cards are on the page at once.</span>
                <Every d={d} desk={MANAGE} value={all.every} />
              </div>
            </Section>
          )}
          {first ? (
            <FirstDesks {...{ d, all, own, setOwn }} />
          ) : (
            <Section title="Add a desk">
              <Add {...{ d, all, own, setOwn }} />
            </Section>
          )}
          {arr(all.removed).length > 0 && <Removed d={d} all={all} />}
        </div>
      )}
    </main>
  );
}

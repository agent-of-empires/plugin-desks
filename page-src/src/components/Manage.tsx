// Manage desks: the choice on a new install, and later where one is added, removed or brought back.
import clsx from "clsx";
import { Sparkles } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { ALL, arr, isShut, MANAGE, pauseOf } from "../model";
import { clearForm, formOf, typed } from "../newDesk";
import { useSpeech } from "../speech";
import type { ManageBody, DeskRow } from "../types";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { useUnsent } from "../useUnsent";
import { Designs, NewDesk } from "./Designs";
import { Every } from "./Every";
import { Menu } from "./Menu";
import { COLUMN, PageHead } from "./PageHead";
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
        <div data-confirm className="grid gap-2 px-3 pb-3">
          <p className="m-0 max-w-prose">
            Remove the {r.title}? Its orchestrator session is archived. Its cards, instructions and history are kept, and you can bring
            it back here. {left(all.counts?.[r.id] || [0, 0])}
          </p>
          <div className="flex gap-2">
            <Button small main tone="stop" disabled={inert || !!d.s.busy[MANAGE]} onClick={() => void d.changeDesks("desk.remove", {}, r.id)}>
              Remove
            </Button>
            <Button
              small
              autoFocus
              onClick={() => {
                setAsk(false);
                row.current?.querySelector<HTMLElement>("[aria-haspopup]")?.focus();
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}

const OWN = "Say what it's for, and a designer drafts the desk with you.";

const StartsEmpty = () => <span className="mt-0.5 block text-xs text-status-warning">Starts empty. Bring the removed one back to keep its cards.</span>;

/** Later: a starter that is not there, each in a row, and the maintainer's own. */
function Add({ d, all, own, setOwn }: AddProps) {
  const [sent, setSent] = useState("");
  const add = useRef<HTMLButtonElement>(null);
  const phone = usePhone();
  useUnsent(!!own);
  const { busy: speaking } = useSpeech("new:purpose");
  const form = own && !speaking ? formOf(d) : null;
  const inert = d.ro || !d.s.connected;
  const sending = d.s.busy[MANAGE]?.action === "desk.add";
  const button = (id: string) => ({ pending: sending && sent === id ? ("sending" as const) : false, disabled: inert || (!!d.s.busy[MANAGE] && !(sending && sent === id)) });
  const send = (id: string, params: { starters: string[]; forms?: object[] }) => {
    setSent(id);
    return d.changeDesks("desk.add", params);
  };
  return (
    <ul className={LIST}>
      {arr(all.starters).map((x) => (
        <li key={x.id} data-starter={x.id} className={ROW}>
          <DeskIcon name={x.icon} className="text-text-secondary" />
          <Words title={x.title} about={x.about}>
            {arr(all.removed).some((r) => r.id === x.id) && <StartsEmpty />}
          </Words>
          <Button small aria-label={`Add the ${x.title}`} {...button(x.id)} onClick={() => void send(x.id, { starters: [x.id] })}>
            Add
          </Button>
        </li>
      ))}
      <li data-own>
        <div className={ROW}>
          <Sparkles size={14} aria-hidden className="flex-none text-text-secondary" />
          <Words title="Build your own" about={OWN} />
          <Button small ref={add} aria-label="Add a desk of your own" aria-expanded={!!own} disabled={d.ro || !!own} onClick={() => setOwn("pressed")}>
            Add
          </Button>
        </div>
        {own && (
          <>
            <NewDesk d={d} focus={own === "pressed" && !phone} />
            <div className="flex gap-2 px-3 pb-3">
              <Button small main {...button("own")} disabled={button("own").disabled || !form} onClick={async () => {
                if (form && (await send("own", { starters: [], forms: [form] }))) {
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
                  add.current?.focus();
                }}
              >
                Cancel
              </Button>
            </div>
          </>
        )}
      </li>
    </ul>
  );
}

/** The form for a desk of the maintainer's own: open with what was typed before, or by a press. */
type Own = "kept" | "pressed" | null;
interface AddProps {
  d: Desk;
  all: ManageBody;
  own: Own;
  setOwn: (own: Own) => void;
}

/** The choice on a new install: both starters are offered ticked. */
function FirstDesks({ d, all, own, setOwn }: AddProps) {
  const starters = arr(all.starters);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const on = (id: string) => picked[id] ?? true;
  const chosen = starters.filter((x) => on(x.id)).map((x) => x.id);
  useUnsent(!!own || Object.keys(picked).length > 0);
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
            {arr(all.removed).some((r) => r.id === x.id) && <StartsEmpty />}
          </span>
        </label>
      ))}
      <div data-own className={clsx(ADD, "p-0", own ? "border-brand-500/60 bg-surface-850" : "border-surface-700 hover:bg-surface-850")}>
        <label className="flex cursor-pointer items-start gap-3 px-3 py-2.5">
          <input type="checkbox" checked={!!own} disabled={d.ro} onChange={(e) => setOwn(e.target.checked ? "pressed" : null)} className={TICK} />
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-2 font-medium text-text-primary">
              <Sparkles size={14} aria-hidden className="flex-none text-text-secondary" />
              Build your own
            </span>
            <span className="mt-0.5 block">{OWN}</span>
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
          setOwn(null);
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
            {first && " Pick the ones you want. You can add and remove desks at any time."}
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
          <Section title={first ? "Desks to start with" : "Add a desk"}>
            {first ? <FirstDesks {...{ d, all, own, setOwn }} /> : <Add {...{ d, all, own, setOwn }} />}
          </Section>
          {arr(all.removed).length > 0 && <Removed d={d} all={all} />}
        </div>
      )}
    </main>
  );
}

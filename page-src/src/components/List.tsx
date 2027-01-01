// The left pane: what needs the maintainer in its frame, then the other items by group, with the rows of All.
import clsx from "clsx";
import { ChevronRight, House, MessageCircle } from "lucide-react";
import { useEffect, useState, type CSSProperties } from "react";
import { OmittedDoneMismatch } from "../store";
import { arr, asksOf, factOf, GROUPS, HOME, lastAnswerNote, linkOf, manyDesks, needText, noteOf, oneRepo, refOf, stageLabel, titleOf, type Entry } from "../model";
import type { Item, OmittedDone, Payload } from "../types";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { useScroll } from "../useScroll";
import { Labels } from "./Labels";
import { Calm, CardRow, JobRow, Need, Needs, type Job } from "./Needs";
import { SetUp } from "./SetUp";
import { HeadRow } from "./Status";
import { Note, ShortLink } from "./ui";

/** An item as a job: its status line, or its stage and note, or how its answer went. Since when is the line's, or that of its row on All. */
function jobOf(d: Desk, e: Entry, live: boolean, bare: boolean): Job {
  const { payload: p, progress, desk } = d.s;
  const it = e.item;
  const base = { key: e.key, title: titleOf(it), name: it.message && !it.num ? "" : nameOf(it, bare), live, left: e.group === "park", you: !!it.message };
  const said = lastAnswerNote(it);
  if (it.state === "answered") return { ...base, status: said || (it.holdMs ? "Sending" : "Sent") };
  const dropped = it.state === "dropped" && !/^dropped\b/i.test(it.result || "");
  if (e.group === "done") return { ...base, status: [dropped && "Dropped", it.result].filter(Boolean).join(" · "), at: it.closedAt };
  const yours = asksOf(it) || it.waits ? undefined : it.message;
  if (yours) return { ...base, status: yours.status, at: yours.at, said };
  const fact = factOf(it) ? it.line : undefined;
  const stage = typedStage(p, it);
  const at = fact ? fact.at : arr(progress[desk]?.rows).find((x) => x.key === e.key)?.at;
  return { ...base, status: [stage === GROUPS.find((g) => g.name === e.group)!.label ? "" : stage, byOf(d, it), fact?.text ?? noteOf(it)].filter(Boolean).join(" · "), at, said };
}

/** `bare`: its number alone, where every row is of one repository. */
const nameOf = (it: Item, bare: boolean) => (bare && it.num ? `#${it.num}` : refOf(it));

/** Its stage, unless its line says what the desk knows: that may be another by now. */
const typedStage = (p: Payload | null, it: Item) => (factOf(it) ? "" : stageLabel(p, it.stage));

/** Who opened it, unless that is the maintainer. */
const byOf = (d: Desk, it: Item) => (it.author && it.author.toLowerCase() !== (d.s.payload?.ctx?.maintainer || "").toLowerCase() ? it.author : "");

function Loose({ n, rows }: { n: number; rows: { repo: string; num: number; title: string }[] }) {
  return (
    <section aria-label="Open PRs on no item" data-loose className="mb-2 px-2">
      <h2 className="m-0 flex h-7 items-center gap-1.5 text-xs font-medium text-text-secondary">
        Open PRs on no item <span className="font-mono text-text-muted">{n}</span>
      </h2>
      <ul className="m-0 list-none p-0">
        {rows.map((x) => (
          <li key={`${x.repo}#${x.num}`} className="py-1.5">
            <span className="block truncate text-note text-text-primary">{x.title}</span>
            <ShortLink url={`https://github.com/${x.repo}/pull/${x.num}`} className="tap:min-h-11" />
          </li>
        ))}
      </ul>
      {n > rows.length && <p className="m-0 text-xs text-text-muted">+{n - rows.length} more</p>}
    </section>
  );
}

/** How long an omitted Done read waits before it asks again when the worker serves another payload's rows. */
const OMITTED_RETRY_MS = 250;

/** The done cards the worker had no room for: a click reads them from the worker and lists them; a click opens one. */
function MoreDone({ d, count }: { d: Desk; count: number }) {
  const [rows, setRows] = useState<OmittedDone[] | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [why, setWhy] = useState("");
  // every listed item and its group: a move between any groups can change which Done cards are omitted
  const omittedKeys = d.all.map((e) => `${e.group}:${e.key}`).join("\n");
  const { readOmittedDone, s } = d;
  const desk = s.desk;
  // the omitted rows' own revision covers result and close time changes while every listed key stays the same
  const omittedRev = s.payload?.omittedDoneRev || "";
  useEffect(() => {
    if (!open) return;
    let live = true;
    const go = async () => {
      setBusy(true);
      try {
        for (;;) {
          try {
            const got = await readOmittedDone(desk, omittedRev);
            if (!live) return;
            setRows(got);
            setWhy("");
            return;
          } catch (e) {
            if (!live) return;
            if (!(e instanceof OmittedDoneMismatch)) throw e;
            // the worker still serves another page's payload: keep loading and read again
            await new Promise((r) => setTimeout(r, OMITTED_RETRY_MS));
          }
        }
      } catch {
        if (!live) return;
        setRows(null);
        setWhy("Could not read them.");
      } finally {
        if (live) setBusy(false);
      }
    };
    void go();
    return () => {
      live = false;
    };
  }, [open, count, omittedKeys, omittedRev, desk, readOmittedDone]);
  const toggle = () => {
    if (open) {
      setOpen(false);
      return;
    }
    setBusy(true);
    setWhy("");
    setOpen(true);
  };
  const here = new Set(d.all.map((e) => e.key));
  const more = (rows || []).filter((r) => !here.has(r.key));
  return (
    <>
      <button
        type="button"
        aria-expanded={open}
        onClick={toggle}
        className="flex min-h-9 w-full cursor-pointer items-center gap-1 px-3 py-1 text-left text-xs text-text-secondary hover:text-text-primary focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11"
      >
        <ChevronRight size={13} aria-hidden className={clsx("transition-transform", open && "rotate-90")} />
        {open ? `Hide ${count} more` : `Show ${count} more`}
      </button>
      {open && (
        <ul aria-label="More done" className="m-0 list-none p-0">
          {more.map((r) => (
            <JobRow
              key={r.key}
              x={{ key: r.key, name: r.key, title: r.title || r.key, status: r.result, at: r.closedAt }}
              line="border-t border-surface-700 px-3 py-2"
              onClick={() => d.dispatch({ type: "link", link: `${d.s.desk}.${linkOf(r.key)}` })}
            />
          ))}
          {busy && <li className="px-3 py-1 text-xs text-text-muted">Loading…</li>}
          {!busy && !more.length && !why && <li className="px-3 py-1 text-xs text-text-muted">None left.</li>}
          {why && <li className="px-3 py-1 text-xs text-status-error-text">{why}</li>}
        </ul>
      )}
    </>
  );
}

function Items({ d }: { d: Desk }) {
  const { s, sel } = d;
  const phone = usePhone();
  const p = s.payload;
  if (!p) return <Note className="px-2 py-2">Loading…</Note>;
  const about = s.page === "about";
  const home = sel.key === HOME && !about;
  const { wide } = s;
  const need = d.all.filter((e) => e.group === "need");
  const cards = new Map(s.waiting.filter((c) => c.desk === s.desk).map((c) => [c.key, c]));
  const works = new Set(arr(p.sessions).filter((x) => x.live).map((x) => x.key));
  const bare = oneRepo(p);
  const today = s.progress[s.desk]?.done?.n;
  const omittedDone = p.omittedDone || 0;
  const hasSel = d.list.some((e) => e.key === sel.key);
  const firstKey = d.list[0]?.key;
  const row = (e: Entry) => ({
    "data-key": e.key,
    here: !phone && !about && e.key === sel.key,
    tabIndex: e.key === sel.key || (!home && !hasSel && e.key === firstKey) ? 0 : -1,
    onClick: () => d.dispatch({ type: "select", key: e.key, view: true }),
  });
  return (
    <>
      <HeadRow d={d} className="sticky top-0 z-10 mb-1 gap-1 bg-page" />
      {/* with one desk this is its overview; with more, All is, and this leads to the setup */}
      {!phone && (!manyDesks(s) || p.ctx?.setup) && (
        <button
          type="button"
          aria-current={home || undefined}
          data-key={HOME}
          tabIndex={0}
          onClick={() => d.dispatch({ type: "select", key: HOME, view: true })}
          className={clsx(
            "mb-2 flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11",
            home ? "bg-surface-800 text-text-bright shadow-[inset_2px_0_0_var(--color-session-active)]" : "text-text-primary hover:bg-surface-900",
          )}
        >
          <House size={14} aria-hidden className="flex-none text-text-secondary" />
          <span className="text-note font-medium">Home</span>
          <span className="min-w-0 flex-1 truncate text-right text-xs text-text-muted">
            {p.ctx?.setup ? "Set up" : need.length ? needText(need.length) : "All clear"}
          </span>
        </button>
      )}
      {!manyDesks(s) && <Labels d={d} className="mx-1 mb-3" />}
      {phone && p.ctx?.setup && <SetUp key={s.desk} d={d} className="mx-1 mb-3" />}
      {(need.length > 0 || !p.ctx?.setup) && (
        <div className="px-2 pb-3">
          <p className="m-0"><Need n={need.length} /></p>
          {!need.length && <Calm d={d} />}
        </div>
      )}
      {need.length > 0 && (
        <Needs className="mx-1 mb-4">
          {need.map((e) => {
            const it = e.item;
            const card = cards.get(e.key);
            const from = [typedStage(p, it), byOf(d, it)].filter(Boolean).join(" · ");
            return (
              <CardRow
                key={e.key}
                {...row(e)}
                c={{ desk: s.desk, key: e.key, title: it.title, at: card?.at, ask: (factOf(it) && noteOf(it)) || card?.ask || noteOf(it) }}
                num={it.message && !it.num ? <MessageCircle size={14} role="img" aria-label="Your message" data-you /> : nameOf(it, bare)}
                due={it.due}
                from={from && <span className="max-w-[45%] flex-none truncate">{from}</span>}
                tip={!phone}
              />
            );
          })}
        </Needs>
      )}
      <div className={wide ? undefined : "mx-1 mb-3 divide-y divide-surface-700 overflow-hidden rounded-xl border border-surface-700 bg-surface-900 empty:hidden"}>
        {GROUPS.map(({ name, label }) => {
          const n = d.all.filter((e) => e.group === name).length;
          // the worker may have no room for the ended ones, but still counts today's and says how many it left out
          if (name === "need" || (!n && !(name === "done" && (today || omittedDone)))) return null;
          const folded = !!s.folded[name];
          return (
            <section key={name} id={`s-${name}`} aria-label={label} className={wide ? "mb-2" : undefined}>
              <h2 className="m-0">
                <button
                  type="button"
                  aria-expanded={!folded}
                  onClick={() => d.setFold(name, !folded)}
                  className={clsx(
                    "flex w-full cursor-pointer items-center gap-1 text-xs font-medium text-text-secondary hover:text-text-primary focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:h-11",
                    wide ? "h-7 rounded-md px-1" : "h-9 px-2.5",
                  )}
                >
                  <ChevronRight size={13} aria-hidden className={clsx("transition-transform", !folded && "rotate-90")} />
                  {label}
                  {n > 0 && <span className="ml-0.5 font-mono text-text-muted">{n}</span>}
                  {name === "done" && !!today && <span className="font-normal text-text-muted">· {today} today</span>}
                </button>
              </h2>
              {!folded && (
                <ul className="m-0 list-none p-0">
                  {d.list.filter((e) => e.group === name).map((e) => (
                    <JobRow key={e.key} {...row(e)} x={jobOf(d, e, works.has(e.key), bare)} due={e.item.due} old={e.item.line?.of === "waits" && e.item.waits?.old} line={wide ? "rounded-lg px-2 py-1.5" : "border-t border-surface-700 px-3 py-2"} />
                  ))}
                </ul>
              )}
              {!folded && name === "done" && omittedDone > 0 && <MoreDone key={s.desk} d={d} count={omittedDone} />}
            </section>
          );
        })}
      </div>
      {p.ctx?.loose && <Loose {...p.ctx.loose} />}
    </>
  );
}

export function ListPane({ d, className, style }: { d: Desk; className?: string; style?: CSSProperties }) {
  const ref = useScroll<HTMLElement>(`${d.s.desk}:list`);
  return (
    <nav ref={ref} aria-label="Cards" style={style} className={clsx("scroll-box scroll-end min-h-0 px-1 pb-2", className)}>
      <Items d={d} />
    </nav>
  );
}

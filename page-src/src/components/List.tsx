// The left pane: the items by group, one compact row each; on a phone In progress is split by stage. The
// selected row is a soft filled pill, as in aoe's sidebar.
import clsx from "clsx";
import { ChevronRight, House, PanelLeftClose, PanelTopClose } from "lucide-react";
import type { CSSProperties } from "react";
import { toggleList } from "../listLayout";
import { age, arr, GROUPS, HOME, homeOf, lastAnswerNote, manyDesks, noteOf, oneRepo, refOf, stageLabel, subgroups, titleOf, when, type Entry } from "../model";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { useScroll } from "../useScroll";
import { Labels } from "./Labels";
import { SetUp } from "./SetUp";
import { DeskHead } from "./Status";
import { DoneToday, DueChip, Note, ShortLink } from "./ui";

/** The row's chip: Sending while an answer is held, Sent for one the orchestrator has not read, and Dropped. */
function StateChip({ e }: { e: Entry }) {
  const st = e.item.state || "open";
  if (st !== "answered" && st !== "dropped") return null;
  return (
    <span
      data-chip={st}
      className={clsx(
        "inline-flex h-[18px] flex-none items-center rounded-full border px-1.5 font-mono text-2xs leading-none",
        st === "answered" ? "border-status-warning/45 text-status-warning" : "border-surface-600 text-text-muted",
      )}
    >
      {st === "answered" ? (e.item.holdMs ? "Sending" : "Sent") : "Dropped"}
    </span>
  );
}

// the row last scrolled into view: each selection scrolls its row in once, then the list is the user's
let scrolled = "";

/** `at`: since when it waits for the maintainer. `live`: whether a session of it works, for a row in progress beside
 *  the card, which has its stage on the right. `bare`: its number alone, where every row is of one repository. */
function Row({ d, e, sel, tab, at, live, bare }: { d: Desk; e: Entry; sel: boolean; tab: boolean; at?: string; live?: boolean; bare?: boolean }) {
  const phone = usePhone();
  const it = e.item;
  const way = live !== undefined;
  const me = (d.s.payload?.ctx?.maintainer || "").toLowerCase();
  const by = it.author && it.author.toLowerCase() !== me ? it.author : "";
  const stage = stageLabel(d.s.payload, it.stage);
  // an ended row says how it ended, when the desk wrote no note
  const note = noteOf(it) || (e.group === "done" ? it.result || "" : "");
  const said = lastAnswerNote(it);
  return (
    <li>
      <button
        type="button"
        ref={(el) => {
          if (sel && el && scrolled !== e.key) {
            scrolled = e.key;
            el.scrollIntoView?.({ block: "nearest" });
          }
        }}
        aria-current={sel || undefined}
        data-key={e.key}
        tabIndex={tab ? 0 : -1}
        onClick={() => d.dispatch({ type: "select", key: e.key, view: true })}
        className={clsx(
          "block w-full cursor-pointer rounded-lg px-2 py-1.5 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11 tap:py-2.5",
          sel ? "bg-surface-800 text-text-bright shadow-[inset_2px_0_0_var(--color-session-active)]" : "text-text-primary hover:bg-surface-900",
        )}
      >
        <span className="flex items-center gap-2">
          {way && (
            <span
              data-live={live}
              title={live ? "Its session works" : "No session works on it now"}
              className={clsx("size-2 flex-none rounded-full", live ? "bg-status-running" : "bg-surface-600")}
            >
              {live && <span className="sr-only">Its session works: </span>}
            </span>
          )}
          <b
            data-ref
            className={clsx(
              "max-w-[7rem] flex-none truncate font-mono text-xs font-medium tabular-nums",
              sel ? "text-text-primary" : "text-text-secondary",
            )}
          >
            {bare && it.num ? `#${it.num}` : refOf(it)}
          </b>
          <span title={phone ? undefined : titleOf(it)} className="min-w-0 flex-1 truncate text-note">{titleOf(it)}</span>
          <StateChip e={e} />
          {at && <span title="How long it waits" className="flex-none text-xs text-text-muted tabular-nums">{age(at)}</span>}
          {way && stage && it.state !== "answered" && <span data-stage className="max-w-[35%] flex-none truncate text-xs text-text-secondary">{stage}</span>}
          {it.due && <DueChip at={it.due.at} late={it.due.late} />}
        </span>
        <span className={clsx("mt-0.5 block truncate text-xs", sel || !phone ? "text-text-secondary" : "text-text-muted", way && "pl-4")}>
          {!way && stage && <span data-stage>{stage}</span>}
          {by && (
            <>
              {!way && stage && " · "}
              <span data-author>{by}</span>
            </>
          )}
          {said && (
            <>
              {((!way && stage) || by) && " · "}
              <span data-last-answer title={it.lastAnswer?.at ? when(it.lastAnswer.at) : undefined}>{said}</span>
            </>
          )}
          {note && (
            <>
              {((!way && stage) || by || said) && " · "}
              <span data-row-note className={clsx(!it.asks && it.waits?.old && "text-status-warning")}>{note}</span>
            </>
          )}
        </span>
      </button>
    </li>
  );
}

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

function Items({ d }: { d: Desk }) {
  const { s, sel } = d;
  const phone = usePhone();
  const p = s.payload;
  if (!p) return <Note className="px-2 py-2">Loading…</Note>;
  const about = s.page === "about";
  const home = sel.key === HOME && !about;
  const h = homeOf(p);
  const subs = subgroups(p);
  const waits = new Map(s.waiting.filter((c) => c.desk === s.desk).map((c) => [c.key, c.at]));
  const works = new Set(arr(p.sessions).filter((x) => x.live).map((x) => x.key));
  const bare = !phone && oneRepo(p);
  const done = s.progress[s.desk]?.done;
  const hasSel = d.list.some((e) => e.key === sel.key);
  const firstKey = d.list[0]?.key;
  return (
    <>
      <div className="@container sticky top-0 z-10 mb-1 bg-page">
        <div className="flex items-center gap-1 @max-[30rem]:has-data-under:flex-wrap">
          <DeskHead d={d} />
          {!phone && (
            <button
              type="button"
              data-list-hide
              aria-label="Hide the card list"
              aria-keyshortcuts="["
              title="Hide the card list ( [ )"
              onClick={() => toggleList(d)}
              className="ml-auto grid size-7 flex-none cursor-pointer place-items-center rounded-md text-text-muted hover:bg-surface-900 hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500"
            >
              <PanelLeftClose size={14} aria-hidden className="stack:hidden" />
              <PanelTopClose size={14} aria-hidden className="hidden stack:block" />
            </button>
          )}
        </div>
      </div>
      {/* with one desk this is its overview; with more, All is */}
      {!phone && !manyDesks(s) && (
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
            {p.ctx?.setup ? "Set up" : h.need.length ? h.title : "All clear"}
          </span>
        </button>
      )}
      {!manyDesks(s) && <Labels d={d} className="mx-1 mb-3" />}
      {phone && p.ctx?.setup && <SetUp d={d} className="mx-1 mb-3" />}
      {GROUPS.map(({ name, label }) => {
        const n = d.all.filter((e) => e.group === name).length;
        const today = !phone && name === "wait" && done ? <DoneToday key={name} done={done} className="px-2 pt-1.5" /> : null;
        // what was done today stays when the last work ends
        if (!n && (name !== "need" || p.ctx?.setup)) return today;
        const folded = !!s.folded[name];
        const rows = d.list.filter((e) => e.group === name);
        const list = (l: Entry[]) => (
          <ul className="m-0 list-none space-y-px p-0">
            {l.map((e) => (
              <Row
                key={e.key}
                d={d}
                e={e}
                sel={!phone && !about && e.key === sel.key}
                tab={e.key === sel.key || (!home && !hasSel && e.key === firstKey)}
                at={!phone && name === "need" ? waits.get(e.key) : undefined}
                live={!phone && name === "wait" ? works.has(e.key) : undefined}
                bare={bare}
              />
            ))}
          </ul>
        );
        return (
          <section key={name} id={`s-${name}`} aria-label={label} className="mb-2">
            <h2 className="m-0">
              <button
                type="button"
                aria-expanded={!folded}
                onClick={() => d.setFold(name, !folded)}
                className="flex h-7 w-full cursor-pointer items-center gap-1 rounded-md px-1 text-xs font-medium text-text-secondary hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 tap:h-11"
              >
                <ChevronRight size={13} aria-hidden className={clsx("transition-transform", !folded && "rotate-90")} />
                {label}
                <span className="ml-0.5 font-mono text-text-muted">{n}</span>
              </button>
            </h2>
            {!folded &&
              (!rows.length ? (
                <Note className="px-2 pb-1 text-xs">Nothing needs you.</Note>
              ) : phone && name === "wait" ? (
                subs.map((sg) => {
                  const l = rows.filter((e) => e.sub === sg.id);
                  if (!l.length) return null;
                  // rows of no stage go unheaded
                  if (!sg.label) return <div key={sg.id || "-"} data-sub="">{list(l)}</div>;
                  return (
                    <div key={sg.id} data-sub={sg.id} role="group" aria-label={sg.label} className="mb-1">
                      <h3 className="m-0 px-2 pt-1 pb-0.5 text-2xs font-medium text-text-muted">
                        {sg.label} <span className="font-mono">{l.length}</span>
                      </h3>
                      {list(l)}
                    </div>
                  );
                })
              ) : (
                list(rows)
              ))}
            {!folded && today}
            {!folded && name === "done" && (p.omitted || 0) > 0 && (
              <p data-omitted className="m-0 px-2 pt-1 text-xs text-text-muted">
                showing the latest {n}
              </p>
            )}
          </section>
        );
      })}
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

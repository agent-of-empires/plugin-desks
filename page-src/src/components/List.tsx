// The left pane: the New work box (when the desk takes new work), then the items by group, one
// compact row each; In progress is split by stage, set aside last. The selected row is a soft
// filled pill, as in aoe's sidebar.
import clsx from "clsx";
import { ChevronRight, House, LoaderCircle } from "lucide-react";
import { useState } from "react";
import { arr, GROUPS, HOME, homeOf, msgOf, refOf, stageLabel, subgroups, titleOf, type Entry } from "../model";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { SetUp } from "./SetUp";
import { Button, Msg, Note } from "./ui";

type ChipTone = "warn" | "err" | "quiet" | "plain";

/** The state chip: the desk's own word for it when it sends one; else Queued, Working, Failed,
 *  and Done and Dropped quietly. */
function chipOf(e: Entry): { label: string; tone: ChipTone; spin?: boolean } | null {
  if (e.item.chip?.label) return e.item.chip;
  const st = e.item.state || "open";
  if (st === "decided") return { label: "Queued", tone: "warn" };
  if (st === "working") return { label: "Working", tone: "warn", spin: true };
  if (st === "failed") return { label: "Failed", tone: "err" };
  if (st === "done") return { label: "Done", tone: "quiet" };
  if (st === "dropped") return { label: "Dropped", tone: "quiet" };
  return null;
}

const TONE: Record<ChipTone, string> = {
  warn: "border-status-warning/45 text-status-warning",
  err: "border-status-error/45 text-status-error-text",
  quiet: "border-surface-600 text-text-muted",
  plain: "border-surface-600 text-text-secondary",
};

function StateChip({ e }: { e: Entry }) {
  const chip = chipOf(e);
  if (!chip) return null;
  return (
    <span
      data-chip={e.item.state || "open"}
      data-chip-tone={chip.tone}
      className={clsx(
        "inline-flex h-[18px] flex-none items-center gap-1 rounded-full border px-1.5 font-mono text-[11px] leading-none",
        TONE[chip.tone],
      )}
    >
      {chip.spin && <LoaderCircle size={10} className="animate-spin motion-reduce:animate-none" aria-hidden />}
      {chip.label}
    </span>
  );
}

// the row last scrolled into view: each selection scrolls its row in once, then the list is the user's
let scrolled = "";

function Row({ d, e, sel }: { d: Desk; e: Entry; sel: boolean }) {
  const it = e.item;
  const me = (d.s.payload?.ctx?.maintainer || "").toLowerCase();
  const by = it.author && it.author.toLowerCase() !== me ? it.author : "";
  const stage = stageLabel(d.s.payload, it.stage);
  // an ended row says how it ended, when the desk wrote no note
  const note = it.note || (e.group === "done" ? it.status?.text || it.result || "" : "");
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
        onClick={() => d.dispatch({ type: "select", key: e.key, view: true })}
        className={clsx(
          "block w-full cursor-pointer rounded-lg px-2 py-1.5 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11 tap:py-2.5",
          sel ? "bg-surface-800 text-text-bright shadow-[inset_2px_0_0_var(--color-session-active)]" : "text-text-primary hover:bg-surface-900",
        )}
      >
        <span className="flex items-center gap-2">
          <b
            data-ref
            className={clsx(
              "max-w-[7rem] flex-none truncate font-mono text-xs font-medium tabular-nums",
              sel ? "text-text-primary" : "text-text-secondary",
            )}
          >
            {refOf(it)}
          </b>
          <span className="min-w-0 flex-1 truncate text-[13px]">{titleOf(it)}</span>
          {it.badge && (
            <span data-badge title={`New: ${it.badge}`} className="size-1.5 flex-none rounded-full bg-accent-500">
              <span className="sr-only">New: {it.badge}</span>
            </span>
          )}
          <StateChip e={e} />
        </span>
        <span className={clsx("mt-0.5 block truncate text-xs", sel ? "text-text-secondary" : "text-text-muted")}>
          {stage && <span data-stage>{stage}</span>}
          {by && (
            <>
              {stage && " · "}
              <span data-author>{by}</span>
            </>
          )}
          {note && (
            <>
              {(stage || by) && " · "}
              <span data-row-note>{note}</span>
            </>
          )}
        </span>
      </button>
    </li>
  );
}

/** New work: one text the worker makes an item of, at the desk's first stage. */
export function IntakeBox({ d, className }: { d: Desk; className?: string }) {
  const p = d.s.payload;
  const schema = p?.desk?.intake;
  const [text, setText] = useState("");
  // the keys there were when the text went: a new one means the worker took it
  const [sent, setSent] = useState<string[] | null>(null);
  const keys = arr(p?.items).map((x) => x.key);
  if (sent && keys.some((k) => !sent.includes(k))) {
    setSent(null);
    setText("");
  }
  if (!schema) return null;
  const busy = !!d.s.busy.intake;
  const msg = msgOf(d.s, "intake");
  const off = d.ro || !d.s.connected || !!p?.ctx?.setup;
  const add = async () => {
    const before = keys;
    if (await d.intake(text.trim())) setSent(before);
  };
  return (
    <section aria-label={schema.label} data-intake className={clsx("mb-3 rounded-lg border border-surface-700 bg-surface-900 p-2", className)}>
      <label className="mb-1 block px-0.5 text-xs font-medium text-text-secondary" htmlFor="desk-intake">
        {schema.label}
      </label>
      <textarea
        id="desk-intake"
        value={text}
        rows={2}
        disabled={off}
        placeholder={schema.placeholder}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
            e.preventDefault();
            e.stopPropagation();
            void add();
          }
        }}
        className="block max-h-40 min-h-14 w-full resize-y rounded-md border border-surface-700 bg-surface-850 px-2.5 py-1.5 text-[13px] text-text-primary placeholder:text-text-dim focus-visible:outline-2 focus-visible:outline-accent-500 tap:text-base"
      />
      <div className="mt-1.5 flex items-center gap-2">
        <p className="m-0 min-w-0 flex-1 text-xs text-text-secondary" role="status" data-intake-msg>
          {msg && !/^Could not/.test(msg) ? msg : ""}
        </p>
        <Button small main disabled={off || !text.trim()} pending={busy ? "sending" : false} onClick={() => void add()}>
          Add
        </Button>
      </div>
      {/^Could not/.test(msg) && <Msg className="mt-1 text-xs">{msg}</Msg>}
    </section>
  );
}

function Items({ d }: { d: Desk }) {
  const { s, sel } = d;
  const phone = usePhone();
  const p = s.payload;
  if (!p) return <Note className="px-2 py-2">Loading…</Note>;
  const home = sel.key === HOME;
  const h = homeOf(p);
  const subs = subgroups(p);
  return (
    <>
      {!phone && (
        <button
          type="button"
          aria-current={home || undefined}
          data-key={HOME}
          onClick={() => d.dispatch({ type: "select", key: HOME, view: true })}
          className={clsx(
            "mb-2 flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11",
            home ? "bg-surface-800 text-text-bright shadow-[inset_2px_0_0_var(--color-session-active)]" : "text-text-primary hover:bg-surface-900",
          )}
        >
          <House size={14} aria-hidden className="flex-none text-text-secondary" />
          <span className="text-[13px] font-medium">Overview</span>
          <span className="min-w-0 flex-1 truncate text-right text-xs text-text-muted">
            {p.ctx?.setup ? "Set up" : h.need.length ? h.title : "All clear"}
          </span>
        </button>
      )}
      {phone && p.ctx?.setup && <SetUp d={d} className="mx-1 mb-3" />}
      {GROUPS.map(({ name, label }) => {
        const n = d.all.filter((e) => e.group === name).length;
        if (!n && (name !== "need" || p.ctx?.setup)) return null;
        const folded = !!s.folded[name];
        const rows = d.list.filter((e) => e.group === name);
        const list = (l: Entry[]) => (
          <ul className="m-0 list-none space-y-px p-0">
            {l.map((e) => (
              <Row key={e.key} d={d} e={e} sel={e.key === sel.key} />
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
              ) : name === "wait" ? (
                subs.map((sg) => {
                  const l = rows.filter((e) => e.sub === sg.id);
                  if (!l.length) return null;
                  // rows of no stage (a desk that has one stage, sessions at work) go unheaded
                  if (!sg.label) return <div key={sg.id || "-"} data-sub="">{list(l)}</div>;
                  return (
                    <div key={sg.id} data-sub={sg.id} role="group" aria-label={sg.label} className="mb-1">
                      <h3 className="m-0 px-2 pt-1 pb-0.5 text-[11px] font-medium text-text-muted">
                        {sg.label} <span className="font-mono">{l.length}</span>
                      </h3>
                      {list(l)}
                    </div>
                  );
                })
              ) : (
                list(rows)
              ))}
            {!folded && name === "done" && (p.omitted || 0) > 0 && (
              <p data-omitted className="m-0 px-2 pt-1 text-xs text-text-muted">
                showing the latest {n}
              </p>
            )}
          </section>
        );
      })}
    </>
  );
}

export function ListPane({ d, className }: { d: Desk; className?: string }) {
  return (
    <nav aria-label="Cards" className={clsx("scroll-box min-h-0 px-1 pb-2", className)}>
      <IntakeBox d={d} />
      <Items d={d} />
    </nav>
  );
}

// The left pane: the cards by group, one compact row each. It sits on the
// canvas like aoe's sidebar; the selected row is a soft filled pill.
import clsx from "clsx";
import { ChevronRight, House, LoaderCircle } from "lucide-react";
import {
  clock,
  GROUPS,
  HOME,
  homeOf,
  multiRepo,
  renewing,
  repoName,
  sectionOf,
  titleOf,
  waitReason,
  when,
  type Entry,
} from "../model";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { SetUp } from "./SetUp";
import { Note } from "./ui";

const KIND: Record<string, string> = {
  pr: "PR",
  merge: "Merge",
  issue: "Issue",
  stale: "Stale",
  ci: "CI",
};

const DONE: Record<string, string> = {
  approve: "approved",
  approve_over: "approved",
  approve_queue: "approved, queued",
  merge_admin: "admin merged",
  request_changes: "changes asked",
  comment: "commented",
  post_decline: "declined",
  dismiss_stale: "dismissed",
  merge: "merged",
  ci_approve: "CI approved",
  issue_reply: "replied",
  issue_ready: "replied",
  issue_close: "closed",
  stale_nudge: "nudged",
  stale_close: "closed",
};
const WAIT: Record<string, string> = { author: "waiting on author", ci: "waiting on CI", review: "waiting on reviewers", other: "waiting" };

type ChipTone = "warn" | "err" | "quiet" | "plain";

/** The one thing to know about a row, in a word or two. */
function chipOf(e: Entry): { label: string; tone: ChipTone; spin?: boolean } {
  if (e.skip) return { label: "not looked at", tone: "quiet" };
  if (e.run) return { label: "reviewing", tone: "warn", spin: true };
  const c = e.card!;
  const st = c.state || "open";
  if (st === "done") return { label: DONE[c.decision?.action || ""] || "decided", tone: "quiet" };
  if (st === "set_aside") return { label: "set aside", tone: "quiet" };
  if (st === "closed")
    return c.closed?.revive === "asked" ? { label: "bringing back", tone: "warn", spin: true } : { label: "session closed", tone: "quiet" };
  if (st === "decided") return { label: "queued", tone: "warn" };
  if (st === "working") return { label: "working", tone: "warn", spin: true };
  if (st === "with_reviewer") return { label: "with reviewer", tone: "warn", spin: true };
  if (sectionOf(c) === "set_aside") return { label: "hidden", tone: "quiet" };
  if (renewing(c)) return { label: "new review", tone: "warn", spin: c.again?.state === "running" };
  if (c.sessionClosed) return { label: "session closed", tone: c.headMoved ? "warn" : "err" };
  if (c.headMoved) return { label: "new commits", tone: "warn" };
  if (st === "failed") return { label: c.noDraft ? "no draft" : "post failed", tone: "err" };
  if (sectionOf(c) === "waiting") return { label: WAIT[waitReason(c)] || "waiting", tone: "plain" };
  if (c.back) return { label: c.back.kind, tone: "warn" };
  return { label: KIND[c.kind || "pr"] || "PR", tone: "plain" };
}

const TONE: Record<ChipTone, string> = {
  warn: "border-status-warning/45 text-status-warning",
  err: "border-status-error/45 text-status-error-text",
  quiet: "border-surface-600 text-text-muted",
  plain: "border-surface-600 text-text-secondary",
};

function KindChip({ e }: { e: Entry }) {
  const chip = chipOf(e);
  return (
    <span
      data-chip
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

function rowText(e: Entry, multi: boolean, me?: string | null) {
  const r = (repo?: string) => (multi && repo ? repoName(repo) : "");
  // whose item it is, unless it is the maintainer's own
  const by = (login?: string) => (login && login.toLowerCase() !== (me || "").toLowerCase() ? login : "");
  if (e.skip)
    return {
      repo: r(e.skip.repo),
      num: `#${e.skip.num}`,
      title: e.skip.kind === "issue" ? "Issue not looked at" : "Pull request not looked at",
      by: "",
      note: e.skip.reason || "",
    };
  if (e.run)
    return {
      repo: r(e.run.repo),
      num: e.run.num ? `#${e.run.num}` : "",
      title: e.run.title,
      by: by(e.run.author),
      note: `${e.run.since ? `Started ${clock(e.run.since)}. ` : ""}No card yet.`,
    };
  const c = e.card!;
  const st = c.state || "open";
  const dec = c.decision;
  const note =
    st === "done"
      ? c.result || (c.doneAt ? "Decided " + when(c.doneAt) : "")
      : st === "with_reviewer"
        ? `${dec?.reason ? "Your note" : "Sent back"}${dec?.at ? `, sent ${clock(dec.at)}` : ""}.`
        : st === "closed"
          ? "Its review session closed."
          : "";
  return {
    repo: r(c.repo),
    num: c.kind === "ci" ? "CI" : `#${c.num}`,
    title: titleOf(c),
    by: c.kind === "ci" ? "" : by(c.author),
    note: note || c.note || "",
  };
}

// the row last scrolled into view: each selection scrolls its row in once, then the list is the user's
let scrolled = "";

function Row({
  d,
  e,
  sel,
  multi,
}: {
  d: Desk;
  e: Entry;
  sel: boolean;
  multi: boolean;
}) {
  const t = rowText(e, multi, d.s.payload?.ctx?.maintainer);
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
          sel
            ? "bg-surface-800 text-text-bright shadow-[inset_2px_0_0_var(--color-session-active)]"
            : "text-text-primary hover:bg-surface-900",
        )}
      >
        <span className="flex items-center gap-2">
          <b
            className={clsx(
              "w-11 flex-none font-mono text-xs font-medium tabular-nums",
              sel ? "text-text-primary" : "text-text-secondary",
            )}
          >
            {t.num}
          </b>
          {t.repo && (
            <span className="max-w-[6rem] flex-none truncate rounded bg-surface-800 px-1 font-mono text-[11px] text-text-secondary">
              {t.repo}
            </span>
          )}
          <span className="min-w-0 flex-1 truncate text-[13px]">{t.title}</span>
          <KindChip e={e} />
        </span>
        {(t.by || t.note) && (
          <span
            className={clsx(
              "mt-0.5 block truncate pl-[3.25rem] text-xs",
              sel ? "text-text-secondary" : "text-text-muted",
            )}
          >
            {t.by && <span data-author>{t.by}</span>}
            {t.by && t.note && " · "}
            {t.note}
          </span>
        )}
      </button>
    </li>
  );
}

function Cards({ d }: { d: Desk }) {
  const { s, sel } = d;
  const phone = usePhone();
  const p = s.payload;
  if (!p) return <Note className="px-2 py-2">Loading…</Note>;
  const home = sel.key === HOME;
  const h = homeOf(p);
  return (
    <>
      {phone ? null : (
        <button
          type="button"
          aria-current={home || undefined}
          data-key={HOME}
          onClick={() => d.dispatch({ type: "select", key: HOME, view: true })}
          className={clsx(
            "mb-2 flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:min-h-11",
            home
              ? "bg-surface-800 text-text-bright shadow-[inset_2px_0_0_var(--color-session-active)]"
              : "text-text-primary hover:bg-surface-900",
          )}
        >
          <House
            size={14}
            aria-hidden
            className="w-11 flex-none text-text-secondary"
          />
          <span className="text-[13px] font-medium">Home</span>
          <span className="min-w-0 flex-1 truncate text-right text-xs text-text-muted">
            {p.ctx?.setup ? "Set up" : h.need.length ? h.title : "All clear"}
          </span>
        </button>
      )}
      {phone && p.ctx?.setup && <SetUp d={d} className="mx-1 mb-3" />}
      {GROUPS.map(({ name, label }) => {
        const all = d.all.filter((e) => e.group === name);
        const n = all.length;
        if (!n && (name !== "need" || p.ctx?.setup)) return null;
        const folded = !!s.folded[name];
        const rows = d.list.filter((e) => e.group === name);
        return (
          <section
            key={name}
            id={`s-${name}`}
            aria-label={label}
            className="mb-2"
          >
            <h2 className="m-0">
              <button
                type="button"
                aria-expanded={!folded}
                onClick={() => d.setFold(name, !folded)}
                className="flex h-7 w-full cursor-pointer items-center gap-1 rounded-md px-1 text-xs font-medium text-text-secondary hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 tap:h-11"
              >
                <ChevronRight
                  size={13}
                  aria-hidden
                  className={clsx(
                    "transition-transform",
                    !folded && "rotate-90",
                  )}
                />
                {label}
                <span className="ml-0.5 font-mono text-text-muted">{n}</span>
              </button>
            </h2>
            {!folded &&
              (rows.length ? (
                <ul className="m-0 list-none space-y-px p-0">
                  {rows.map((e) => (
                    <Row
                      key={e.key}
                      d={d}
                      e={e}
                      sel={e.key === sel.key}
                      multi={multiRepo(p)}
                    />
                  ))}
                </ul>
              ) : (
                <Note className="px-2 pb-1 text-xs">
                  Nothing needs you.
                </Note>
              ))}
            {/* older Done cards were left out to fit the page: say so quietly, under the list */}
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
    <nav
      aria-label="Cards"
      className={clsx("scroll-box min-h-0 px-1 pb-2", className)}
    >
      <Cards d={d} />
    </nav>
  );
}

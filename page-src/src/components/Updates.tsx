// What the orchestrator reported on the item, oldest first: the maintainer talks to it in its own session, or asks
// about the card from the page, and each question shows with its answer. Messages typed on the page before it had
// no box still show.
import clsx from "clsx";
import { updatesOf, when } from "../model";
import type { FeedEntry, Item } from "../types";
import type { Desk } from "../useDesk";
import { SentFiles } from "./Attach";
import { Markdown } from "./Markdown";
import { Chip, Fold } from "./ui";
import { Words } from "./Words";

const SHOWN = 3;

function Line({ d, e, waits, open }: { d: Desk; e: FeedEntry; waits?: boolean; open?: boolean }) {
  const you = e.by === "you";
  return (
    <li data-feed={e.by} data-ask={e.ask || undefined} data-re={e.re || undefined} className={clsx("min-w-0 text-note", e.re && "ml-3")}>
      <p className="m-0 flex flex-wrap items-center gap-x-1.5 text-xs">
        <span className="font-medium text-text-primary">{e.ask ? "You asked" : you ? "You" : e.re ? "Orchestrator, answering" : "Orchestrator"}</span>
        <time dateTime={e.at} className="text-text-muted tabular-nums">
          {when(e.at)}
        </time>
        {e.card ? (
          <span data-about={e.card}>
            <Chip className="mr-0">About card {e.card}</Chip>
          </span>
        ) : null}
      </p>
      <div className={clsx("mt-0.5 min-w-0 text-text-primary select-text [overflow-wrap:anywhere]", you && "border-l-2 border-accent-500/60 pl-2")}>
        {you ? (
          <Words d={d} more={e.more} what={e.ask ? "your question" : "your words"}>
            {e.text}
          </Words>
        ) : (
          <Markdown text={e.text} />
        )}
        <SentFiles key={e.files?.[0]?.id} d={d} files={e.files} />
      </div>
      {waits && (
        <p data-waits className="m-0 mt-1 ml-3 text-xs text-text-secondary">
          Waiting for the orchestrator&apos;s answer.{open ? " The card stays open." : ""}
        </p>
      )}
    </li>
  );
}

/** The last few lines; the rest under a fold. `whole`: all of them, where they are what there is to read. */
export function Updates({ d, c, whole }: { d: Desk; c: Item; whole?: boolean }) {
  const all = updatesOf(c);
  if (!all.length) return null;
  const cut = whole ? 0 : Math.max(0, all.length - SHOWN);
  const key = `${c.key}:earlier`;
  const list = (x: FeedEntry[]) => (
    <ol className="m-0 list-none space-y-2.5 p-0">
      {x.map((e, i) => (
        <Line key={i} d={d} e={e} waits={e.ask && !e.answered && !all.some((a) => a.re === e.at)} open={!!e.card && e.card === c.card?.n} />
      ))}
    </ol>
  );
  return (
    <section aria-label="Updates" className={clsx("max-w-2xl space-y-2", whole ? "mt-3" : "mt-6 border-t border-surface-700 pt-4 aside:mt-3 aside:pt-3")}>
      <h4 className="m-0 text-xs font-medium text-text-secondary">Updates</h4>
      {cut > 0 && (
        <div className="[&>details]:border-t-0">
          <Fold open={!!d.s.open[key]} onToggle={(o) => d.dispatch({ type: "toggle", key, open: o })} label={`${cut} earlier`}>
            {list(all.slice(0, cut))}
          </Fold>
        </div>
      )}
      {list(all.slice(cut))}
    </section>
  );
}

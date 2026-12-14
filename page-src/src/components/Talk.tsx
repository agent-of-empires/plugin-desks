// Talking to the orchestrator: a conversation (newest last) and a message box. The desk's sit
// above the list; an item's under its card.
import clsx from "clsx";
import { arr, MESSAGE_MAX, msgKey, msgOf, when } from "../model";
import type { FeedEntry } from "../types";
import type { Desk } from "../useDesk";
import { lift, usePhone } from "../usePhone";
import { Markdown } from "./Markdown";
import { Button, Chip, Fold, Msg } from "./ui";

function Line({ e }: { e: FeedEntry }) {
  const you = e.by === "you";
  return (
    <li data-feed={e.by} className="min-w-0 text-[13px]">
      <p className="m-0 flex flex-wrap items-center gap-x-1.5 text-xs">
        <span className="font-medium text-text-primary">{you ? "You" : "Orchestrator"}</span>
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
        {you ? <p className="m-0 whitespace-pre-wrap">{e.text}</p> : <Markdown text={e.text} />}
      </div>
    </li>
  );
}

/** A conversation, oldest first; with `shown`, only the last few, the rest under a fold. */
export function Feed({ d, l, id, shown, label }: { d: Desk; l?: FeedEntry[]; id: string; shown?: number; label: string }) {
  const all = arr(l).filter((e) => e && e.text);
  if (!all.length) return null;
  const cut = shown && all.length > shown ? all.length - shown : 0;
  const key = `${id}:earlier`;
  const list = (x: FeedEntry[]) => (
    <ol className="m-0 list-none space-y-2.5 p-0">
      {x.map((e, i) => (
        <Line key={i} e={e} />
      ))}
    </ol>
  );
  return (
    <section aria-label={label} data-feed-list={id} className="space-y-2">
      <h4 className="m-0 text-xs font-medium text-text-secondary">{label}</h4>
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

/** A message to the orchestrator: about the item `k`, or with none about the desk. Enter sends
 *  on a desktop (Shift+Enter for a new line), Ctrl+Enter anywhere; Send always. */
export function MessageBox({ d, k, label, placeholder, refusal, className }: {
  d: Desk;
  k?: string;
  label: string;
  placeholder: string;
  /** the worker's refusal to show here */
  refusal?: string;
  className?: string;
}) {
  const phone = usePhone();
  const mk = msgKey(k);
  const text = d.s.drafts[mk] || "";
  const busy = !!d.s.busy[mk];
  const off = d.ro || !d.s.connected;
  const err = msgOf({ msgs: d.s.msgs, payload: null }, mk) || refusal;
  const id = `message-${k || "desk"}`;
  return (
    <div data-message={k || ""} className={className}>
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-text-secondary">
        {label}
      </label>
      <textarea
        id={id}
        value={text}
        rows={2}
        maxLength={MESSAGE_MAX}
        disabled={off}
        placeholder={placeholder}
        onFocus={lift}
        onChange={(e) => d.dispatch({ type: "draft", key: mk, text: e.target.value })}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.altKey || e.nativeEvent.isComposing) return;
          if (!(e.metaKey || e.ctrlKey) && (phone || e.shiftKey)) return;
          // never the card's Ctrl+Enter (App.tsx)
          e.preventDefault();
          e.stopPropagation();
          void d.message(k);
        }}
        className="block max-h-40 min-h-14 w-full resize-y rounded-lg border border-surface-700 bg-surface-850 px-2.5 py-1.5 text-[13px] text-text-primary placeholder:text-text-dim focus-visible:outline-2 focus-visible:outline-accent-500 tap:text-base"
      />
      <div className="mt-1.5 flex items-center gap-2">
        <p className="m-0 min-w-0 flex-1 text-xs text-text-muted">{phone ? "" : "Enter sends, Shift+Enter for a new line"}</p>
        <Button small main disabled={off || !text.trim()} pending={busy ? "sending" : false} onClick={() => void d.message(k)}>
          Send
        </Button>
      </div>
      {err && <Msg className="mt-1 text-xs">{err}</Msg>}
    </div>
  );
}

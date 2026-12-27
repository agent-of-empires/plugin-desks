// The button of a box that attaches files, the files that wait in it, and what became of them; and the files of a message that went out.
import clsx from "clsx";
import { FileText, Image as ImageIcon, Plus as AttachIcon, X } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { ACCEPT, progressOf, type Attached } from "../files";
import type { Attach } from "../sheet";
import type { FileRef } from "../types";
import { useAttached } from "../useAttached";
import type { Desk } from "../useDesk";
import { Button } from "./ui";
import { Viewer } from "./Viewer";

const sizeOf = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);
const picture = (f: { type: string }) => f.type.startsWith("image/");

// a file dropped beside a box would open in place of the page
const missed = (e: DragEvent) => {
  if (!e.dataTransfer?.types.includes("Files") || e.defaultPrevented) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = "none";
};

/** Around a box that takes files: they can be dropped on it, and a picture pasted into its text. */
export function DropBox({ attach, className, children }: { attach: Attach; className?: string; children: ReactNode }) {
  const [over, setOver] = useState(false);
  const { files, box } = attach;
  useEffect(() => {
    const mine = (e: DragEvent) => missed(e); // its own: another box that goes takes only its own away
    for (const on of ["dragover", "drop"] as const) addEventListener(on, mine);
    return () => {
      for (const on of ["dragover", "drop"] as const) removeEventListener(on, mine);
    };
  }, []);
  return (
    <div
      data-attach={box}
      data-over={over || undefined}
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes("Files")) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = "copy";
        setOver(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={(e) => {
        setOver(false);
        if (!e.dataTransfer.files.length) return;
        e.preventDefault();
        files.add(box, [...e.dataTransfer.files]);
      }}
      onPaste={(e) => {
        const got = [...e.clipboardData.files];
        // copied from a document, the text comes with a picture of itself: the text is what is meant
        if (!got.length || e.clipboardData.types.includes("text/plain")) return;
        e.preventDefault();
        files.add(box, got);
      }}
      className={clsx("min-w-0 rounded-lg", over && "outline-2 outline-offset-2 outline-accent-500", className)}
    >
      {children}
    </div>
  );
}

/** A round button in a text box: a soft circle, smaller than what takes the tap. */
export const IN_BOX =
  "relative isolate inline-flex size-8 flex-none cursor-pointer items-center justify-center rounded-full text-text-secondary outline-none before:absolute before:inset-0.5 before:-z-1 before:rounded-full before:bg-surface-700 enabled:hover:before:bg-surface-600 hover:text-text-primary focus-visible:before:outline-2 focus-visible:before:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:size-11 tap:before:inset-1";

export function AttachButton({ attach, disabled, className }: { attach: Attach; disabled?: boolean; className?: string }) {
  const input = useRef<HTMLInputElement>(null);
  const { files, box } = attach;
  return (
    // an iPhone opens its menu at the input: so it is where the button is
    <span className={clsx("relative inline-flex flex-none", className)}>
      <button
        type="button"
        data-attach-button
        aria-label="Attach files"
        title="Attach files"
        disabled={disabled}
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          files.keep();
          input.current!.click(); // inside the tap, or iOS opens nothing
        }}
        className={IN_BOX}
      >
        <AttachIcon className="size-[18px] tap:size-[22px]" strokeWidth={1.75} aria-hidden />
      </button>
      <input
        ref={input}
        type="file"
        multiple
        accept={ACCEPT}
        tabIndex={-1}
        aria-hidden
        className="sr-only"
        onChange={(e) => {
          const got = [...(e.target.files || [])];
          e.target.value = ""; // the same file can be chosen again
          if (got.length) files.add(box, got);
        }}
      />
    </span>
  );
}

function Tile({ f, view, remove, small }: { f: Attached; view: () => void; remove: (by: HTMLElement) => void; small?: boolean }) {
  const failed = f.stage === "failed";
  const face = clsx(
    "relative grid size-16 place-items-center overflow-hidden rounded-lg border bg-surface-800 text-center text-[10px] leading-tight text-text-secondary",
    small && "low:size-11 [@media(height<340px)]:size-11",
    failed ? "border-2 border-status-error" : "border-surface-600",
  );
  const shown = picture(f) && f.url;
  const inside = (
    <>
      {shown ? (
        <img src={f.url} alt="" draggable={false} className="size-full object-cover" />
      ) : (
        <span className="grid w-full justify-items-center px-1">
          <b className="font-semibold text-text-primary">{picture(f) ? <ImageIcon size={16} aria-hidden /> : f.type === "application/pdf" ? "PDF" : "TXT"}</b>
          <span className="w-full truncate">{f.name}</span>
          <span className={clsx(small && "low:hidden [@media(height<340px)]:hidden")}>{sizeOf(f.size)}</span>
        </span>
      )}
      {(f.stage === "uploading" || f.stage === "waiting") && (
        <span data-progress className="absolute inset-x-1 bottom-1 h-1.5 overflow-hidden rounded-full bg-black/75">
          <span className="block h-full rounded-full bg-accent-500 transition-[width]" style={{ width: `${Math.max(6, f.got * 100)}%` }} />
        </span>
      )}
    </>
  );
  return (
    <li data-tile={f.stage} className="relative flex-none" title={f.name}>
      {shown ? (
        <button type="button" aria-label={`View ${f.name}`} aria-haspopup="dialog" onClick={view} className={clsx(face, "cursor-zoom-in focus-visible:outline-2 focus-visible:outline-accent-500")}>
          {inside}
        </button>
      ) : (
        <div className={face}>{inside}</div>
      )}
      <button
        type="button"
        data-remove
        aria-label={`Remove ${f.name}`}
        onMouseDown={(e) => e.preventDefault()}
        onClick={(e) => remove(e.currentTarget)}
        // the disc is small, what takes the tap is not
        className="group absolute -top-2 -right-2 grid size-6 cursor-pointer place-items-center outline-none tap:-top-4.5 tap:-right-4.5 tap:size-11"
      >
        <span className="grid size-5 place-items-center rounded-full bg-text-primary text-surface-900 group-focus-visible:outline-2 group-focus-visible:outline-offset-1 group-focus-visible:outline-accent-500 tap:size-6">
          <X size={13} strokeWidth={2.5} aria-hidden />
        </span>
      </button>
    </li>
  );
}

const nothing = () => {};

/** The files that wait, in a row. */
export function Tiles({ attach, small, className }: { attach: Attach; small?: boolean; className?: string }) {
  const { files, box } = attach;
  const { list } = useAttached(files, box);
  const [open, setOpen] = useState<string | null>(null);
  const row = useRef<HTMLUListElement>(null);
  const from = useRef<HTMLElement | null>(null);
  if (!list.length) return null;
  const seen = list.filter((f) => picture(f) && f.url);
  const at = seen.findIndex((f) => f.id === open);
  const remove = (id: string, by: HTMLElement) => {
    const i = list.findIndex((f) => f.id === id);
    const keys = document.activeElement === by;
    const around = row.current!.closest("[data-attach]")!;
    flushSync(() => files.remove(box, id));
    if (!keys) return;
    const next = [...around.querySelectorAll<HTMLElement>("[data-remove]")];
    const to = next[Math.min(i, next.length - 1)] ?? around.querySelector<HTMLElement>("[data-attach-button]");
    to?.focus();
    // a closed box shows no button
    if (document.activeElement !== to) around.querySelector("textarea")?.focus();
  };
  return (
    <ul ref={row} aria-label="Attached files" className={clsx("m-0 flex min-w-0 list-none flex-wrap gap-3 p-0 pt-2 pr-2 tap:gap-x-4", className)}>
      {list.map((f) => (
        <Tile
          key={f.id}
          f={f}
          small={small}
          view={() => {
            from.current = document.activeElement as HTMLElement | null;
            setOpen(f.id);
          }}
          remove={(by) => remove(f.id, by)}
        />
      ))}
      {at >= 0 && (
        <Viewer
          items={seen.map((f) => ({ kind: "image", name: f.name, web: f.url }))}
          at={at}
          pics={{ get: () => null, retry: nothing }}
          readOnly={false}
          playing={false}
          setPlaying={nothing}
          original={false}
          setZoomed={nothing}
          go={(to) => setOpen(seen[to].id)}
          close={() => {
            setOpen(null);
            from.current?.focus({ preventScroll: true });
          }}
        />
      )}
    </ul>
  );
}

/** What is on its way, what did not arrive, and what was not taken. */
export function AttachLine({ attach, className }: { attach: Attach; className?: string }) {
  const { files, box } = attach;
  const { list, waits } = useAttached(files, box);
  const now = progressOf(list);
  const refused = files.refused(box);
  const ready = list.length && !waits ? (list.length === 1 ? `${list[0].name} is attached.` : `${list.length} files are attached.`) : "";
  return (
    <>
      {/* the count goes on for the eyes only */}
      <span role="status" className="sr-only">
        {now && !now.failed ? "Uploading. Send waits for it." : ready}
      </span>
      {now && !now.failed && (
        <p data-attach-line aria-hidden className={clsx("m-0 min-w-0 text-xs text-text-secondary tabular-nums", className)}>
          {now.text}
        </p>
      )}
      {(now?.failed || refused) && (
        <div role="alert" data-attach-line className={clsx("flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-xs text-status-error-text", className)}>
          <span className="min-w-0 [overflow-wrap:anywhere]">{[now?.failed && now.text, refused].filter(Boolean).join(" ")}</span>
          {now?.again && (
            <Button small onClick={() => files.retry(box)}>
              Retry
            </Button>
          )}
        </div>
      )}
    </>
  );
}

/** The files of a message that went out: a picture opens. */
export function SentFiles({ d, files }: { d: Desk; files?: FileRef[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const from = useRef<HTMLElement | null>(null);
  useSyncExternalStore(d.pictures.subscribe, d.pictures.version);
  if (!files?.length) return null;
  const seen = files.filter(picture);
  const show = (i: number) => {
    if (!d.pictures.get(seen[i])?.url) d.pictures.read(seen[i]);
    setOpen(i);
  };
  const face = "inline-flex min-h-7 max-w-full items-center gap-1.5 rounded-md border border-surface-700 bg-surface-800 px-2 text-xs text-text-primary tap:min-h-11";
  return (
    <ul aria-label="Attached files" data-sent-files className="m-0 mt-1 flex list-none flex-wrap gap-1.5 p-0">
      {files.map((f) => (
        <li key={f.id} className="max-w-full min-w-0">
          {picture(f) && !d.ro ? (
            <button
              type="button"
              aria-haspopup="dialog"
              aria-label={`View ${f.name}`}
              onClick={(e) => {
                from.current = e.currentTarget;
                show(seen.indexOf(f));
              }}
              className={clsx(face, "cursor-zoom-in hover:border-surface-600 focus-visible:outline-2 focus-visible:outline-accent-500")}
            >
              <ImageIcon size={13} aria-hidden className="flex-none text-text-secondary" />
              <span className="truncate">{f.name}</span>
            </button>
          ) : (
            <span className={face}>
              <FileText size={13} aria-hidden className="flex-none text-text-secondary" />
              <span className="truncate">{f.name}</span>
            </span>
          )}
        </li>
      ))}
      {open !== null && (
        <Viewer
          items={seen.map((f) => ({ kind: "image", name: f.name, full: f }))}
          at={open}
          pics={d.pictures}
          readOnly={d.ro}
          playing={false}
          setPlaying={nothing}
          original={false}
          setZoomed={nothing}
          go={show}
          close={() => {
            setOpen(null);
            from.current?.focus({ preventScroll: true });
          }}
        />
      )}
    </ul>
  );
}

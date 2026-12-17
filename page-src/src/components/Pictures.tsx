// The card's pictures and videos: a small preview of each at once, the sharp picture in its place when it has come
// (pictures.ts), and all of them in one viewer on a tap or click. A video plays there with its sound; where aoe lets the
// page play none, as a silent animated image.
import clsx from "clsx";
import { File as FileIcon, Image as ImageIcon, Play, Video } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { nameOf, playsFilms, previewOf, shownAs, visual, wanted } from "../gallery";
import { arr, mediaName } from "../model";
import type { Card, MediaItem } from "../types";
import type { Desk } from "../useDesk";
import { usePhone, useReducedMotion } from "../usePhone";
import { CopyLink } from "./ui";
import { Viewer } from "./Viewer";

const ICON = { video: Video, image: ImageIcon, file: FileIcon };

export function Pictures({ d, k, card }: { d: Desk; k: string; card?: Card | null }) {
  const pics = d.pictures;
  useSyncExternalStore(pics.subscribe, pics.version);
  const calm = useReducedMotion();
  const payload = d.s.payload;
  const { workerRequests, inlineMedia } = d.s.ctx;
  const films = !!workerRequests && !!inlineMedia && playsFilms();
  const items = arr(pics.media(k, card?.n, payload?.media)).filter((m) => m && m.kind).map((m) => shownAs(m, films));
  const [open, setOpen] = useState<number | null>(null);
  const [stopped, setStopped] = useState<boolean | null>(null);
  const playing = !(stopped ?? calm);
  const [zoomed, setZoomed] = useState(false); // the opened one, once
  const originals = !!workerRequests && !d.ro;
  const from = useRef<HTMLElement | null>(null);

  // on a phone the card stays behind the list, where nobody sees it
  const behind = usePhone() && d.s.view !== "card";
  // the entry holds one card's media: with two pages open it can be the other's
  const elsewhere = !behind && payload?.media?.key !== k && !!card?.media && (!items.length || items.some((m) => m.wait));
  useEffect(() => {
    pics.ask(elsewhere ? k : null);
  }, [elsewhere, pics, k, payload]);

  const refs = behind ? [] : wanted(items, open, playing, originals && zoomed);
  const ids = refs.map((r) => r.id).join();
  const waiting = !behind && items.some((m) => m.wait);
  const latest = useRef(refs);
  useEffect(() => {
    latest.current = refs;
  });
  useEffect(() => {
    pics.show(latest.current, waiting);
  }, [pics, ids, waiting]);
  useEffect(() => () => pics.show(null), [pics]);

  if (!items.length) return null;
  const seen = items.map((m, i) => ({ m, i })).filter((x) => visual(x.m));
  const rest = items.map((m, i) => ({ m, i })).filter((x) => !visual(x.m));
  return (
    <section aria-label="Images and videos" className="mt-4">
      <h4 className="m-0 mb-1 text-xs font-medium text-text-secondary">Images and videos</h4>
      {seen.length > 0 && (
        <ul className={clsx("m-0 flex list-none flex-wrap gap-2 p-0", seen.length > 1 && "phone:grid phone:grid-cols-2")}>
          {seen.map(({ m, i }) => {
            const sharp = pics.get(m.full || m.still);
            const src = sharp?.url || previewOf(m);
            const video = m.kind === "video";
            return (
              <li key={i} data-media-item={m.kind} className="max-w-full min-w-0">
                <figure className="m-0 flex h-full max-w-full flex-col overflow-hidden rounded-lg border border-surface-700 bg-surface-850">
                  <button
                    type="button"
                    aria-haspopup="dialog"
                    aria-label={`${nameOf(m)}: ${video ? "play" : "view full size"}`}
                    title={nameOf(m)}
                    onClick={(e) => {
                      from.current = e.currentTarget;
                      setStopped(null);
                      setZoomed(false);
                      setOpen(i);
                    }}
                    className="relative grid w-full flex-1 cursor-zoom-in place-items-center focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500"
                  >
                    {src ? (
                      <img
                        src={src}
                        alt={video ? `A frame of ${nameOf(m)}` : nameOf(m)}
                        data-media-img={video ? undefined : ""}
                        data-media-poster={video ? "" : undefined}
                        data-sharp={sharp?.url ? "" : undefined}
                        draggable={false}
                        style={{ maxHeight: m.h ? Math.min(240, m.h) : undefined }}
                        className={clsx("block max-w-full object-contain", m.h ? "h-60" : "max-h-60", seen.length > 1 && "phone:h-32")}
                      />
                    ) : (
                      <span className="grid h-32 w-48 max-w-full place-items-center text-text-muted">
                        <ImageIcon size={20} aria-hidden />
                      </span>
                    )}
                    {video && (
                      <span className="absolute grid size-11 place-items-center rounded-full bg-black/65 text-white">
                        <Play size={20} aria-hidden fill="currentColor" />
                      </span>
                    )}
                  </button>
                  {(m.caption || m.note || m.why) && (
                    <figcaption className="max-w-md border-t border-surface-700 px-2 py-1 text-left">
                      <Words m={m} />
                    </figcaption>
                  )}
                </figure>
              </li>
            );
          })}
        </ul>
      )}
      {rest.length > 0 && (
        <ul className={clsx("m-0 list-none space-y-2 p-0", seen.length > 0 && "mt-2")}>
          {rest.map(({ m, i }) => {
            const Icon = ICON[m.kind] || FileIcon;
            return (
              <li key={i} data-media-item={m.kind} className="flex items-start gap-2 text-[13px]">
                <Icon size={14} aria-hidden className="mt-0.5 flex-none text-text-secondary" />
                <span className="min-w-0 flex-1">
                  {!m.caption && <span className="block truncate text-text-primary">{mediaName(m)}</span>}
                  <Words m={m} />
                </span>
                {m.link?.startsWith("https://") && <CopyLink url={m.link} />}
              </li>
            );
          })}
        </ul>
      )}
      {open !== null && items[open] && (
        <Viewer
          items={seen.map((x) => x.m)}
          at={Math.max(0, seen.findIndex((x) => x.i === open))}
          pics={pics}
          readOnly={d.ro}
          playing={playing}
          setPlaying={(on) => setStopped(!on)}
          original={originals && zoomed}
          setZoomed={setZoomed}
          go={(to) => {
            setStopped(null);
            setZoomed(false);
            setOpen(seen[to].i);
          }}
          close={() => {
            setOpen(null);
            from.current?.focus({ preventScroll: true });
          }}
        />
      )}
    </section>
  );
}

/** An item's caption, then what the maintainer has to know of what it shows. */
function Words({ m }: { m: MediaItem }) {
  return (
    <>
      {m.caption && (
        <span data-media-caption className="block text-[13px] text-text-primary">
          {m.caption}
        </span>
      )}
      {m.note && (
        <span data-media-note className="block text-xs text-text-secondary">
          {m.note}
        </span>
      )}
      {m.why && (
        <span data-media-why className="block text-xs text-text-secondary">
          {m.why}
        </span>
      )}
    </>
  );
}

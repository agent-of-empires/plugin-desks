// The card's pictures and videos, side by side in a plain sideways scroller: aoe and swipe.ts let one go first under a
// finger until it is at its end, so it needs no touch code. A small preview of each shows at once, the sharp picture in
// its place when it has come (pictures.ts), and a tap or click opens the viewer. A video plays there with its sound; a
// browser with no H.264 shows a silent animated image.
import clsx from "clsx";
import { ChevronLeft, ChevronRight, File as FileIcon, Image as ImageIcon, Play, Video } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { nameOf, playsFilms, previewOf, shownAs, visual, wanted } from "../gallery";
import { arr, mediaName } from "../model";
import type { Card, MediaItem } from "../types";
import type { Desk } from "../useDesk";
import { useHover, usePhone, useReducedMotion } from "../usePhone";
import { CopyLink } from "./ui";
import { Viewer } from "./Viewer";

const ICON = { video: Video, image: ImageIcon, file: FileIcon };

/** `fill`: as high as its column, else as its tallest picture needs at this width, up to 44% of the window. */
export function Pictures({ d, k, card, fill }: { d: Desk; k: string; card?: Card | null; fill?: boolean }) {
  const pics = d.pictures;
  useSyncExternalStore(pics.subscribe, pics.version);
  const calm = useReducedMotion();
  const payload = d.s.payload;
  const films = playsFilms();
  const items = arr(pics.media(k, card?.n, payload?.media)).filter((m) => m && m.kind).map((m) => shownAs(m, films));
  const [open, setOpen] = useState<number | null>(null);
  const [stopped, setStopped] = useState<boolean | null>(null);
  const playing = !(stopped ?? calm);
  const [zoomed, setZoomed] = useState(false); // the opened one, once
  const originals = !d.ro;
  const from = useRef<HTMLElement | null>(null);
  const row = useRef<HTMLUListElement>(null);
  const [at, setAt] = useState(0);
  const hover = useHover();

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
  const on = Math.min(at, seen.length - 1);
  const to = (i: number) => row.current!.scrollTo({ left: i * row.current!.clientWidth, behavior: calm ? "auto" : "smooth" });
  // only what is sure keeps its shape: one of an unknown size takes what the others leave it
  const shape = Math.min(...seen.map(({ m }) => (m.w && m.h ? m.w / m.h : 1.6)));
  return (
    <section aria-label="Images and videos" className={clsx("bg-page", fill && "flex min-h-0 flex-1 flex-col")}>
      {seen.length > 0 && (
        <div className={clsx("relative", fill ? "min-h-0 flex-1" : "max-h-[44dvh] w-full")} style={fill ? undefined : { aspectRatio: shape }}>
          <ul
            ref={row}
            data-pictures
            onScroll={(e) => setAt(Math.round(e.currentTarget.scrollLeft / e.currentTarget.clientWidth))}
            className="m-0 flex h-full snap-x snap-mandatory list-none overflow-x-auto overflow-y-hidden overscroll-x-contain p-0 [scrollbar-width:none]"
          >
            {seen.map(({ m, i }) => {
              const sharp = pics.get(m.full || m.still);
              const src = sharp?.url || previewOf(m);
              const video = m.kind === "video";
              return (
                <li key={i} data-media-item={m.kind} className="h-full w-full flex-none snap-center snap-always">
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
                    className="relative grid size-full cursor-zoom-in place-items-center overflow-hidden focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500"
                  >
                    {src ? (
                      <img
                        src={src}
                        alt={video ? `A frame of ${nameOf(m)}` : nameOf(m)}
                        data-media-img={video ? undefined : ""}
                        data-media-poster={video ? "" : undefined}
                        data-sharp={sharp?.url ? "" : undefined}
                        draggable={false}
                        style={{ maxWidth: m.w, maxHeight: m.h }}
                        className="absolute inset-0 m-auto size-full object-contain"
                      />
                    ) : (
                      <ImageIcon size={20} aria-hidden className="text-text-muted" />
                    )}
                    {video && (
                      <span className="relative grid size-14 place-items-center rounded-full bg-black/65 text-white">
                        <Play size={24} aria-hidden fill="currentColor" />
                      </span>
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
          {hover &&
            seen.length > 1 &&
            ([[-1, "Previous picture", ChevronLeft, "left-3"], [1, "Next picture", ChevronRight, "right-3"]] as const).map(([by, label, Icon, side]) =>
              seen[on + by] ? (
                <button
                  key={label}
                  type="button"
                  aria-label={label}
                  onClick={() => to(on + by)}
                  className={clsx(side, "float-control absolute top-1/2 grid size-10 -translate-y-1/2 cursor-pointer place-items-center rounded-full text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500")}
                >
                  <Icon size={20} aria-hidden />
                </button>
              ) : null,
            )}
        </div>
      )}
      {seen[on] && (
        <div className="flex min-h-9 flex-none items-center gap-3 px-5 py-1 max-sm:px-4">
          <div className="min-w-0 flex-1">
            <Words m={seen[on].m} />
          </div>
          {seen.length > 1 && (
            // they show the place only: a swipe or the arrows turn the picture
            <span data-dots role="img" aria-label={`${on + 1} of ${seen.length}`} className="flex flex-none gap-1.5">
              {seen.map(({ i }, n) => (
                <i key={i} className={clsx("size-1.5 rounded-full", n === on ? "bg-text-primary" : "bg-surface-600")} />
              ))}
            </span>
          )}
        </div>
      )}
      {rest.length > 0 && (
        <ul className={clsx("m-0 flex-none list-none space-y-2 px-5 py-2 max-sm:px-4", fill && "max-h-2/5 overflow-y-auto")}>
          {rest.map(({ m, i }) => {
            const Icon = ICON[m.kind] || FileIcon;
            return (
              <li key={i} data-media-item={m.kind} className="flex items-start gap-2 text-note">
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
        <span data-media-caption className="block text-note text-text-primary">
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

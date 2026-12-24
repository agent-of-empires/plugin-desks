// The card's pictures, attached or in its text, over the whole frame: one at a time, the next and the one before, and zoom; a video has the
// browser's own controls, and one shown as a moving picture play and pause. Its Back or close button, Escape, a swipe down and a click beside the picture close it. Not the
// browser's Back: a step back in the frame's history fires its load event, which aoe takes for a reload
// of the page, and closes it.
import clsx from "clsx";
import { ArrowLeft, ChevronLeft, ChevronRight, LoaderCircle, Pause, Play, X, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useRef, useState, type ComponentProps, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import { nameOf, previewOf } from "../gallery";
import type { Pictures } from "../pictures";
import type { MediaItem } from "../types";
import { usePanZoom, type Size } from "../usePanZoom";
import { CopyLink } from "./ui";

function Tool({ className, ...rest }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      {...rest}
      className={clsx(
        "inline-flex h-9 min-w-9 flex-none cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2 text-note font-medium text-white hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-white disabled:cursor-default disabled:opacity-35 tap:h-11 tap:min-w-11",
        className,
      )}
    />
  );
}

export function Viewer(o: {
  items: MediaItem[];
  at: number;
  pics: Pick<Pictures, "get" | "retry">;
  readOnly: boolean;
  playing: boolean;
  setPlaying: (on: boolean) => void;
  /** the opened picture was zoomed in, and its original is on its way or there */
  original: boolean;
  setZoomed: (on: boolean) => void;
  go: (to: number) => void;
  close: () => void;
}) {
  const { items, at, close } = o;
  const m = items[at];
  const box = useRef<HTMLDivElement>(null);
  const step = (by: 1 | -1) => {
    if (items[at + by]) o.go(at + by);
  };
  const video = m.kind === "video";

  const latest = useRef({ close, step, playing: o.playing, setPlaying: o.setPlaying, video });
  useEffect(() => {
    latest.current = { close, step, playing: o.playing, setPlaying: o.setPlaying, video };
  });
  useEffect(() => {
    box.current?.focus();
    // no key reaches the desk behind it: the arrows there change the card, and Ctrl+Enter answers it
    const key = (e: KeyboardEvent) => {
      e.stopPropagation();
      const now = latest.current;
      const film = box.current!.querySelector("video");
      const onFilm = film && e.target === film;
      if (e.key === "Escape") now.close();
      else if (onFilm && (e.key === "ArrowRight" || e.key === "ArrowLeft")) film.currentTime += e.key === "ArrowRight" ? 5 : -5;
      else if (e.key === "ArrowRight") now.step(1);
      else if (e.key === "ArrowLeft") now.step(-1);
      else if (e.key === " " && film && (onFilm || e.target === box.current)) void (film.paused ? film.play() : film.pause());
      else if (e.key === " " && now.video && e.target === box.current) now.setPlaying(!now.playing);
      else if (e.key === "Tab") {
        const all = [...box.current!.querySelectorAll<HTMLElement>("button:not(:disabled), video")];
        const i = all.indexOf(document.activeElement as HTMLElement);
        all[(i + (e.shiftKey ? -1 : 1) + all.length) % all.length]?.focus();
      } else if (e.key === "+" || e.key === "=" || e.key === "-" || e.key === "0") {
        box.current!.querySelector<HTMLElement>(`[data-zoom="${e.key === "-" ? "out" : e.key === "0" ? "fit" : "in"}"]`)?.click();
      } else return;
      e.preventDefault();
    };
    addEventListener("keydown", key, true);
    return () => removeEventListener("keydown", key, true);
  }, []);

  // out of the card: a cut text fades and clips what is in it
  return createPortal(
    <div
      ref={box}
      role="dialog"
      aria-modal="true"
      aria-label={nameOf(m)}
      tabIndex={-1}
      data-media-full
      data-aoe-gesture="off"
      onFocus={(e) => e.stopPropagation()} // a cut text would open for it
      className="fixed inset-0 z-50 flex flex-col bg-black text-white outline-none"
    >
      <Shown key={at} m={m} step={step} {...o} />
    </div>,
    document.body,
  );
}

/** The video with the browser's own controls. It starts by itself: the viewer opened on a tap. A browser that wants
 *  another one shows its play button. */
function Film({ src, poster, name, size, onError }: { src: string; poster?: string; name: string; size: Size; onError: () => void }) {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const v = ref.current!;
    v.play().catch(() => {});
    return () => v.pause();
  }, []);
  return (
    <video
      ref={ref}
      src={src}
      poster={poster || undefined}
      aria-label={name}
      controls
      playsInline
      data-media-film
      onError={onError}
      style={{ width: size.w, height: size.h }}
      className="absolute top-1/2 left-1/2 max-w-none -translate-1/2"
    />
  );
}

function Shown({
  m, at, items, pics, readOnly, playing, setPlaying, original, setZoomed, step, close,
}: Parameters<typeof Viewer>[0] & { m: MediaItem; step: (by: 1 | -1) => void }) {
  const video = m.kind === "video";
  const sharp = video ? (playing && (m.film || m.play)) || m.still : m.full;
  const [bad, setBad] = useState<string[]>([]); // what this browser could not show
  const good = (u?: string) => (u && !bad.includes(u) ? u : undefined);
  const film = playing && m.film ? good(pics.get(m.film)?.url) : undefined;
  const orig = original ? pics.get(m.orig) : null;
  const url = good(orig?.url) || good(pics.get(sharp)?.url);
  // what the words under the picture are about: the original once something sharp is there
  const more = !!orig && !!url;
  const ref = more ? m.orig : sharp;
  const pic = more ? orig : pics.get(sharp);
  const still = video ? pics.get(m.still)?.url : undefined;
  const src = film ? "" : url || still || good(previewOf(m));
  const broken = m.web ? !src : !!pic?.url && bad.includes(pic.url);
  // the original's size, so nothing jumps when the sharp one takes the preview's place
  const [loaded, setLoaded] = useState<Size | null>(null);
  const shape = loaded || { w: 16, h: 10 };
  // a phone's photo or recording can be kept on its side and turned when it is shown: w and h are then the kept ones
  const turned = !!loaded && m.w && m.h && m.w !== m.h && loaded.w !== loaded.h && m.w > m.h !== loaded.w > loaded.h;
  const natural = m.w && m.h ? (turned ? { w: m.h, h: m.w } : { w: m.w, h: m.h }) : m.web && loaded ? loaded : { w: 1600, h: (1600 * shape.h) / shape.w };
  const { ref: stage, on, view, pic: size, zoom, toggle, max } = usePanZoom(natural, { close, go: step });
  const closer = view.z > 1.01;
  useEffect(() => {
    if (closer) setZoomed(true);
  }, [closer, setZoomed]);

  const what = more ? "original" : video && playing ? (m.film ? "video" : "moving picture") : "full picture";
  const status = broken
    ? `This browser can't show the ${what}.`
    : pic?.url
      ? ""
      : m.wait && !ref
        ? `The ${video ? "video" : "full picture"} is still being made.`
        : !ref || m.why
          ? ""
          : readOnly
            ? "This dashboard is read-only: only a small picture shows."
            : pic?.failed
              ? `The ${what} did not come.`
              : `Loading${more || what === "video" ? ` the ${what}` : ""}${pic?.got ? ` ${Math.floor(pic.got * 100)}%` : ""}`;
  return (
    <>
      <div className="flex flex-none items-center gap-1 px-2 py-1.5">
        <Tool onClick={close} aria-label="Back to the card" data-media-close>
          <ArrowLeft size={18} aria-hidden className="hidden phone:block" />
          <X size={18} aria-hidden className="phone:hidden" />
          <span className="hidden phone:inline">Back</span>
        </Tool>
        {items.length > 1 && (
          <span data-media-at className="px-1 font-mono text-xs whitespace-nowrap text-white/75 tabular-nums">
            {at + 1} of {items.length}
          </span>
        )}
        <span className="flex-1" />
        {video && (m.film ? !playing : m.play) && (
          <Tool onClick={() => setPlaying(!playing)} data-media-play={playing ? "on" : "off"}>
            {playing ? <Pause size={16} aria-hidden /> : <Play size={16} aria-hidden />}
            {playing ? "Pause" : "Play"}
          </Tool>
        )}
        {!film && (
          <>
            <Tool aria-label="Zoom out" data-zoom="out" disabled={view.z <= 1} onClick={() => zoom(view.z / 1.5)}>
              <ZoomOut size={17} aria-hidden />
            </Tool>
            <Tool data-zoom="fit" title="Fit, or its full size" onClick={() => toggle()} className="w-14 font-mono text-xs tabular-nums">
              {Math.round(((size.w * view.z) / natural.w) * 100)}%
            </Tool>
            <Tool aria-label="Zoom in" data-zoom="in" disabled={view.z >= max} onClick={() => zoom(view.z * 1.5)}>
              <ZoomIn size={17} aria-hidden />
            </Tool>
          </>
        )}
      </div>
      <div className="relative min-h-0 flex-1">
        <div
          ref={stage}
          {...(film ? { onClick: (e: MouseEvent) => e.target === e.currentTarget && close() } : on)}
          data-media-stage
          data-zoomed={view.z > 1 || undefined}
          className={clsx(
            "absolute inset-0 overflow-hidden select-none",
            !film && "touch-none",
            film ? "cursor-default" : view.z > 1 ? "cursor-grab active:cursor-grabbing" : "cursor-zoom-in",
          )}
        >
          {film && <Film src={film} poster={still || previewOf(m)} name={nameOf(m)} size={size} onError={() => setBad((l) => [...l, film])} />}
          {src && (
            <img
              src={src}
              alt={nameOf(m)}
              referrerPolicy="no-referrer"
              draggable={false}
              data-media-big
              data-sharp={url ? "" : undefined}
              onLoad={(e) => setLoaded({ w: e.currentTarget.naturalWidth || 16, h: e.currentTarget.naturalHeight || 10 })}
              onError={() => setBad((l) => [...l, src])}
              style={{
                width: size.w,
                height: size.h,
                transform: `translate(-50%, -50%) translate(${view.x}px, ${view.y}px) scale(${view.z})`,
              }}
              className="pointer-events-none absolute top-1/2 left-1/2 max-w-none"
            />
          )}
        </div>
        {items.length > 1 && (
          <>
            <Tool aria-label="Previous picture" disabled={!at} onClick={() => step(-1)} className={clsx("absolute top-1/2 left-2 -translate-y-1/2 bg-black/55", view.z > 1 && "phone:hidden")}>
              <ChevronLeft size={20} aria-hidden />
            </Tool>
            <Tool aria-label="Next picture" disabled={at >= items.length - 1} onClick={() => step(1)} className={clsx("absolute top-1/2 right-2 -translate-y-1/2 bg-black/55", view.z > 1 && "phone:hidden")}>
              <ChevronRight size={20} aria-hidden />
            </Tool>
          </>
        )}
      </div>
      <div className="flex min-h-11 flex-none flex-wrap items-center gap-x-3 gap-y-0.5 px-4 pt-2 pb-[calc(0.5rem+var(--safe-bottom))] text-note">
        <span className="max-h-24 min-w-0 flex-1 overflow-auto">
          {nameOf(m)}
          {(m.note || m.why) && <span className="block text-xs text-white/75">{[m.note, m.why].filter(Boolean).join(" ")}</span>}
        </span>
        {status && (
          <span role="status" data-media-status className="inline-flex items-center gap-1.5 text-xs text-white/75">
            {!broken && !pic?.failed && !readOnly && <LoaderCircle size={12} aria-hidden className="animate-spin motion-reduce:animate-none" />}
            {status}
          </span>
        )}
        {pic?.failed && ref && (
          <Tool onClick={() => pics.retry(ref)} className="underline underline-offset-2">
            Try again
          </Tool>
        )}
        {m.link?.startsWith("https://") && <CopyLink url={m.link} />}
      </div>
    </>
  );
}

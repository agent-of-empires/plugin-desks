// Zoom and pan of one picture on a stage: pinch and drag, double tap, click, Ctrl or Cmd with the wheel.
import { useLayoutEffect, useRef, useState, type PointerEvent as Pointer } from "react";

export interface View {
  /** times the size that fits the stage */
  z: number;
  /** px from the middle of the stage */
  x: number;
  y: number;
}
export const FIT: View = { z: 1, x: 0, y: 0 };

export interface Size {
  w: number;
  h: number;
}

/** The picture as large as the stage allows, and never above its own size. */
export function fitted(pic: Size, stage: Size): Size {
  const f = Math.min(stage.w / pic.w, stage.h / pic.h, 1);
  return { w: pic.w * f, h: pic.h * f };
}

/** The view at zoom z with the point (px from the middle) staying where it is, kept on the stage. */
export function zoomed(v: View, z: number, max: number, at: { x: number; y: number }, pic: Size, stage: Size): View {
  const to = Math.min(max, Math.max(1, z));
  const k = to / v.z;
  return kept({ z: to, x: at.x - (at.x - v.x) * k, y: at.y - (at.y - v.y) * k }, pic, stage);
}

/** No edge of the picture further in than the stage's. */
export function kept(v: View, pic: Size, stage: Size): View {
  const mx = Math.max(0, (pic.w * v.z - stage.w) / 2);
  const my = Math.max(0, (pic.h * v.z - stage.h) / 2);
  return { z: v.z, x: Math.min(mx, Math.max(-mx, v.x)), y: Math.min(my, Math.max(-my, v.y)) };
}

/** The view after the stage or the picture changed its size (a line under it went, the phone was turned): as large on
 *  the screen as before, and fitted when it was. */
export function resized(v: View, was: Size, pic: Size, max: number, stage: Size): View {
  if (v.z <= 1.01) return FIT;
  const z = Math.min(max, Math.max(1, (v.z * was.w) / pic.w));
  return kept({ ...v, z }, pic, stage);
}

const maxOf = (natural: Size, pic: Size) => Math.max(4, (2 * natural.w) / pic.w);

const TAP_PX = 8;
const DOUBLE_MS = 320;
const SWIPE_PX = 60;

export function usePanZoom(natural: Size, { close, go }: { close: () => void; go: (by: 1 | -1) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [stage, setStage] = useState<Size>({ w: 1, h: 1 });
  const [view, setView] = useState(FIT);
  const pic = fitted(natural, stage);
  const max = maxOf(natural, pic);
  // a click shows its own pixels, or twice the fit when it has few more
  const full = Math.min(max, Math.max(2, natural.w / pic.w));

  const seen = useRef({ natural, pic });
  useLayoutEffect(() => {
    seen.current = { natural, pic };
  });
  useLayoutEffect(() => {
    const el = ref.current!;
    const measure = () => {
      const to = { w: el.clientWidth || 1, h: el.clientHeight || 1 };
      const { natural: n, pic: was } = seen.current;
      const now = fitted(n, to);
      setStage(to);
      setView((v) => resized(v, was, now, maxOf(n, now), to));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const o = new ResizeObserver(measure);
    o.observe(el);
    return () => o.disconnect();
  }, []);

  const at = (e: { clientX: number; clientY: number }) => {
    const r = ref.current!.getBoundingClientRect();
    return { x: e.clientX - r.left - r.width / 2, y: e.clientY - r.top - r.height / 2 };
  };
  const zoom = (z: number, p = { x: 0, y: 0 }) => setView((v) => zoomed(v, z, max, p, pic, stage));
  const toggle = (p = { x: 0, y: 0 }) => setView((v) => (v.z > 1.01 ? FIT : zoomed(v, full, max, p, pic, stage)));

  const down = useRef(new Map<number, { x: number; y: number }>());
  const start = useRef({ view: FIT, x: 0, y: 0, apart: 0, moved: false, pinched: false });
  const lastTap = useRef(0);
  const begin = () => {
    const ps = [...down.current.values()];
    const mid = { x: ps.reduce((n, p) => n + p.x, 0) / ps.length, y: ps.reduce((n, p) => n + p.y, 0) / ps.length };
    start.current = { ...start.current, view, ...mid, apart: ps.length > 1 ? Math.hypot(ps[0].x - ps[1].x, ps[0].y - ps[1].y) : 0 };
    return mid;
  };
  const on = {
    onPointerDown(e: Pointer) {
      if (e.button) return;
      ref.current!.setPointerCapture?.(e.pointerId);
      if (!down.current.size) start.current = { ...start.current, moved: false, pinched: false };
      down.current.set(e.pointerId, at(e));
      if (down.current.size > 1) start.current.pinched = true;
      begin();
    },
    onPointerMove(e: Pointer) {
      if (!down.current.has(e.pointerId)) return;
      down.current.set(e.pointerId, at(e));
      const s = start.current;
      const ps = [...down.current.values()];
      if (ps.length > 1 && s.apart) {
        const apart = Math.hypot(ps[0].x - ps[1].x, ps[0].y - ps[1].y);
        const mid = { x: (ps[0].x + ps[1].x) / 2, y: (ps[0].y + ps[1].y) / 2 };
        const v = zoomed(s.view, (s.view.z * apart) / s.apart, max, { x: s.x, y: s.y }, pic, stage);
        setView(kept({ ...v, x: v.x + mid.x - s.x, y: v.y + mid.y - s.y }, pic, stage));
        return;
      }
      const dx = ps[0].x - s.x, dy = ps[0].y - s.y;
      if (Math.hypot(dx, dy) > TAP_PX) s.moved = true;
      if (s.moved && s.view.z > 1) setView(kept({ ...s.view, x: s.view.x + dx, y: s.view.y + dy }, pic, stage));
    },
    onPointerUp(e: Pointer) {
      if (!down.current.delete(e.pointerId)) return;
      const s = start.current;
      if (down.current.size) {
        begin(); // the finger left on goes on from here
        return;
      }
      if (s.pinched) return;
      const p = at(e);
      const dx = p.x - s.x, dy = p.y - s.y;
      if (s.moved) {
        if (s.view.z > 1 || e.pointerType === "mouse") return;
        if (Math.abs(dx) > SWIPE_PX && Math.abs(dx) > Math.abs(dy) * 1.5) go(dx < 0 ? 1 : -1);
        else if (dy > SWIPE_PX * 1.5 && dy > Math.abs(dx) * 1.5) close();
        return;
      }
      const off = Math.abs(p.x - view.x) > (pic.w * view.z) / 2 || Math.abs(p.y - view.y) > (pic.h * view.z) / 2;
      if (off) return close();
      if (e.pointerType === "mouse") return toggle(p);
      if (e.timeStamp - lastTap.current < DOUBLE_MS) {
        lastTap.current = 0;
        toggle(p);
      } else lastTap.current = e.timeStamp;
    },
    onPointerCancel(e: Pointer) {
      down.current.delete(e.pointerId);
    },
  };

  // React's wheel listener is passive, and a pinch on a touchpad would zoom the whole page
  const wheel = useRef<(e: WheelEvent) => void>(() => {});
  useLayoutEffect(() => {
    wheel.current = (e) => {
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) zoom(view.z * Math.exp(-e.deltaY / 200), at(e));
      else if (view.z > 1) setView((v) => kept({ ...v, x: v.x - e.deltaX, y: v.y - e.deltaY }, pic, stage));
    };
  });
  useLayoutEffect(() => {
    const el = ref.current!;
    const f = (e: WheelEvent) => wheel.current(e);
    el.addEventListener("wheel", f, { passive: false });
    return () => el.removeEventListener("wheel", f);
  }, []);

  return { ref, on, view, pic, zoom, toggle, max };
}

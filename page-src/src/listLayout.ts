// Hiding and showing the card list (components/Split.tsx) from its buttons and its handle.
import type { Desk } from "./useDesk";

/** Hide or show the list, and move focus to the control that brings it back. */
export function toggleList(d: Desk) {
  const hide = !d.s.layout.collapsed;
  d.setLayout({ collapsed: hide });
  requestAnimationFrame(() =>
    document.querySelector<HTMLElement>(hide ? "[data-list-show]" : "[data-list-hide]")?.focus({ preventScroll: true }),
  );
}

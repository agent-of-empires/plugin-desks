// On a phone the keyboard covers the lower part of the page. Only aoe's window knows: the page's frame keeps its size.
// So the page goes by what is seen over an iPhone's keyboard, for every field there is.

/** where the keyboard starts at the earliest, from the top of the frame */
const keysAt = () => innerHeight * (innerHeight > innerWidth ? 0.45 : 0.35);
const GAP = 4;
const TEXT = 'textarea, input:not([type="checkbox"], [type="radio"]), [contenteditable]';

/** A field that takes focus, or grows while it is typed in, scrolls to the top of its pane when the keyboard would
 *  cover it, and a dialog that can't scroll it there moves up. The pane keeps room below the field, so the button
 *  that sends it can be scrolled into sight, and keeps it when the field loses focus: nothing shifts under a tap. */
function lift() {
  const el = document.activeElement as HTMLElement | null;
  if (!el?.matches(TEXT)) return;
  let pane: HTMLElement | null = null;
  let dialog = el.parentElement;
  for (; dialog && getComputedStyle(dialog).position !== "fixed"; dialog = dialog.parentElement)
    if (!pane && /auto|scroll/.test(getComputedStyle(dialog).overflowY)) pane = dialog;
  if (dialog) dialog.style.translate = "";
  else if (pane) pane.style.paddingBottom = "60vh";
  const keys = keysAt();
  if (pane) {
    const top = pane.getBoundingClientRect().top + GAP;
    // a longer text scrolls in its own box, which keeps the line being typed in sight
    if (el.tagName === "TEXTAREA") el.style.maxHeight = `${keys - top}px`;
    const at = el.getBoundingClientRect();
    if (at.top < top - GAP || at.bottom > keys) pane.scrollTop += at.top - top;
  }
  const under = el.getBoundingClientRect().bottom - keys;
  if (dialog && under > 0) dialog.style.translate = `0 ${-under}px`;
}

/** Keeps every field clear of the on-screen keyboard. Nothing moves for a mouse or the Tab key: there the keyboard
 *  is a real one. */
export function watchKeyboard() {
  let real = false;
  let width = innerWidth;
  const look = () =>
    requestAnimationFrame(() => {
      if (!real && matchMedia("(pointer: coarse)").matches) lift();
    });
  addEventListener("pointerdown", (e) => (real = e.pointerType === "mouse"), true);
  addEventListener("keydown", (e) => (real ||= e.key === "Tab"), true);
  addEventListener("focusin", look);
  addEventListener("input", look);
  // the phone was turned; a frame that only gets shorter makes room for the keyboard by itself
  addEventListener("resize", () => {
    if (innerWidth !== width) look();
    width = innerWidth;
  });
}

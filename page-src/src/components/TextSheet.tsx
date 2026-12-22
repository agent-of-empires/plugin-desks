import clsx from "clsx";
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { createPortal, flushSync } from "react-dom";
import { Button, FIELD, Note, Switch } from "./ui";

import { overLine, tooMany } from "../model";
import { setOpener, type Open } from "../sheet";
import { useUnsent } from "../useUnsent";

type Field = HTMLInputElement | HTMLTextAreaElement;
const TEXT = 'textarea, input:not([type="checkbox"], [type="radio"])';

/** What a field asks for: its question's words, or its own name. */
const asks = (el: Field) => el.dataset.ask || el.ariaLabel || el.closest("label")?.firstChild?.textContent || "";

/** The sheet ends above an iPhone's keyboard, which only aoe's window knows: the page's frame keeps its size. */
const room = () => innerHeight * (innerHeight > innerWidth ? 0.45 : 0.35);

/** Puts text in a field as typing does, so its own onChange has it. */
function write(el: Field, text: string) {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!.call(el, text);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

/** On a touch screen a tap on any text field of the page opens this in its place: the field's question and a box at the
 *  top of the page, clear of the keyboard, so neither the page nor iOS moves anything to show what is typed. Done puts
 *  the text in the field. A mouse and the Tab key type in the field itself. */
export function TextSheet() {
  const [field, setField] = useState<Open | null>(null);
  const [all, setAll] = useState<Open[]>([]);
  const [gone, setGone] = useState(false);
  const [over, setOver] = useState(0);
  const [height, setHeight] = useState(room);
  const box = useRef<HTMLTextAreaElement>(null);
  useUnsent(!!field);

  useEffect(() => {
    let finger = false;
    const under = (e: Event) => {
      const t = e.target as Element;
      const el = t.closest("label")?.control ?? t;
      return finger && matchMedia("(pointer: coarse)").matches && !t.closest("[data-sheet]") && el.matches(TEXT) ? (el as Field) : null;
    };
    const point = (e: PointerEvent) => (finger = e.pointerType !== "mouse");
    // the field itself takes no focus: iOS would scroll the window for it
    const press = (e: MouseEvent) => {
      if (under(e)) e.preventDefault();
    };
    const open = (all: Open[]) => {
      const o = all[0];
      // drawn and focused inside the tap, or iOS opens no keyboard
      flushSync(() => {
        setGone(false);
        setOver(tooMany(o.value));
        setHeight(room());
        setAll(all);
        setField(o);
      });
      box.current!.focus({ preventScroll: true });
      box.current!.setSelectionRange(o.value.length, o.value.length);
    };
    setOpener(open);
    const tap = (e: MouseEvent) => {
      const el = under(e);
      if (!el || el.matches(":disabled, :read-only")) return;
      e.preventDefault();
      const was = asks(el);
      const line = el.tagName === "INPUT";
      open([
        {
          asks: was,
          value: el.value,
          line,
          done: "Done",
          box: { placeholder: el.placeholder, numeric: el.type === "number" },
          // the card may have changed while the sheet was open
          put: (text) => {
            if (!el.isConnected || asks(el) !== was) return false;
            if (text !== el.value) write(el, line ? text.trim().replace(/\s*\n\s*/g, " ") : text);
            return true;
          },
        },
      ]);
    };
    addEventListener("pointerdown", point, true);
    addEventListener("mousedown", press, true);
    addEventListener("click", tap, true);
    return () => {
      removeEventListener("pointerdown", point, true);
      removeEventListener("mousedown", press, true);
      removeEventListener("click", tap, true);
      setOpener(null);
    };
  }, []);

  useLayoutEffect(() => {
    if (!field) return;
    const page = document.getElementById("root");
    page?.toggleAttribute("inert", true);
    // only a turned phone: a frame that gets shorter makes room for the keyboard by itself
    let width = innerWidth;
    const turned = () => {
      if (innerWidth !== width) setHeight(room());
      width = innerWidth;
    };
    addEventListener("resize", turned);
    return () => {
      page?.toggleAttribute("inert", false);
      removeEventListener("resize", turned);
    };
  }, [field]);

  if (!field) return null;
  const { line, box: was = {} } = field;
  const close = () => setField(null);
  const pick = (o: Open) => {
    const el = box.current!;
    // what was typed stays; only text the other question started with gives way
    if (el.value === field.value) el.value = o.value;
    setField(o);
    setOver(tooMany(el.value));
    // in the same tap, or iOS puts its keyboard away
    el.focus({ preventScroll: true });
  };
  // a draft may be too long still: only what goes out from here waits
  const held = !!field.sends && !!over;
  const done = () => !held && (field.put(box.current!.value) ? close() : setGone(true));
  const key = (e: KeyboardEvent) => {
    e.stopPropagation();
    if (e.key === "Escape") close();
    if (e.key === "Enter" && !e.nativeEvent.isComposing && (line || e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      if (!e.repeat) done();
    }
  };
  return createPortal(
    <div data-sheet className="fixed inset-0 z-50 touch-none bg-black/60" onKeyDown={key}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={field.asks}
        style={{ height }}
        className="float-control mx-auto grid max-h-full min-h-[118px] max-w-2xl landscape:max-w-3xl grid-cols-[auto_1fr_auto] grid-rows-[auto_auto_1fr] items-center gap-2 rounded-b-xl border-t-0 p-2 landscape:grid-rows-[auto_1fr]"
      >
        <Button onClick={close}>Cancel</Button>
        <Button main className="col-start-3" disabled={held} onClick={done}>
          {field.done}
        </Button>
        <div className="col-span-3 row-start-2 grid min-w-0 gap-2 px-1 text-note landscape:col-span-1 landscape:col-start-2 landscape:row-start-1 landscape:flex landscape:items-center">
          {all.length > 1 && (
            <Switch name="sheet-about" label="What your question is about" options={all.map((o) => ({ label: o.about!, on: o === field, pick: () => pick(o) }))} />
          )}
          <div className={clsx("min-w-0 flex-1 items-center gap-2", gone || over ? "hidden" : "flex", all.length > 1 && "min-h-11")}>
            <p className="m-0 line-clamp-3 min-w-0 flex-1 text-sm font-medium text-text-primary landscape:line-clamp-2">{field.asks}</p>
            {field.link && (
              <Button
                small
                className="border-transparent! bg-transparent! text-text-secondary!"
                onClick={() => {
                  close();
                  field.link!.go();
                }}
              >
                {field.link.label}
              </Button>
            )}
          </div>
          {!!over && (
            <p role="alert" data-too-long className="m-0 text-status-error-text">
              {overLine(over)}
            </p>
          )}
          {gone && <Note className="text-status-error-text">This field is no longer on the page. Copy your text, then press Cancel.</Note>}
        </div>
        <textarea
          ref={box}
          defaultValue={field.value}
          onInput={(e) => setOver(tooMany(e.currentTarget.value))}
          placeholder={was.placeholder}
          inputMode={was.numeric ? "numeric" : undefined}
          enterKeyHint={line ? "done" : undefined}
          aria-label={field.asks}
          className={clsx(FIELD, "col-span-3 h-full min-h-0! touch-pan-y resize-none! overscroll-contain")}
        />
      </div>
    </div>,
    document.body,
  );
}

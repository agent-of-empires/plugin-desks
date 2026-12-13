// A phone's note: a sheet pinned to the top of the frame, over a dimmed backdrop. The desk is a
// sandboxed frame in aoe's dashboard, and an on-screen keyboard resizes the top window, which
// the frame cannot see; so nothing here sits in the frame's bottom half, where a keyboard of any
// height would cover it. The header holds the buttons, above the text. The text is the card's
// note draft as the inline note keeps it: closing in any way keeps it.
//
// iOS raises its keyboard only for a focus() made inside the tap's own handler, so the sheet is
// mounted while closed (invisible and hidden from assistive tech) and the tap that opens it
// focuses its field first (Cards.tsx openSheet), before anything renders.
import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Button } from "./ui";

export function NoteSheet({
  open,
  title,
  heading,
  sub,
  label,
  value,
  placeholder,
  noteKey,
  onChange,
  onClose,
  action,
}: {
  open: boolean;
  /** the dialog's name: which card and which action the note goes with */
  title: string;
  /** what the header shows of it: short enough for a phone's row, the card's title under it */
  heading: string;
  sub?: string;
  /** the textarea's accessible name */
  label: string;
  value: string;
  placeholder: string;
  /** the card key, as data-note */
  noteKey: string;
  onChange: (text: string) => void;
  onClose: () => void;
  /** the decision the note goes with, which does what its card button does */
  action?: ReactNode;
}) {
  const area = useRef<HTMLTextAreaElement>(null);
  // closing takes the keyboard down with it
  const close = () => {
    area.current?.blur();
    onClose();
  };
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        area.current?.blur();
        onClose();
      }
    };
    addEventListener("keydown", key, true);
    return () => removeEventListener("keydown", key, true);
  }, [open, onClose]);
  return createPortal(
    <div
      className={open ? "fixed inset-0 z-50" : "pointer-events-none fixed inset-x-0 top-0 -z-10 opacity-0"}
      aria-hidden={open ? undefined : true}
      data-note-sheet={open ? "open" : "closed"}
    >
      {open && <div className="absolute inset-0 bg-black/45" onClick={close} aria-hidden />}
      <div
        role={open ? "dialog" : undefined}
        aria-modal={open || undefined}
        aria-label={title}
        className="float-control absolute inset-x-0 top-0 rounded-b-[20px] border-t-0 px-3 pt-[calc(0.5rem+env(safe-area-inset-top,0px))] pb-3"
        // the action closes the sheet; the card shows what it did
        onClickCapture={(e) => {
          if ((e.target as Element).closest("[data-sheet-action] button")) setTimeout(close);
        }}
      >
        {/* closed, only the field is here (the same node, so the focus the tap gave it stays) */}
        {open && (
          <div className="mb-2 flex items-center gap-2">
            <Button onClick={close} className="flex-none">
              Cancel
            </Button>
            <h2 className="m-0 min-w-0 flex-1 text-center leading-tight">
              <span className="block truncate text-[13px] font-medium text-text-primary">{heading}</span>
              {sub && <span className="block truncate text-[11px] font-normal text-text-secondary">{sub}</span>}
            </h2>
            {action && (
              <span data-sheet-action className="flex-none">
                {action}
              </span>
            )}
            <Button main={!action} tone="say" onClick={close} className="flex-none" data-sheet-done>
              Done
            </Button>
          </div>
        )}
        <textarea
          ref={area}
          value={value}
          tabIndex={open ? undefined : -1}
          data-note-sheet-field={noteKey}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          aria-label={label}
          data-note={noteKey}
          // about 30% of the frame, at least six lines; longer text scrolls inside
          style={{ height: "max(30vh, 10rem)" }}
          className="block w-full resize-none overflow-y-auto overscroll-contain rounded-lg border border-surface-700 bg-surface-850 px-3 py-2 text-base leading-6 text-text-primary placeholder:text-text-dim focus-visible:outline-2 focus-visible:outline-accent-500"
        />
      </div>
    </div>,
    document.body,
  );
}

// A message to every desk that is on, written on All, and which of them were given the last one (desk_core/to_all.py).
import clsx from "clsx";
import { Megaphone } from "lucide-react";
import { useRef, useState } from "react";
import { age, arr, tooMany } from "../model";
import type { DeskRow } from "../types";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { Button, FIELD, Msg, TooLong } from "./ui";

const NAMED = 4;
/** "Build desk, Docs desk +2": `more`: how many there are beside the rows. */
const names = (rows: DeskRow[], more = 0) => {
  const rest = rows.length - NAMED + more;
  return [rows.slice(0, NAMED).map((r) => r.title).join(", "), ...(rest > 0 ? [`+${rest}`] : [])].filter(Boolean).join(" ");
};
const SAYS = [
  ["waits", "Not read yet"],
  ["paused", "Paused, gets it on resume"],
  ["off", "Off, gets it when turned on"],
] as const;
const LINE = "m-0 text-xs text-text-secondary";

export function MessageAll({ d, className }: { d: Desk; className?: string }) {
  const phone = usePhone();
  const button = useRef<HTMLButtonElement>(null);
  const { desks } = d.s;
  // the box takes the focus from the click that opens it, never when it comes back with All or opens to say why a send failed
  const [clicked, setClicked] = useState(false);
  const { open, text, sending, why, held } = d.s.toAll;
  if (!desks) return null;
  const rows = arr(desks.rows);
  const on = desks.on ?? 0;
  const off = rows.filter((r) => r.state === "off" || r.state === "held");
  const paused = rows.filter((r) => r.paused);
  const set = (is: Partial<typeof d.s.toAll>) => d.dispatch({ type: "toAll", is });
  const cant = d.ro || !d.s.connected || !on || !text.trim() || !!tooMany(text);
  const close = () => {
    setClicked(false);
    set({ open: false });
    button.current?.focus();
  };
  const send = async () => {
    if (cant || sending || !(await d.messageAll())) return;
    if (document.activeElement === document.body) button.current?.focus();
  };
  const last = desks.message;
  const ago = age(last?.at);
  const read = rows.filter((r) => r.told === "read");
  const shown = rows.filter((r) => r.told).length;
  return (
    <section aria-label="Message to all desks" className={clsx("grid gap-2", className)}>
      <Button ref={button} small aria-expanded={open} disabled={d.ro} onClick={() => {
          setClicked(!open);
          set({ open: !open });
        }} className="justify-self-start">
        <Megaphone size={14} aria-hidden />
        Message all desks
      </Button>
      {open && !d.ro && (
        <div
          data-ask-about
          data-message-all
          className="grid gap-2"
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
              e.preventDefault();
              if (!e.repeat) void send();
            } else if (e.key === "Escape") {
              e.stopPropagation();
              close();
            }
          }}
        >
          <textarea
            autoFocus={clicked && !phone}
            value={text}
            rows={3}
            readOnly={sending || held}
            onChange={(e) => set({ text: e.target.value })}
            aria-label="Your message to all desks"
            placeholder="A message for every desk"
            className={clsx(FIELD, "font-[inherit]")}
          />
          <TooLong text={text} />
          <p className={LINE}>Goes out once. A desk answers with a card only if you ask something.</p>
          {on < desks.total && <p className={LINE}>{`Not on, won't get it: ${names(off, desks.total - on - off.length)}`}</p>}
          {paused.length > 0 && <p className={LINE}>{`Paused, gets it on resume: ${names(paused)}`}</p>}
          {why && (
            <div role="alert">
              <Msg>{why}</Msg>
            </div>
          )}
          <span className="flex flex-wrap gap-2">
            <Button small main disabled={cant} pending={sending ? "sending" : false} onClick={() => void send()}>
              {on ? `Send to ${on} desk${on === 1 ? "" : "s"}` : "No desk is on"}
            </Button>
            <Button small onClick={close}>
              Close
            </Button>
          </span>
        </div>
      )}
      {last && (
        <div role="status" data-last-message className="grid min-w-0 gap-0.5">
          <p title={last.text} className={clsx(LINE, "truncate")}>
            {`Last message, ${ago === "0m" ? "just now" : `${ago} ago`}: ${last.text}`}
          </p>
          {read.length > 0 && <p className={LINE}>{read.length === last.n && last.n > 1 ? `Read by all ${last.n} desks` : `Read: ${names(read)}`}</p>}
          {SAYS.map(([told, says]) => {
            const of = rows.filter((r) => r.told === told);
            return of.length > 0 && <p key={told} className={LINE}>{`${says}: ${names(of)}`}</p>;
          })}
          {shown < last.n && <p className={LINE}>{`${last.n - shown} more on the rest of the list`}</p>}
        </div>
      )}
    </section>
  );
}

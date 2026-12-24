// A message to the desks, from one quiet button on All: its sheet has the text, the desks that get it, and which of them
// were given the last one (desk_core/broadcast.py).
import clsx from "clsx";
import { Check, Megaphone } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { age, arr, DESK_WORDS, tooMany } from "../model";
import { useSendTo, useSpeech } from "../speech";
import type { DeskRow } from "../types";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { SpokenField, SpokenProblem } from "./SpokenField";
import { DeskIcon } from "./Tabs";
import { Button, Msg, Popover, TooLong } from "./ui";

const NAMED = 4;
const names = (rows: DeskRow[]) =>
  rows.slice(0, NAMED).map((r) => r.title).join(", ") + (rows.length > NAMED ? ` +${rows.length - NAMED}` : "");
const SAYS = [
  ["read", "Read"],
  ["waits", "Not read yet"],
  ["paused", "Paused, gets it on resume"],
  ["off", "Off, gets it when turned on"],
] as const;
const LINE = "m-0 text-xs text-text-secondary";
const isOn = (r: DeskRow) => r.state !== "off" && r.state !== "held";
const count = (n: number) => `${n} desk${n === 1 ? "" : "s"}`;
const SENT_MS = 6000;
const FIELD = "broadcast";

export function MessageDesks({ d, top }: { d: Desk; top?: boolean }) {
  const phone = usePhone();
  const speech = useSpeech(FIELD);
  const button = useRef<HTMLButtonElement>(null);
  const { text, sending, why, held, desks: was, sent, done } = d.s.broadcast;
  // open until the message it was opened for has gone out
  const [openAt, setOpenAt] = useState<number | null>(null);
  const open = openAt === done;
  const [skip, setSkip] = useState<string[]>([]);
  const close = useCallback(() => setOpenAt(null), []);
  const box = useRef<HTMLDivElement>(null);
  const wasOpen = useRef(false); // until it is closed by hand: what closes it as sent leaves it
  useEffect(() => void (wasOpen.current = openAt !== null), [openAt]);
  const { dispatch } = d;
  useEffect(() => {
    if (!sent) return;
    const t = setTimeout(() => dispatch({ type: "broadcast", is: { sent: 0 } }), SENT_MS);
    return () => clearTimeout(t);
  }, [sent, done, dispatch]);
  const { desks } = d.s;
  const rows = arr(desks?.rows);
  const chosen = rows.filter((r) => isOn(r) && !skip.includes(r.id)).map((r) => r.id);
  const locked = sending || held;
  const to = locked ? was : chosen;
  const cant = d.ro || speech.busy || !d.s.connected || !to.length || !text.trim() || !!tooMany(text);
  const start = () => {
    // every desk again, but for one that did not go out
    setSkip(was.length ? rows.filter((r) => !was.includes(r.id)).map((r) => r.id) : []);
    setOpenAt(done);
  };
  const send = async () => {
    if (cant || sending) return;
    // the ticks and the button it may be on take no focus meanwhile; one outside the page keeps it
    if (document.hasFocus()) box.current?.focus({ preventScroll: true });
    await d.messageDesks(to);
    if (wasOpen.current && document.activeElement === document.body) button.current?.focus({ preventScroll: true });
  };
  const sendSpoken = useSendTo(to.join(), () => void send());
  if (!desks) return null;
  const last = desks.message;
  const ago = age(last?.at);
  const listed = rows.filter((r) => r.told).length;
  const failed = !!why && !open;
  const says = failed ? (held ? "No answer yet" : "Not sent") : sent ? `Sent to ${count(sent)}` : "";
  return (
    <>
      <Button
        ref={button}
        small
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={says ? `Message desks: ${says}` : "Message desks"}
        title="Message desks"
        disabled={d.ro}
        onClick={() => (open ? close() : start())}
        className={clsx("flex-none border-transparent! bg-transparent!", failed ? "text-status-error-text!" : "text-text-secondary! hover:text-text-primary!")}
      >
        {sent && !failed ? <Check size={14} aria-hidden /> : <Megaphone size={14} aria-hidden />}
        {says || (!phone && "Message desks")}
      </Button>
      <span role="status" className="sr-only">
        {says}
      </span>
      <Popover anchor={button} open={open} onClose={close} label="Message desks" align="start" top={top} className="w-[24rem]">
        <div
          ref={box}
          data-message-desks
          // a click on its words keeps the focus, and so Ctrl+Enter, in here
          tabIndex={-1}
          className="scroll-box grid min-h-0 gap-2.5 p-3 outline-none"
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
              e.preventDefault();
              if (!e.repeat) void send();
            }
          }}
        >
          <SpokenField
            field={FIELD}
            spoken={!locked}
            onSend={sendSpoken}
            autoFocus={!phone}
            value={text}
            rows={3}
            readOnly={locked}
            // emptied: what did not go out is given up
            put={(text) => dispatch({ type: "broadcast", is: text.trim() ? { text } : { text, why: "", desks: [], out: null } })}
            aria-label="Your message to the desks"
            placeholder="A message for these desks"
            className="font-[inherit]"
          />
          <SpokenProblem field={FIELD} />
          <TooLong text={text} />
          <div role="group" aria-label="Desks that get it">
            {rows.map((r) => (
              <label key={r.id} className={clsx("flex min-h-8 items-center gap-2.5 tap:min-h-11", isOn(r) ? "cursor-pointer" : "text-text-muted")}>
                <input
                  type="checkbox"
                  checked={to.includes(r.id)}
                  disabled={!isOn(r) || locked}
                  onChange={(e) => setSkip(e.target.checked ? skip.filter((id) => id !== r.id) : [...skip, r.id])}
                  className="size-4 flex-none accent-brand-500 tap:size-5"
                />
                <DeskIcon name={r.icon} size={13} className="flex-none text-text-secondary" />
                <span className="min-w-0 truncate">{r.title}</span>
                <span className="ml-auto flex-none text-xs text-text-secondary">
                  {!isOn(r) ? DESK_WORDS[r.state!].word : r.paused ? "Paused, gets it on resume" : ""}
                </span>
              </label>
            ))}
            {rows.length < desks.total && <p className={LINE}>{`${count(desks.total - rows.length)} more, not in this part of the list, won't get it.`}</p>}
          </div>
          {why && (
            <div role="alert">
              <Msg>{why}</Msg>
            </div>
          )}
          <span className="flex items-center gap-2">
            <Button small main disabled={cant} pending={sending ? "sending" : false} onClick={() => void send()}>
              {`Send to ${count(to.length)}`}
            </Button>
            <Button
              small
              onClick={() => {
                close();
                button.current?.focus({ preventScroll: true });
              }}
            >
              Close
            </Button>
          </span>
          <p className={LINE}>A desk answers with a card only if you ask something.</p>
          {last && (
            <div data-last-message className="grid min-w-0 gap-0.5 border-t border-surface-700 pt-2">
              <p title={last.text} className={clsx(LINE, "truncate")}>
                {`Last message, ${ago === "0m" ? "just now" : `${ago} ago`}: ${last.text}`}
              </p>
              {SAYS.map(([told, word]) => {
                const of = rows.filter((r) => r.told === told);
                return of.length > 0 && <p key={told} className={LINE}>{`${word}: ${names(of)}`}</p>;
              })}
              {listed < last.n && <p className={LINE}>{`${count(last.n - listed)} more, not in this part of the list`}</p>}
            </div>
          )}
        </div>
      </Popover>
    </>
  );
}

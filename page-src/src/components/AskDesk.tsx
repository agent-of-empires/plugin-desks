// A question to a desk's orchestrator that is about no card: its answer comes back as a card on that desk (worker.py,
// ask_desk). On a desktop a box under the button, on a phone the text sheet.
import clsx from "clsx";
import { useEffect, useRef } from "react";
import { askOf, inAll, SEND_KEYS, tooMany } from "../model";
import type { Desk } from "../useDesk";
import { useCloseSent } from "../useAsk";
import { useSpeech } from "../speech";
import { askBox } from "../drafts";
import { useAttached } from "../useAttached";
import { SpokenField, SpokenProblem } from "./SpokenField";
import { Button, TooLong } from "./ui";

/** The box itself, while it is open. */
export function AskBox({ d, desk, close, className }: { d: Desk; desk: string; close: () => void; className?: string }) {
  const { name, text } = askOf(d.s, desk);
  const key = `askdesk:${desk}`;
  const sending = !!d.s.busy[key];
  const done = useCloseSent(close);
  const speech = useSpeech(key);
  const type = (t: string) => d.dispatch({ type: "typed", desk, text: t });
  const attach = { files: d.files, box: askBox(desk) };
  const { any, waits } = useAttached(d.files, attach.box);
  const root = useRef<HTMLDivElement>(null);
  // the desks can be at the foot of a long column: Send stays in sight as the box opens and as it grows
  useEffect(() => void root.current?.scrollIntoView?.({ block: "nearest" }), [text]);
  const send = async () => {
    if ((text.trim() || any) && !waits && !tooMany(text) && !sending && !speech.busy) done(await d.askDesk(desk, text.trim()));
  };
  return (
    <div ref={root} data-ask-about data-ask-desk={desk} className={clsx("grid gap-2", className)}>
      <SpokenField
        field={key}
        put={type}
        attach={attach}
        onSend={() => void send()}
        autoFocus
        value={text}
        rows={5}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            if (!e.repeat) void send();
          } else if (e.key === "Escape") {
            e.stopPropagation();
            close();
          }
        }}
        aria-label={`Your question to the ${name}`}
        // room for a long question; under it the files and the buttons stay in sight
        className="max-h-[clamp(4rem,calc(100vh-20rem),24rem)]! font-[inherit]"
        foot={
          <>
            <Button small onClick={close}>
              Cancel
            </Button>
            <Button small main disabled={!(text.trim() || any) || waits || !!tooMany(text) || sending || speech.busy} onClick={() => void send()}>
              Send <kbd aria-hidden className="font-[inherit] text-xs opacity-75 @max-[17rem]:hidden">{SEND_KEYS}</kbd>
            </Button>
          </>
        }
      />
      <SpokenProblem field={key} />
      <TooLong text={text} />
    </div>
  );
}

/** What became of the last question to the desk: why it was not sent, or what it waits for. That it was sent is only said
 *  aloud: its row in the list shows it. */
export function AskSaid({ d, desk, className }: { d: Desk; desk: string; className?: string }) {
  const { name, refused, sent, waits } = askOf(d.s, desk);
  // over another desk's card it says whose it is
  const whose = inAll(d.s) && desk !== d.s.desk ? `${name}: ` : "";
  if (!refused && !sent) return null;
  if (!refused && !waits)
    return (
      <p role="status" className="sr-only">
        Sent.
      </p>
    );
  return (
    <p role={refused ? "alert" : "status"} className={clsx("m-0 text-xs", refused ? "text-status-error-text" : "text-text-secondary", className)}>
      {refused ? whose + refused : <><span className="sr-only">Sent. </span>{waits}</>}
    </p>
  );
}

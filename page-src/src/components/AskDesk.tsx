// A question to a desk's orchestrator that is about no card: its answer comes back as a card on that desk (worker.py,
// ask_desk). On a desktop a box under the button, on a phone the text sheet.
import clsx from "clsx";
import type { ReactNode } from "react";
import { askOf, inAll, tooMany } from "../model";
import type { Desk } from "../useDesk";
import { ASK_HINT, useCloseSent } from "../useAsk";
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
  const send = async () => {
    if ((text.trim() || any) && !waits && !tooMany(text) && !sending && !speech.busy) done(await d.askDesk(desk, text.trim()));
  };
  return (
    <div data-ask-about data-ask-desk={desk} className={clsx("grid gap-2", className)}>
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
        placeholder={ASK_HINT}
        // room for a long question; under it the files and the buttons stay in sight
        className="max-h-[clamp(4rem,calc(100vh-20rem),24rem)]! font-[inherit]"
      />
      <SpokenProblem field={key} />
      <TooLong text={text} />
      <span className="flex flex-wrap items-center gap-2">
        <Button small main disabled={!(text.trim() || any) || waits || !!tooMany(text) || sending || speech.busy} onClick={() => void send()}>
          Send
        </Button>
        <Button small onClick={close}>
          Cancel
        </Button>
      </span>
    </div>
  );
}

/** What became of the last question to the desk: sent, or why not. */
export function AskSaid({ d, desk, className }: { d: Desk; desk: string; className?: string }) {
  const { name, refused, sent, waits } = askOf(d.s, desk);
  // over another desk's card it says whose it is
  const whose = inAll(d.s) && desk !== d.s.desk ? `${name}: ` : "";
  if (!refused && !sent) return null;
  const line = (role: "alert" | "status", tone: string, text: ReactNode) => (
    <p role={role} className={clsx("m-0 text-xs", tone, className)}>
      {text}
    </p>
  );
  return refused ? line("alert", "text-status-error-text", whose + refused) : line("status", "text-text-secondary", `Sent. ${waits || "The answer comes back as a card on this desk."}`);
}

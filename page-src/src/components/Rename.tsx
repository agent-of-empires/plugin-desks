// Another name for a desk, typed in place of its Name row. Only the name changes.
import { useRef, useState } from "react";
import { arr, tooMany } from "../model";
import { NAME_MAX, type, typed } from "../newDesk";
import { openSheet } from "../sheet";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { Button, FIELD, Msg, TooLong } from "./ui";

/** `start` opens it, on a phone as the sheet with the keyboard in the same tap; `box` is the field while there is one.
 *  What is typed is a draft of the desk's, so it outlives the page. */
export function useRename(d: Desk, id: string, title: string) {
  const phone = usePhone();
  const draft = typed(d, "rename");
  // open with the name as it is, or with what was typed since, also nothing
  const [open, setOpen] = useState<"asis" | "typed" | null>(null);
  const text = draft || (open === "asis" ? title : "");
  const [sending, setSending] = useState(false);
  const [no, setNo] = useState("");
  const turn = useRef(0); // an answer that comes once its box is closed is not for the next one
  const off = d.ro || !d.s.connected;
  const write = (t: string) => {
    setNo("");
    setOpen("typed");
    type(d, "rename", t, id);
  };
  const stop = () => {
    turn.current++;
    setOpen(null);
    setSending(false);
    type(d, "rename", "", id);
  };
  const save = async (typed: string) => {
    const name = typed.trim().replace(/\s+/g, " ");
    if (!name || tooMany(name, NAME_MAX) || sending || off) return;
    if (name === title) return stop();
    if (arr(d.s.desks?.rows).some((r) => r.id !== id && r.title.toLowerCase() === name.toLowerCase())) return setNo("Another desk has that name.");
    setSending(true);
    const mine = turn.current;
    const why = await d.renameDesk(id, name);
    if (mine !== turn.current) return;
    if (!why) return stop();
    setSending(false);
    setNo(why);
  };
  const start = () => {
    setNo("");
    if (!phone) return setOpen("asis");
    openSheet({
      asks: `Another name for the ${title}`,
      value: title,
      line: true,
      done: "Save",
      put: (t) => {
        write(t);
        void save(t);
        return true;
      },
    });
  };
  const box = (open || draft) && (
    // Ctrl/Cmd+Enter in here is not for the open card's button
    <div data-rename className="grid gap-2 py-3" onKeyDown={(e) => e.key === "Enter" && e.stopPropagation()}>
      <input
        autoFocus={!phone}
        value={text}
        aria-label={`Another name for the ${title}`}
        aria-invalid={!!no}
        onFocus={(e) => e.target.select()}
        onChange={(e) => write(e.target.value)}
        // no form: aoe's frame lets none submit
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.nativeEvent.isComposing) void save(text);
          else if (e.key === "Escape") stop();
        }}
        className={`${FIELD} h-8 min-h-0! tap:h-11`}
      />
      <TooLong text={text} max={NAME_MAX} />
      {no && <Msg>{no}</Msg>}
      <span className="flex gap-2">
        <Button small main onClick={() => void save(text)} pending={sending ? "sending" : false} disabled={off || !text.trim() || !!tooMany(text.trim(), NAME_MAX)}>
          Save
        </Button>
        <Button small onClick={stop}>
          Cancel
        </Button>
      </span>
    </div>
  );
  return { start, box };
}

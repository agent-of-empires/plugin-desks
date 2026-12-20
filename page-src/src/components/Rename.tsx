// Another name for a desk, typed where Rename was clicked: under its tab or in its status menu. Only the name changes.
import { useRef, useState } from "react";
import { arr, tooMany } from "../model";
import { NAME_MAX } from "../newDesk";
import { openSheet } from "../sheet";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { Button, FIELD, Msg, TooLong } from "./ui";

/** `start` opens it, and on a phone its sheet with the keyboard in the same tap; `box` is the field while it is open. */
export function useRename(d: Desk, id: string, title: string, close: () => void) {
  const phone = usePhone();
  const [text, setText] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [no, setNo] = useState("");
  const turn = useRef(0); // an answer that comes once its box is closed is not for the next one
  const off = d.ro || !d.s.connected;
  const save = async (typed: string) => {
    const name = typed.trim().replace(/\s+/g, " ");
    if (!name || tooMany(name, NAME_MAX) || sending || off) return;
    if (name === title) return close();
    if (arr(d.s.desks?.rows).some((r) => r.id !== id && r.title.toLowerCase() === name.toLowerCase())) return setNo("Another desk has that name.");
    setSending(true);
    const mine = turn.current;
    const why = await d.renameDesk(id, name);
    if (mine !== turn.current) return;
    setSending(false);
    if (why) setNo(why);
    else close();
  };
  const start = () => {
    setNo("");
    setText(title);
    if (phone)
      openSheet({
        asks: `Another name for the ${title}`,
        value: title,
        line: true,
        done: "Save",
        put: (t) => {
          setText(t);
          void save(t);
          return true;
        },
      });
  };
  const box = text !== null && (
    // Ctrl/Cmd+Enter in here is not for the open card's button
    <div data-rename className="grid gap-2 px-2 py-1.5" onKeyDown={(e) => e.key === "Enter" && e.stopPropagation()}>
      <input
        autoFocus={!phone}
        value={text}
        aria-label={`Another name for the ${title}`}
        aria-invalid={!!no}
        onFocus={(e) => e.target.select()}
        onChange={(e) => {
          setNo("");
          setText(e.target.value);
        }}
        // no form: aoe's frame lets none submit
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.nativeEvent.isComposing) void save(text);
        }}
        className={`${FIELD} h-8 min-h-0! tap:h-11`}
      />
      <TooLong text={text} max={NAME_MAX} />
      {no && <Msg>{no}</Msg>}
      <span className="flex gap-2">
        <Button small main onClick={() => void save(text)} pending={sending ? "sending" : false} disabled={off || !text.trim() || !!tooMany(text.trim(), NAME_MAX)}>
          Save
        </Button>
        <Button small onClick={close}>
          Cancel
        </Button>
      </span>
    </div>
  );
  const stop = () => {
    turn.current++;
    setText(null);
    setSending(false);
  };
  return { start, box, stop };
}

import { useEffect, useRef } from "react";
import { askBox } from "./drafts";
import { askOf, type AskAt } from "./model";
import { openSheet } from "./sheet";
import type { Desk } from "./useDesk";
import { useKeepLayout, usePhone } from "./usePhone";

export const ASK_HINT = "Your question. The answer comes back as a card.";

/** For a question's box: keeps the layout it is in, and closes it once its question is sent, unless the box is gone by then: another one may be open in its place. */
export function useCloseSent(close: () => void) {
  const here = useRef(false);
  useKeepLayout();
  useEffect(() => {
    here.current = true;
    return () => void (here.current = false);
  }, []);
  return (ok: boolean) => {
    if (ok && here.current) close();
  };
}

/** What the button that asks a desk does: the phone's sheet, or a box; undefined where the desk takes no question (one
 *  not set up, a page that only reads). `toggle`: the box is the caller's own. */
export function useAsk(d: Desk, desk: string, at: AskAt, toggle?: () => void) {
  const phone = usePhone();
  const a = askOf(d.s, desk);
  const box = toggle || (() => d.dispatch({ type: "asking", at: a.open === at ? null : { desk, at } }));
  const sheet = () =>
    openSheet({
      title: a.title,
      asks: `Ask the ${a.name}`,
      value: a.text,
      done: "Send",
      box: { placeholder: ASK_HINT },
      sends: true,
      attach: { files: d.files, box: askBox(desk) },
      keep: (text) => d.dispatch({ type: "typed", desk, text }),
      put: (text) => {
        void d.askDesk(desk, text.trim());
        return true;
      },
    });
  return { ...a, act: a.asks ? (phone ? sheet : box) : undefined };
}

import { useEffect, useRef } from "react";
import { askOf, ELSE, type AskAt } from "./model";
import { openSheet, type Question } from "./sheet";
import type { Desk } from "./useDesk";
import { usePhone } from "./usePhone";

/** Closes a question's box once its question is sent, unless the box is gone by then: another one may be open in its place. */
export function useCloseSent(close: () => void) {
  const here = useRef(false);
  useEffect(() => {
    here.current = true;
    return () => void (here.current = false);
  }, []);
  return (ok: boolean) => {
    if (ok && here.current) close();
  };
}

/** What the button of a desk does: ask, or open the session where nothing can be asked (a desk not set up, a page that
 *  only reads); undefined: neither. `question`: what the phone's sheet asks, for one that asks more. `toggle`: the box is the caller's own. */
export function useAsk(d: Desk, desk: string, at: AskAt, toggle?: () => void) {
  const phone = usePhone();
  const a = askOf(d.s, desk);
  const orch = a.orch;
  const session = orch ? () => d.openSession(orch) : undefined;
  if (!a.asks) return { ...a, act: session, question: undefined };
  const box = toggle || (() => d.dispatch({ type: "asking", at: a.open === at ? null : { desk, at } }));
  const question: Question = {
    about: ELSE,
    asks: `Ask the ${a.name}. ${a.waits || "The answer comes back as a card."}`,
    value: a.text,
    done: "Send",
    box: { placeholder: "Your question" },
    sends: true,
    link: session && { label: "Open orchestrator", go: session },
    put: (text) => {
      if (text.trim()) void d.askDesk(desk, text.trim());
      return true;
    },
  };
  return { ...a, act: phone ? () => openSheet(question) : box, question };
}

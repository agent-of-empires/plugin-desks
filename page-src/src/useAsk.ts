import { ASK_MAX, askOf, type AskAt } from "./model";
import { openSheet } from "./sheet";
import type { Desk } from "./useDesk";
import { usePhone } from "./usePhone";

/** What the button of a desk does: ask, or open the session where nothing can be asked (a desk not set up, a page that
 *  only reads); undefined: neither. `sheet`: the phone's way, for what only a phone shows. `toggle`: the box is the caller's own. */
export function useAsk(d: Desk, desk: string, at: AskAt, toggle?: () => void) {
  const phone = usePhone();
  const a = askOf(d.s, desk);
  const orch = a.orch;
  const session = orch ? () => d.openSession(orch) : undefined;
  if (!a.asks) return { ...a, act: session, sheet: session };
  const box = toggle || (() => d.dispatch({ type: "asking", at: a.open === at ? null : { desk, at } }));
  const sheet = () =>
    openSheet({
      asks: `Ask the ${a.name}. ${a.waits || "The answer comes back as a card."}`,
      value: a.text,
      done: "Send",
      box: { maxLength: ASK_MAX, placeholder: "Your question" },
      link: session && { label: "Open session", go: session },
      put: (text) => {
        if (text.trim()) void d.askDesk(desk, text.trim());
        return true;
      },
    });
  return { ...a, act: phone ? sheet : box, sheet };
}

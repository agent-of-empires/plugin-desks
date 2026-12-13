// React's view of the desk store.
import { useEffect, useMemo, useSyncExternalStore } from "react";
import { entries, groups, selOf } from "./model";
import { fullCard, isReadOnly, type DeskStore } from "./store";
import type { Card } from "./types";

export function useDesk(store: DeskStore) {
  const s = useSyncExternalStore(store.subscribe, store.get);
  // the bridge is an external system: connect while mounted
  useEffect(() => store.start(), [store]);
  const g = useMemo(() => groups(s.payload), [s.payload]);
  const list = useMemo(() => entries(s.payload, s.folded), [s.payload, s.folded]);
  const all = useMemo(() => entries(s.payload), [s.payload]);
  return {
    s,
    g,
    list,
    all,
    sel: selOf(s),
    ro: isReadOnly(s),
    dispatch: store.dispatch,
    full: (key: string): Card | null => fullCard(s, key),
    decide: store.decide,
    openSession: store.openSession,
    bringBack: store.bringBack,
    setPaused: store.setPaused,
    retryOrch: store.retryOrch,
    setFold: store.setFold,
    showVersion: store.showVersion,
    restoreInstructions: store.restoreInstructions,
  };
}

export type Desk = ReturnType<typeof useDesk>;

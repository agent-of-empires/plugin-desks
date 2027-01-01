// React's view of the desk store.
import { useEffect, useMemo, useSyncExternalStore } from "react";
import { entries, groups, selOf } from "./model";
import { fullItem, isReadOnly, type DeskStore } from "./store";
import type { Item } from "./types";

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
    pictures: store.pictures,
    files: store.files,
    full: (key: string): Item | null => fullItem(s, key),
    openDesk: store.openDesk,
    listDesks: store.listDesks,
    changeDesks: store.changeDesks,
    answer: store.answer,
    undo: store.undo,
    undoGiven: store.undoGiven,
    ask: store.ask,
    askDesk: store.askDesk,
    openLabel: store.openLabel,
    answerLabel: store.answerLabel,
    undoLabel: store.undoLabel,
    messageDesks: store.messageDesks,
    openSession: store.openSession,
    panes: store.panes,
    setPaused: store.setPaused,
    setSchedule: store.setSchedule,
    setNotify: store.setNotify,
    setOrchSettings: store.setOrchSettings,
    readChoices: store.readChoices,
    readOmittedDone: store.readOmittedDone,
    setEvery: store.setEvery,
    setOn: store.setOn,
    renameDesk: store.renameDesk,
    moveDesk: store.moveDesk,
    retryOrch: store.retryOrch,
    lookAgain: store.lookAgain,
    startNew: store.startNew,
    addProject: store.addProject,
    setFold: store.setFold,
    setLayout: store.setLayout,
    showVersion: store.showVersion,
    restoreInstructions: store.restoreInstructions,
  };
}

export type Desk = ReturnType<typeof useDesk>;

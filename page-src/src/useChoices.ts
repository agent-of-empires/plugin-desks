import { useEffect, useRef, useState } from "react";
import type { Choices } from "./types";
import type { Desk } from "./useDesk";

/** What aoe offers for `agent`, read as the page opens and asked again while aoe still looks. `probe`: the list of models is
 *  open, so the agent itself is asked too. */
export function useChoices(d: Desk, agent: string, probe: boolean) {
  const [got, setGot] = useState<{ of: string; is: Choices }>();
  const [tries, setTries] = useState(0);
  const last = useRef(0);
  const { desk, connected } = d.s;
  const { readChoices } = d;
  const can = connected && !d.ro;
  useEffect(() => {
    if (!can) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const ask = async (again: boolean) => {
      const is = await readChoices({ choices: desk, agent, probe, again });
      if (!live) return;
      setGot({ of: agent, is });
      if (is.reading) timer = setTimeout(() => void ask(false), 1000);
    };
    void ask(tries !== last.current);
    last.current = tries;
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [can, desk, agent, probe, tries, readChoices]);
  return {
    agents: got?.is.agents ?? ("reading" as const),
    models: got?.of === agent ? got.is.models : ("reading" as const),
    gone: got?.is.gone ?? {},
    base: got?.is.base,
    again: () => setTries((n) => n + 1),
  };
}

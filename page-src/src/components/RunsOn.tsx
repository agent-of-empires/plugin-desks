// Where a desk is added: the agent and model of its orchestrator, and of the session that designs one, in one row.
import { useId, useRef, useState } from "react";
import { agentLists } from "../agentLists";
import { runsOn, type, typed } from "../newDesk";
import { useChoices } from "../useChoices";
import type { Desk } from "../useDesk";
import { useUnsent } from "../useUnsent";
import { Cards } from "./Choose";
import { LABEL, Row } from "./Row";

export function RunsOn({ d, more }: { d: Desk; more: string }) {
  const id = useId();
  const row = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const agent = typed(d, "new:agent");
  const model = typed(d, "new:model");
  const got = useChoices(d, agent, open);
  const glob = got.base ?? { agent: "", model: "" };
  const lists = agentLists(got, { agent, model }, glob);
  const off = d.ro || !d.s.connected;
  const plain = agent || glob.agent;
  useUnsent(Object.keys(runsOn(d)).length > 0);
  const name = lists.model.options.find((m) => m.value === model)?.name ?? model;
  return (
    <div data-runs-on className="border-y border-surface-700/70" onKeyDown={(e) => open && e.key === "Escape" && (e.stopPropagation(), setOpen(false), row.current?.focus())}>
      <Row
        ref={row}
        label="Agent"
        more={
          <>
            {more}
            {[lists.cant, lists.unlisted].map((x) => x && <span key={x} className="block text-status-warning">{x}</span>)}
          </>
        }
        value={model ? `${plain || "Default"} · ${name}` : agent || (got.agents === "reading" ? "Default" : lists.agent.blank.name)}
        open={open}
        controls={id}
        disabled={off}
        onClick={() => setOpen(!open)}
      />
      {open && (
        <div id={id} className="grid gap-4 pb-4">
          <Cards
            {...lists.agent}
            disabled={off}
            pick={(v) => {
              if (v === agent) return;
              type(d, "new:agent", v);
              type(d, "new:model", ""); // another agent has other models
            }}
          />
          <div className="grid gap-2">
            <span className={LABEL}>{plain ? `Model of ${plain}` : "Model"}</span>
            <Cards key={plain} {...lists.model} disabled={off} pick={(v) => type(d, "new:model", v)} />
          </div>
        </div>
      )}
    </div>
  );
}

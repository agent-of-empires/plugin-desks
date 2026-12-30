import type { List, Option } from "./components/Choose";
import type { Listed } from "./types";
import type { useChoices } from "./useChoices";

const listOf = <T,>(x: Listed<T>, option: (x: T) => Option) => (Array.isArray(x) ? x.map(option) : []);

/** The two lists an orchestrator's agent and model are chosen from. `glob`: the ones of aoe's settings, "" while they aren't known; `saved`: the desk's own.
 *  agent_and_model() in places.py has the same for the terminal. */
export function agentLists(
  lists: ReturnType<typeof useChoices>,
  { agent, model }: { agent: string; model: string },
  glob: { agent: string; model?: string },
  saved = { agent: "", model: "" },
) {
  const plain = agent || glob.agent;
  const shared = agent ? "" : glob.model;
  const agents = listOf(lists.agents, (a): Option => ({ value: a.id, name: a.id, mark: a.custom ? "Custom" : a.deprecated ? "Deprecated" : undefined }));
  const marked = (x: string) => ({ mark: lists.gone[x]?.mark, bad: lists.gone[x]?.mark === "Not installed" });
  for (const x of new Set([agent, saved.agent])) if (x && lists.gone[x]) agents.unshift({ value: x, name: x, ...marked(x) });
  const models = listOf(lists.models, (m): Option => ({ value: m.id, name: m.name }));
  return {
    agent: {
      plural: "agents",
      value: agent,
      blank: { value: "", name: glob.agent ? `Default: ${glob.agent}` : "Default", ...marked(glob.agent) },
      saved: saved.agent,
      listed: lists.agents,
      options: agents,
      none: "No agents installed",
      free: "The agent's name in aoe",
      again: lists.again,
    } satisfies Omit<List, "pick">,
    model: {
      plural: "models",
      value: model,
      blank: { value: "", name: plain ? `Default: ${shared ? (models.find((m) => m.value === shared)?.name ?? shared) : "the agent's own"}` : "Default" },
      saved: agent === saved.agent ? saved.model : "",
      listed: lists.models,
      options: models,
      none: `aoe has no list of models for ${plain}.`,
      later:
        lists.models === "unasked"
          ? `aoe could not ask ${plain} for its models. Open this list again in a few minutes.`
          : `aoe has no models for ${plain} yet: it learns them when ${plain} first runs in the structured view.`,
      free: `The model's name as ${plain || "the agent"} takes it`,
      again: lists.again,
    } satisfies Omit<List, "pick">,
    /** why the agent can't be used */
    cant: lists.gone[plain]?.why,
    unlisted:
      model && models.length > 0 && !models.some((m) => m.value === model)
        ? `${model} is not in aoe's list for ${plain}. Choose another model if the orchestrator doesn't start.`
        : "",
  };
}

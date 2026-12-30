// Desks of the maintainer's own: the form that asks the designer for one, and its draft to approve, change or
// drop. Nothing it drafts runs before it is approved.
import clsx from "clsx";
import { useState } from "react";
import { ICONS } from "../icons";
import { arr, MANAGE, tooMany } from "../model";
import { NAME_MAX, type, typed } from "../newDesk";
import type { ManageBody, Design, DeskDraft } from "../types";
import type { Desk } from "../useDesk";
import { OpenSession } from "./OpenSession";
import { RunsOn } from "./RunsOn";
import { DeskIcon } from "./Tabs";
import { SpokenField, SpokenProblem } from "./SpokenField";
import { Button, Chip, FIELD, Fold, Msg, Note, TooLong } from "./ui";
import { useSpeech } from "../speech";

const LINE = clsx(FIELD, "h-9 min-h-0! tap:h-11");
/** `focus`: it was just opened by a press. */
export function NewDesk({ d, focus }: { d: Desk; focus?: boolean }) {
  const icon = typed(d, "new:icon");
  return (
    <div data-new className="grid gap-3 px-3 pt-1 pb-3">
      <label className="grid gap-1">
        Name
        <input
          autoFocus={focus}
          value={typed(d, "new:name")}
          disabled={d.ro}
          placeholder="Release desk"
          onChange={(e) => type(d, "new:name", e.target.value)}
          className={LINE}
        />
        <TooLong text={typed(d, "new:name")} max={NAME_MAX} />
      </label>
      <div className="grid gap-1">
        <span aria-hidden>What it does for you</span>
        <SpokenField
          field="new:purpose"
          put={(text) => type(d, "new:purpose", text)}
          value={typed(d, "new:purpose")}
          rows={4}
          disabled={d.ro}
          aria-label="What it does for you"
          placeholder="Prepares a release of acme/widgets every other week: collects what was merged, drafts the notes, checks the builds, and asks me before it tags."
        />
        <SpokenProblem field="new:purpose" />
        <TooLong text={typed(d, "new:purpose")} />
      </div>
      <RunsOn d={d} more="Drafts the desk with you, then runs its orchestrator." />
      <fieldset className="m-0 min-w-0 border-0 p-0">
        <legend className="mb-1 p-0">Icon (the designer picks one if you don't)</legend>
        <div className="flex flex-wrap gap-1">
          {Object.keys(ICONS).map((name) => (
            <button
              key={name}
              type="button"
              aria-label={name.replace(/-/g, " ")}
              aria-pressed={icon === name}
              disabled={d.ro}
              onClick={() => type(d, "new:icon", icon === name ? "" : name)}
              className={clsx(
                "grid size-8 cursor-pointer place-items-center rounded-lg border focus-visible:outline-2 focus-visible:outline-accent-500 tap:size-11",
                icon === name
                  ? "border-brand-500 bg-surface-800 text-text-primary"
                  : "border-transparent text-text-secondary hover:bg-surface-800",
              )}
            >
              <DeskIcon name={name} />
            </button>
          ))}
        </div>
      </fieldset>
      <Note className="text-xs">
        A designer session drafts its stages, session briefs and rules from this. You read the draft here and approve it before the desk
        starts.
      </Note>
    </div>
  );
}

/** The change the maintainer asks for to a desk of their own: a design like a new one. */
export function EditDesk({ d, id, title, close }: { d: Desk; id: string; title: string; close: () => void }) {
  const key = `edit:${id}`;
  const note = typed(d, key).trim();
  const { busy: speaking } = useSpeech(key);
  const cant = d.ro || !d.s.connected || !!d.s.busy[MANAGE] || speaking || !note || !!tooMany(note);
  const draft = async () => {
    if (cant || !(await d.changeDesks("design.start", { note }, id))) return;
    type(d, key, "", id); // the page may be on Manage desks by now
    close();
  };
  return (
    <div data-edit className="grid gap-2 pb-3">
      <SpokenField
        field={key}
        put={(text) => type(d, key, text)}
        onSend={() => void draft()}
        hints={[title]}
        value={typed(d, key)}
        rows={3}
        disabled={d.ro}
        aria-label={`What should change on the ${title}`}
        placeholder="What should change? Its name, what it does, its stages, how its sessions work…"
      />
      <SpokenProblem field={key} />
      <TooLong text={note} />
      <Note className="text-xs">Cards, instructions and history stay as they are.</Note>
      <div className="flex gap-2">
        <Button
          small
          main
          disabled={cant}
          onClick={() => void draft()}
        >
          Draft the change
        </Button>
        <Button
          small
          onClick={() => {
            type(d, key, "");
            close();
          }}
        >
          Cancel
        </Button>
      </div>
    </div>
  );
}

const SAYS: Record<Design["state"], [string, "ok" | "warn" | "err" | "none"]> = {
  starting: ["Starting the designer", "none"],
  working: ["The designer is at work", "none"],
  asks: ["The designer's session shows a prompt", "warn"],
  fixing: ["The designer corrects its draft", "none"],
  ready: ["Ready for you", "warn"],
  failed: ["Stopped", "err"],
};

const ROLE: Record<string, string> = { work: "Work session", review: "Review session" };

function Text({ children }: { children: string }) {
  return <div className="font-mono text-xs leading-relaxed wrap-anywhere whitespace-pre-wrap text-text-primary select-text">{children}</div>;
}

function Draft({ d, n, draft }: { d: Desk; n: number; draft: DeskDraft }) {
  const fold = (id: string) => ({
    open: !!d.s.open[`design:${n}:${id}`],
    onToggle: (open: boolean) => d.dispatch({ type: "toggle", key: `design:${n}:${id}`, open }),
  });
  const [ask, rest] = draft.setup;
  return (
    <div data-draft className="grid gap-3">
      <p className="m-0 text-text-primary">{draft.about}</p>
      <div className="flex flex-wrap items-center gap-y-1">
        <span className="mr-2">Stages</span>
        {draft.stages.map((s) => (
          <Chip key={s.id}>{s.label}</Chip>
        ))}
      </div>
      <div>
        {draft.roles.map((r) => (
          <Fold key={r.name} {...fold(r.name)} label={`${ROLE[r.name] || r.name}: what it is told`}>
            <Text>{r.brief || "The orchestrator writes its brief each time."}</Text>
            <Note className="mt-2 text-xs">
              Hands back {r.files.map((f) => f.name).join(", ")}.{r.branch && ` Works on ${r.branch}.`}
            </Note>
          </Fold>
        ))}
        <Fold {...fold("rules")} label="The orchestrator's rules">
          <Text>{draft.rules}</Text>
        </Fold>
        <Fold {...fold("setup")} label="What it asks you first">
          <Text>{ask}</Text>
          {rest && (
            <>
              <Note className="mt-3 mb-1 text-xs">And what its instructions hold after that:</Note>
              <Text>{rest}</Text>
            </>
          )}
        </Fold>
      </div>
    </div>
  );
}

function DesignCard({ d, x, all }: { d: Desk; x: Design; all: ManageBody }) {
  const [sure, setSure] = useState<"redo" | "drop" | null>(null);
  const [word, tone] = SAYS[x.state] || ["", "none"];
  const now = all.design?.n === x.n ? all.design : null;
  const full = now && (d.s.read[x.n] || now);
  const changed = !!now && full?.rev !== now.rev;
  const key = `change:${x.n}`;
  const note = typed(d, key).trim();
  const { busy: speaking } = useSpeech(key);
  const inert = d.ro || !d.s.connected || !!d.s.busy[MANAGE] || speaking;
  const act = (method: string, params = {}) => d.changeDesks(method, { n: x.n, ...params });
  const busy = (method: string) => (d.s.busy[MANAGE]?.action === method ? "sending" : false);
  const cantChange = inert || !note || !!tooMany(note);
  const change = async () => {
    if (!cantChange && (await act("design.change", { text: note }))) type(d, key, "");
  };
  return (
    <li data-design={x.n} className="grid gap-3 px-3 py-3">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
        <DeskIcon name={x.icon} className="text-text-secondary" />
        <span className="min-w-0 flex-1 truncate font-medium text-text-primary">
          {x.title}
          {x.desk && <span className="font-normal text-text-secondary"> · a change</span>}
        </span>
        <Chip tone={tone} className="mr-0">
          {word}
        </Chip>
        {x.session && (
          <OpenSession d={d} id={x.session} label={`Open the designer's session for the ${x.title}`}>
            Session
          </OpenSession>
        )}
      </div>
      {x.why && <Note className="wrap-anywhere">{x.why}</Note>}
      {x.state === "ready" &&
        (full ? (
          <>
            <Draft d={d} n={x.n} draft={full.draft} />
            {changed ? (
              <div className="flex flex-wrap items-center gap-2">
                <Msg>The designer has changed this draft since you opened it. Read it again before you approve it.</Msg>
                <Button small onClick={() => d.dispatch({ type: "reread", n: x.n })}>
                  Show the new draft
                </Button>
              </div>
            ) : (
              full.cut && (
                <Note className="wrap-anywhere">
                  Too long to show whole, so it can't be approved: ask for a shorter one. All of it is in {full.path}.
                </Note>
              )
            )}
            <SpokenField
              field={key}
              put={(text) => type(d, key, text)}
              onSend={() => void change()}
              hints={[x.title]}
              value={typed(d, key)}
              rows={2}
              disabled={d.ro}
              aria-label={`Ask for a change to the ${x.title}`}
              placeholder="Something to change first? Say it here"
            />
            <SpokenProblem field={key} />
            <TooLong text={note} />
          </>
        ) : (
          <div>
            <Button small disabled={inert} onClick={() => void act("design.show")}>
              Read the draft
            </Button>
          </div>
        ))}
      {sure ? (
        <div data-confirm className="grid gap-2">
          <p className="m-0">
            {sure === "redo"
              ? "Start over? This draft goes, its session is archived, and a new designer starts from what you wrote."
              : `Drop it? The draft goes and its session is archived.${x.desk ? " The desk stays as it is." : ""}`}
          </p>
          <div className="flex gap-2">
            <Button small main tone="stop" disabled={inert} onClick={() => void act(`design.${sure}`).then(() => setSure(null))}>
              {sure === "redo" ? "Start over" : "Drop it"}
            </Button>
            <Button small onClick={() => setSure(null)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          {full && x.state === "ready" && (
            <>
              <Button main={!note} disabled={inert || !!note || changed || !!full.cut} pending={busy("design.approve")} onClick={() => void act("design.approve", { rev: full.rev })}>
                {x.desk ? "Change the desk" : "Start the desk"}
              </Button>
              <Button
                main={!!note}
                disabled={cantChange}
                pending={busy("design.change")}
                onClick={() => void change()}
              >
                Ask for the change
              </Button>
            </>
          )}
          {x.state !== "starting" && (
            <Button disabled={inert} onClick={() => setSure("redo")}>
              Start over
            </Button>
          )}
          <Button disabled={inert} onClick={() => setSure("drop")}>
            Drop
          </Button>
        </div>
      )}
    </li>
  );
}

export function Designs({ d, all, className }: { d: Desk; all: ManageBody; className: string }) {
  return (
    <>
      <ul className={className}>
        {arr(all.designs).map((x) => (
          <DesignCard key={x.n} d={d} x={x} all={all} />
        ))}
      </ul>
      {!!all.moreDesigns && <Note>{all.moreDesigns} more come into view once one of these is started or dropped.</Note>}
    </>
  );
}

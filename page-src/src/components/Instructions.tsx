// The Instructions view: the desk instructions, read-only, in place of the cards. The
// orchestrator keeps them: a change is asked for in its session, and it proposes the change,
// which takes effect when the maintainer approves it here.
// The worker publishes the text only while this view is shown (focus "instructions"), so the
// rest of the time the page stays well under the 64 KiB payload cap.
import clsx from "clsx";
import { ChevronLeft, Download, History } from "lucide-react";
import { INSTRUCTIONS, instructionsFile, lastChange, when } from "../model";
import type { Desk } from "../useDesk";
import { Markdown } from "./Markdown";
import { OpenSession } from "./OpenSession";
import { Diff, RulesHistory } from "./RulesHistory";
import { SetUp } from "./SetUp";
import { Button, Label, Msg, Note } from "./ui";

/** Saves the text as a file. */
function save(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  // an iPhone reads it only once the download is confirmed
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function InstructionsView({
  d,
  className,
}: {
  d: Desk;
  className?: string;
}) {
  const { s } = d;
  const ins = s.payload?.instructions;
  const orch = s.payload?.orch?.session;
  const msg = s.msgs[INSTRUCTIONS] || s.payload?.ctx?.msgs?.[INSTRUCTIONS];
  const history = !!s.open["rules:history"];
  const none = !!ins && !ins.text.trim();
  const changed = ins?.shows === "before" ? ins.history?.find((v) => v.id === ins.version?.id) : undefined;
  const prop = ins?.proposed;
  const busy = !!s.busy[INSTRUCTIONS];
  return (
    <main
      aria-label="Instructions"
      className={clsx(
        "card-shadow flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900",
        className,
      )}
    >
      <div className="flex flex-none items-center gap-2 border-b border-surface-700 px-4 py-2 max-sm:px-3">
        <Button small aria-label="Back to this desk" onClick={() => d.dispatch({ type: "page", page: "about" })}>
          <ChevronLeft size={15} aria-hidden />
          This desk
        </Button>
        <div className="min-w-0 flex-1">
          <h2 className="m-0 text-note font-semibold text-text-primary">
            Desk instructions
          </h2>
          <p
            className="m-0 truncate text-xs text-text-secondary"
            title={ins ? lastChange(ins.history?.[0], ins.custom) : undefined}
          >
            {ins ? lastChange(ins.history?.[0], ins.custom) : "Loading…"}
          </p>
        </div>
        {ins && !none && (
          <Button
            small
            aria-label="Download as Markdown"
            title="Download as Markdown"
            onClick={() => save(instructionsFile(s.payload!), ins.text)}
            // where the History has the text's place, there is none on screen to save
            className={clsx("phone:min-w-11 phone:px-1.5", history && !changed && "max-[720px]:hidden")}
          >
            <Download size={13} aria-hidden />
            <span className="phone:hidden">Download</span>
          </Button>
        )}
        <Button
          small
          aria-pressed={history}
          onClick={() => {
            d.dispatch({
              type: "toggle",
              key: "rules:history",
              open: !history,
            });
            if (history) d.showVersion(null);
          }}
          aria-label="History"
          className={clsx(
            "phone:min-w-11 phone:px-1.5",
            history && "border-accent-500/60 bg-surface-700",
          )}
          title="Every change, who made it and why"
        >
          <History size={13} aria-hidden />
          <Label full="History" short="History" />
        </Button>
      </div>
      {!none && (
        <div className="flex flex-none flex-wrap items-center gap-x-3 gap-y-2 border-b border-surface-700 px-4 py-2.5 max-sm:px-3">
          {orch ? (
            <OpenSession
              d={d}
              id={orch}
              main
              label="Change with the orchestrator"
              buttonClass="tap:h-11"
            >
              Change with the orchestrator
            </OpenSession>
          ) : (
            <Button small main disabled>
              Change with the orchestrator
            </Button>
          )}
          <p className="m-0 min-w-0 flex-1 basis-60 text-xs text-text-secondary">
            {orch
              ? "Ask it in its session in plain words; its change shows here for you to approve."
              : "The orchestrator is not running yet; this opens it once it is."}
          </p>
        </div>
      )}
      {msg && (
        <div className="flex-none px-4 pt-2 max-sm:px-3">
          {/^(Restored|Approved|Discarded)/.test(msg) ? <Note>{msg}</Note> : <Msg>{msg}</Msg>}
        </div>
      )}
      {prop && (
        <section
          aria-label="Proposed change"
          className="mx-3 mt-3 flex-none space-y-2 rounded-lg border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-note max-sm:mx-2"
        >
          <p className="m-0">
            <span className="font-medium text-text-primary">Proposed {when(prop.at)}, not in use yet</span>
            <span className="text-text-secondary">
              {" "}
              · {prop.why || "No reason given."} A desk command sent it, which any agent on this machine can run: approve
              only a change you asked for.
            </span>
          </p>
          <Diff text={prop.diff} />
          {prop.cut && (
            <p data-proposal-cut className="m-0 text-text-secondary">
              Too long to show here whole, so it can&apos;t be approved. Discard it and have the orchestrator send it in smaller steps.
            </p>
          )}
          {!d.ro && (
            <div className="flex flex-wrap gap-2">
              {!prop.cut && (
                <Button small main disabled={busy || !s.connected} onClick={() => d.decideProposal(prop.id, true)}>
                  Approve
                </Button>
              )}
              <Button small disabled={busy || !s.connected} onClick={() => d.decideProposal(prop.id, false)}>
                Discard
              </Button>
            </div>
          )}
        </section>
      )}
      <div className="flex min-h-0 flex-1 gap-3 p-3 max-sm:p-2">
        {history && (
          <RulesHistory
            d={d}
            className={clsx("w-[22rem] flex-none max-[720px]:w-full max-[720px]:flex-1", changed && "max-[720px]:hidden")}
          />
        )}
        {none ? (
          <SetUp d={d} className="h-fit flex-1" />
        ) : ins ? (
          <article
            aria-label="Desk instructions"
            className={clsx(
              "scroll-box scroll-end min-h-0 min-w-0 flex-1 px-2 text-sm select-text",
              history && !changed && "max-[720px]:hidden",
            )}
          >
            {changed && (
              <div className="mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-note">
                <p className="m-0 min-w-0 flex-1 basis-48">The text before the change of {when(changed.at)}. Not in use.</p>
                <Button small disabled={!s.connected} onClick={() => d.showVersion(changed.id)}>
                  Back to the change
                </Button>
              </div>
            )}
            <Markdown text={ins.text} />
          </article>
        ) : (
          <Note className="p-2">Loading the instructions…</Note>
        )}
      </div>
    </main>
  );
}

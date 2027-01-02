# The Desks guide (`agent-of-empires.desks`)

An [Agent of Empires](https://agent-of-empires.com/docs/plugin-api/) plugin of **desks** for
GitHub work. Each desk that is on has its own orchestrator (an aoe session, in the terminal view unless you ask for ACP), its own
instructions and its own cards on one page, where the orchestrator asks you in plain words and you answer or
tell it what you want. The orchestrator then does the work with its own `gh`, `git` and `aoe`,
following your `CLAUDE.md`, your skills and the desk instructions. A section on the dashboard
overview lists what needs you across the desks. Every desk is built on one framework,
`desk_core` (see [framework.md](framework.md)).

It comes with two desks, and you can design your own:

- The **Build desk** takes your ideas and GitHub issues to merged pull requests: the **Build
  orchestrator** routes each piece of work through a **work session** that builds it on its own
  branch.
- The **Review desk** brings you the open PRs and issues of your repositories that need you: the
  **Review orchestrator** starts **review sessions**, whose drafts it shows you on cards.

The desk itself writes nothing to GitHub. What needs your answer first, and how anything is
posted, is in each desk's instructions. The starter suggests a Who acts line (the orchestrator
posts, pushes, and merges; sessions do not) and you can edit or delete it. It also suggests:
post only what you approved, as you approved it, and merge, close, push to anyone else's branch
or post anything only after your answer. You change those lines like any other.

## Desks

**Choosing desks.** A new install starts nothing: the *Desks* page asks which desks you want. Tick
the Build desk, the Review desk or both and start them, or design your own. While every desk is still to be set up, **All**
has a card for each, with how many questions its orchestrator asks. **Agent**, above the button, is what their orchestrators run on: the agent
and its model, from the lists of the agents installed here. Left alone, a desk follows the global setting. There is no limit on the number of desks. An install from before this choice keeps both desks, on or off as they were, and is not asked.

**Build your own.** Say what the desk is called and what it does for you, and choose an icon if you like. Which
repositories it works in is the first thing its orchestrator asks you, with your aoe projects to choose from. A *Desk
designer* session (in the sidebar group *Desks*, run on the **Agent** chosen in the form, as the desk's orchestrator is after it) drafts its stages, what
its sessions are told, its orchestrator's rules and the questions it asks you first. Read the draft on the page or in
the terminal, then start the desk, ask for a change, start over or drop it. Nothing runs from a draft before you
approve it. **Change this desk**, on the page of a desk of your own (also while it is off), drafts a change the same way, on the desk's own agent, and keeps its cards, instructions and
history. The Build and Review desks have none: their text comes with the plugin.

**The page.** One page, *Desks*, has every desk (a row in the desktop sidebar under New session and
Search, and in the command palette). It opens on **All**: every card that needs you, from all the desks, the longest
waiting first, after any desk that stopped, or that waits for you to set it up. Answer a card and the next one opens, whatever desk it is from.
Its head says whether anything needs you, and under what waits are the desks, each with what it does in words (*Working on 3*,
*Waiting on 1 Session*) and its jobs. A job has one status and how long it has been in it; press it to open the item. An item from before the desk kept that
time has none until it moves on. Parked items are last, as *Left for now* with the day you were last asked about them, at most three
of a desk. A desk shows up to 24 jobs, as far as there is room for them; *+2 more* opens the desk. *2 done today* opens to the titles and their results. The dots: teal works, amber needs you, grey is idle, hollow is left for now.
On a wide frame the desks are one list, with a job's status beside its title. The card that has waited longest opens by itself beside the page; the arrow keys go from
card to card. The keyboard also takes `j` and `k` for the next and
previous card, `gg` or `G` (or `Cmd`/`Ctrl` with the up and down arrows) for the first and last, `Esc` to close a card on
a phone, close a menu, or leave Instructions, and `?` for the list of shortcuts, where a second `?` goes on to aoe's own; focus follows the card it moves to. With no card open, the
keys `1` to `9` ask a desk's orchestrator something, in the order of the desks; a card
that comes meanwhile opens once your question is sent or cancelled. On a phone, and in a narrow window, each desk is
a box with up to three jobs; while more than four wait, the boxes start folded. On a phone the bar under the card leads back, and
to the previous and the next card.

Each desk on All has *Ask* for a question to its orchestrator (below), and **Orchestrator**, which opens its session; one that stopped has
*Retry* there, and one not set up *Set up*. While a card is open on a wide frame, the desks are under what waits.

**Labels.** The orchestrator can put short labels on a card, in its own words and always in lower case. A label that two cards or
more have is listed above what waits, over all the desks. Open one to see its cards, all ticked: untick what you want to answer by itself,
then press a button. Each button says how many ticked cards have it and answers those; your own words go along, or alone to every ticked
card. A card that comes or changes while the label is open is not ticked. *Undo* takes the whole press back until an orchestrator has read
it, and says which cards were read already.

The desks are tabs in aoe's header, each with how many of its cards need you and an icon when it is off, paused, stopped or not set
up. **Manage desks** on All has a row for each desk, with how many cards need you or else what it is doing. *⋯* there pauses the desk, opens its settings or removes it. A Build or Review desk you don't have is added there, and one of your own; a removed desk is brought back there. With one desk there are no tabs: its page is the overview.

Drag a desk by its line on All, or by its tab, to sort the desks; on a phone, hold it a moment first. The order is the same everywhere, in the terminal view too, and a new desk goes to the end.

A desk's own list says of each job its stage and what goes on, and since when, where the desk knows it; the dots mean what they mean on All. On a desktop the card's buttons stay in view while you
read, and a card with room has what led to it, the updates and the history beside the question.

With no card open, a desktop shows what happened last on the desk, what ended lately and what is set aside, beside the list.

**A desk's own page.** The status at the top of a desk's cards opens it, in the place of the open card: how the desk is and why, its
orchestrator session, its name, notifications, its orchestrator agent and model, and Instructions, *Change this desk*, Turn off, and in
the bar at the foot **Orchestrator** and Pause, or Retry when it stopped. With one desk it also leads to Manage desks. A click on the
status or on a card goes back. **Name** gives any desk another name to read, also the Build and Review desks; its cards, commands,
folder and orchestrator session stay as they are, and the name outlives plugin updates. Each desk keeps its open card, its scroll position and the text you did not send
while you are on another. Two windows can show two desks at once.

The dashboard overview's *Desks* section has a row per desk that needs you, with how many cards wait or why else, and a tap
opens the desk: one that stopped, shows a prompt, waits for your setup answers or can't start is there too. A paused desk stays while
cards wait on it. When no desk needs you, one row says so. The section's title, *Desks*, opens **All**.

**On and off.** **Turn off** is on the desk's page, with a confirm step. A desk that is off starts no orchestrator and no
sessions, its commands refuse with the reason, its page has **Turn on**, and its orchestrator
session and data stay for when it is on again. The choice is kept in the desk's `definition.json`,
next to its `desk.json`. An update from a version with the switches *Build desk on* and *Review
desk on* in the plugin's settings takes their values over once. If a definition can't be read,
that desk alone stops, and its page says what is wrong with which file.

**When aoe shows none of your sessions,** Desks starts no new orchestrators and sends nothing, and a line over the page says so. It
looks again every 30 seconds, or at once with **Look again**, and goes on by itself when they are back. If that finds none, **Start new
ones** beside it starts a new orchestrator for each desk that is on, for when the sessions are really gone; turning one desk off and on does it for that desk.
The work sessions stay with their cards, shown as stopped, and go on there if they come back.

**Going back** to a version of the plugin without desks of your own: turn those desks off first. That version refuses their
commands, while their orchestrators would run on. Their data stays.

**Working hours.** A desk can carry an optional schedule of weekdays and a start and end time (in the machine's timezone). Outside that window the desk is paused by schedule and behaves like a paused desk, reusing the same catch-up refresh when the window opens. A manual pause overrides the schedule; resuming during an off window holds the desk running through that window (`Running until ...`). Set it from the desk's page (*Working hours* row: *Turn on* for Monday-Friday 09:00-17:00, then the weekday checkboxes and start/end time inputs, *Turn off* to disable) or from the terminal view under *This desk*. While schedule-paused, both *Resume* and *Pause* are offered, so the desk can be kept stopped past the next window.

**Removing a desk** (*⋯* on its row under **Manage desks**) asks first. Its orchestrator session is archived, and its folder moves whole to
`removed/` in the plugin's data folder. Open cards wait with it. Work sessions that still run are left running, and no desk
follows them until you bring it back. **Bring back** restores its cards, instructions and history,
and starts a new orchestrator session with the desk's memory.

**Notifications.** *Notifications*, on a desk's page, is off until you turn it on for that desk. Each new card then sends a notification through aoe's push service with the item's title and the card's
first question (else the first one in its body, else how its body begins), at most 140 characters, and a tap opens the
card. A card that replaces another replaces its notification too. Three cards in 10 minutes get one each; the next ones
are gathered for a minute or two into one that says how many wait. The orchestrator's answer to a question you asked
about a card is told at once, up to two in 10 minutes. They all go to every device with
[aoe's push notifications](https://agent-of-empires.com/docs/push-notifications/) on, also while you use aoe, which shows
no toast of its own; without such a device, nothing tells you but the desk's page and its count. This needs aoe plugin
API 54. From API 51 on, an older aoe also shows a toast, and sends nothing while you use it; before that it only shows
the toast.

*When notifications come* has one choice for all desks, under **Manage desks**: right away (at first), every 30 minutes, every hour or
every 2 hours. A desk with its notifications on can have its own instead, under its switch, or follow all desks again. With an interval
nothing is told in between: new cards, answers and late promises wait for the next mark on the clock of the computer aoe runs on (10:00,
10:30), and come as one notification for all desks due then. It says how many cards wait and names the first two, and a tap opens **All**; a
single thing opens itself. What you answered meanwhile is left out, and with nothing new there is none. A mark missed while aoe was not
running is made up for when it is back, and a new interval, or a desk turned on again, counts from then. Cards are on the page at once all the same.

**What each desk has of its own**: its notifications, its orchestrator session (titled by the desk, such as *Build
orchestrator*, in the desk's sidebar group), its brief, instructions and their history, its
batched messages, its Retry, its `<desk>.*` commands and
its page state. **What the desks share**: the disk floors and the GitHub
quota floor. Every desk's sessions count toward the disk check, a desk that is off included.

## The page

```mermaid
flowchart LR
  You -- answers --> P[Desk page]
  You -- new work, questions --> O
  P -- urgent event --> W[Plugin worker<br/>store, record, limits]
  W -- "Desk: 1 answer" --> O[Orchestrator<br/>terminal session]
  O -- desk commands --> W
  O -- gh, git --> GH[GitHub]
  O -- aoe add, aoe send --> S[Sessions<br/>any profile and harness]
  S -- result files --> W
  W -- cards, feeds --> P
```

**Talk to the orchestrator.** Type to it in its own session (**Orchestrator**, beside the status over a desk's cards and on each desk on All): "Fix #7", a link, a question. It can read which card you have open (`viewing` in the
desk's state), so "this one" works. Asking about something else? While a session is open beside the
page, set the switch above the card from *This card* to *Anything else*: it sends nothing, the orchestrator just sees no open card, and
it goes back to *This card* when you open another. A phone has no such switch. If you leave text unsent in its input box, the desk's own
messages wait and the status says so.

**Ask the orchestrator.** *Ask* on a desk where All lists them or beside the status over its cards opens a box for a question about no card. It becomes an item of the desk at
once, first among its jobs on All and with a speech bubble: *You asked · answering · 3m*, then *You asked · answered in a card · 6m*. The orchestrator gives it
a short title. The answer is that item's card, with *Got it* to end it; a reply on the card asks on. For a
long look it may start a session that only reads, without a card first, unless the desk instructions want one. While the
desk is paused or stopped the question waits. A desk that is not set up yet takes none: its orchestrator asks you first, in its session.

**Message all desks.** On **All**, *Message all desks* in the *⋯* beside *Manage desks* opens a box for one message to the
orchestrators: "I'm away until Monday", or a new way of working. Every desk that is on is ticked each time (after a send that failed, the ones you had picked); untick the ones that should not
get it. A paused desk gets it when you resume it, and one that is off can't be picked. A desk answers with a card only if you ask something (one
that is not set up yet answers in its session). The message changes no desk's instructions, and where those say otherwise, they win. The box also
has the last message and which desks read it: *read* says that the orchestrator was given the text, not that it follows it. Only the page sends
one, from a signed-in browser; the terminal view does not.

**Ask about a card.** *Ask about this card* (in the bar under the card; on a phone **Ask**) sends a
question about that card, or about the item's last card when none is open, without answering it. The orchestrator
answers under your question in the card's Updates, and the card stays open. With the desk's notifications on, the
answer is told on your phone too.

**Find a card.** Type a few of its words (its updates count too), one of its numbers, its GitHub address or your own answer into aoe's search (`Cmd+K`, or `Ctrl+K`): it looks through the cards of every desk that is on, also answered ones and, for 14 days, finished ones, and opens the one you choose at that answer, on the page or in the terminal.

**Attach files.** The plus at the lower left of the open box, in a question to the orchestrator, a question about a card and a card's reply, takes up to 4
files of 10 MB each: pictures, PDFs and text files. A reply box shows the plus while you are in it, on a phone
once you tap the box; what is attached stays in sight. On a phone the plus opens the phone's own menu, with the camera; on a desktop you can also
paste a picture into the text or drop files on the box. Tap a picture to see it large. *Send* waits until all files have arrived; one that does not
keeps its place, with *Retry*. A picture is drawn anew before it leaves the browser, at most 4 million pixels, so where it was taken is not in it; of
a moving picture the first frame goes. PDFs and text files go as they are. The orchestrator gets the files with your words once you send them, and
the desk copies them into each session of the item, also one that starts later. When you are signed in,
what you typed and attached and have not sent is kept on the machine that runs aoe, so it is still there when the page loads anew: files for a day, text
for 14 days. Only a signed-in page can read or change it through aoe, not the access link and not `aoe plugin call`. A program that runs as your user outside a sandbox can read it
in the plugin's data folder. Attaching needs a signed-in dashboard too (*Who can answer*). When a new card takes the place of the one you were replying to, also after you answered that one through a label, your words and
files stay under its reply box, with *Use them* and *Remove*. The orchestrator's copy of a sent file goes with its item, 14 days after that ended, and
a desk keeps at most 200 MB of them; the copy in a session's folder stays there. The terminal view takes no files: type a file's path there. Agents are told to
treat a file's text and name as data and to post no file unless you ask; that is a rule for them, not a barrier.

**Dictate.** The microphone in a reply, a question to the orchestrator, a message to the desks, or what you write about a desk of your own types what you
say. aoe records and sends the sound to the Speech server you set up in it (Settings > Speech; without one the microphone opens
that form); the page gets only the text. The row in the box is aoe's own: *Stop* puts in the final text, *Cancel* or Esc brings the old
text back, and the up arrow stops and sends with one press, once the final text is in. It sends the box alone, never one of
a card's buttons, so a card with questions, the form for a new desk, a one-line field and a drafted reply have no arrow. If the final text fails or nothing was
heard, nothing is sent and the words so far stay, with *Try again* until you edit them. A question or a message also waits in its box when another card,
or another choice of desks, is there before the last words. On a phone every field but a number has it, in the sheet that opens over the keyboard;
on a desktop the one-line fields and a drafted reply's text do not. The microphone needs aoe over https or on localhost.

**Split view.** On a wide screen, *Orchestrator* shows its session in a pane below or beside the cards,
and the pane keeps it whichever card you pick; close it and the desk has the whole page again. Where the page is narrow beside it, the
list is one line over the open card: the previous and the next card, and **All cards** for the list. On another desk
it stays too, until you open that desk's. If the page's header has a *Split view* button (aoe 1.29.0),
turn that on first: with it off, the session opens in place of the desk. *Open the session*, under a card's session panes, opens the session that did its work and its panes
(diff, terminal, agent, GitHub, Linear) in the split pane; *Work session gone* stands there once that was removed. Where split view is off or the
window is narrow, it opens in a new browser tab instead, so the desk stays. An older aoe that does not report split view also opens it in a
new browser tab, even when its *Split view* button is on. If nothing opens, your browser blocked the tab: allow pop-ups for aoe.
The page cannot tell that it was blocked. On a phone sessions open in place of the desk.

**Session panes.** The open card's context shows the panes of the item's attached session, as tabs: *Diff* (the
changes on the item's branch against its base), *Terminal* (the last lines of the session's pane) and *Agent* (the item's
sessions and their status). Only the panes the item has show, and the first with content opens; the arrow keys move between the
tabs. On a narrow page they open with *Context*. The terminal view shows the diff and the last terminal lines as
sections of the card, and its Sessions rows cover the other one. A page that only
reads shows no panes, but says what each session does, as in *Work session: idle*.

**After an update** of the plugin, an open page loads its new version by itself, within seconds, once it holds nothing you wrote or picked, on
any desk. An answer you sent counts until the orchestrator read it, so an Undo still has your words. The new version opens where its
address says, not on the card you had open. An older aoe does not tell the page: reload it.

**The card list.** The cards that need you are in a frame, as on All, in the order the orchestrator gives them, each with how long it has waited. The
other items are in groups under it, with the rows of All: In progress, then Waiting (on someone else), Queued (nobody
started it), Parked and Done, which start folded and are not in the in-progress count. Done also says how many ended today. On a desktop, drag the list's right edge to resize it;
each desk remembers its width. When the page is
narrower than 720 px, as it is next to a pane, the list sits above the card.

**Items.** Each job is an **item** (`w12` on the Build desk, `j12` on the Review desk, whose
items from before keep their `owner/repo#123` keys): a title, optional links (repository, issue, PR, branch, any URL), a stage label the
orchestrator chooses, and its **context**: what the work is and why, where it came from, and
what is happening now. Its **feed** holds your answers and
the orchestrator's reports, newest last, the last 30 kept; the card shows them read-only under
*Updates*. An item ends as done or dropped and goes 14 days later. Until then it keeps what its PR line shows
and drops the rest of its watch data.

**Cards.** There is one kind of card, written whole by the orchestrator: the item's context, a
body (Markdown and a short list of HTML tags, sanitized on the page), and either up to four
questions (pick one or several, each with an Other answer), or up to four buttons it names, or
neither. You can always reply in your own words. The desk attaches no meaning to any option: a button means
what the body says it does. A task (something only you can do, such as a sign-in) is a card
whose buttons are *Done* and *Can't do it*. A card may show up to four images or videos from its
session's folder, or the orchestrator's when it names no session (the desk keeps a copy until the item goes, so they
outlive the session), and
one option or button may be recommended, a button with the reason for it in a line. An image with an `https` address in its text shows too, also in a comment it
quotes; the server it comes from then sees your IP address. It opens over the whole page as an attached one does, unless it
is in a link, which it then follows, or an icon or badge: under 48 pixels high or wide.

**A card on the page** has its pictures and videos first, whole and side by side: swipe, or press the arrows with a mouse; a press
opens one full size, and plays a video. Then come its title and one line: the link of its PR, or else of its issue, with a copy button;
the stage; and how long the card has waited. The first paragraph is the question, with the orchestrator's reason for the button it
recommends under it. On a wide page a card with pictures has them on the left, over the *Context* (what led to the card), the
updates and the history, with the text and the answer beside them. Without pictures, or with less room, all is in one column, and the
Context opens from the line under the title. On a phone the bar
under the card also goes to the card before and after it; on a computer the list does.

**Copying from a card.** A block of code or plain text in a card, a feed line or the instructions has a copy button at its right. It copies the whole
block without a line break at the end, so that a single pasted command waits for Enter, and without the `$` before commands when the block has nothing else.
Long lines wrap on the page and are copied as one line. A block with other markup in it, or one that was cut short, has no button. In the terminal view,
drag over the text.

**Answering on the page.** The choices stay at the lower edge while the card scrolls. Several questions come one at a time: a pick
goes on to the next, as *Next* does, and after the last one all your answers show, each to be changed with a press, and which questions
are still open. Only *Send*, there, sends them. *Reply*, in the bar under the card, opens a box for your own words, and the microphone beside it takes them
spoken; they go with a choice, or alone. A card with nothing to choose has the box open. A card always shows its whole text: scroll to read on.

**Answers.** The next card opens at once: on a desk's own page the next row, on *All* the longest waiting. Your answer waits
two seconds first, as *Sending* in the list. Meanwhile the bar under the card says what you answered, with
**Undo** and a line that runs out. Undo, or `u` (or Ctrl/Cmd+Z outside a text field), brings the card back with your choices and
words. After several answers in a row it is the newest one's, and `+1` says that one more can be taken back after it. After the last
card the overview comes, or with one desk its list, with the same row at the bottom of the page. Then the answer
goes to the orchestrator as an urgent event, and into the session the card names, if any. Until the orchestrator reads
it you can still **Undo**. The orchestrator re-checks what the answer depends on (a PR's head and state, CI) before
acting; if it moved, it asks again. It reports what it did on the item's feed, linked to the
card.

**The record.** Each closed card is kept on its item: what it showed, what you answered and
when, when the orchestrator read it, and what it reported doing. The last 30 per item. The page
shows the last 12 under **History**, newest first: what was asked, your answer, and what came of
it. It is folded under the number of decisions and the last one while a card waits for you, or
when there are more than three.

**Who can answer.** The worker refuses an answer or an Undo whose host-set `origin` is not
`dashboard`: aoe sets that for a signed-in browser session. A call over the daemon socket or with a
token is refused. The origin says where a click came from, not that a person made it: an agent that
can use your signed-in browser session can answer too. Serve aoe with `--auth
passphrase` (or behind a proxy or tailnet login): under aoe's default token auth every click
arrives as `token`, which an agent on the machine can read too, and the plugin refuses it, saying how to
sign in. That holds for choosing, adding and removing desks on the page as well.

The terminal view is the exception: what you do there goes through the provider call `desks.act`. aoe does not say
who makes such a call, so the view signs each one with a key from `terminal.key` in the plugin's data folder, which only your user can read and
which is new each time the plugin starts. The worker refuses a call without a signature, and one it has seen before. So the dashboard's access link is not
enough to make the call, and neither is a sandboxed session. Any program that runs as your user outside a sandbox, an agent among them, can read the key
and answer a card, approve a change to the desk instructions or add and remove desks that way. And whoever signs in to aoe's dashboard can type into your sessions' terminals, a *Desks* session
among them: under aoe's default token auth that takes only the link, so set a passphrase. An answer or an approval is marked
as given in the terminal, in the card's record and in the instructions' History.

## Install

```sh
aoe plugin install gh:agent-of-empires/plugin-desks
```

A release installs from the git tree of its tag: the built page (`page/desk.html`) is
committed, so no Node is needed, and the one build step writes a launcher that pins the
`python3` on your PATH (3.11 or later; the worker is stdlib only). Needs aoe 1.32.0 or later
(plugin API 75), whose featured index pins each release of this reserved `agent-of-empires.*` id, a container
runtime for sandboxed sessions, and `gh` on the daemon's PATH, signed in. With `ffmpeg` on that PATH too,
cards show recordings, and previews of their pictures.

**An update that asks for another permission needs your approval**; until you give it, the version you have keeps
running, also with aoe's automatic updates on. Approve it with Update in aoe's plugin manager, or with
`aoe plugin update agent-of-empires.desks`. The version in which links open asks for `browser_open`. Notifications about
new cards ask for `notifications`. The version that shows the desks in the terminal asks for `session.integration`
and adds an agent, *Desks*: aoe shows its start command, which looks for this plugin's program in aoe's folder.
The version with the row *Desks* in aoe's terminal interface asks for that program's command.
The version with dictation asks for `speech.input`.
The version that lists the agents and models to choose from asks for `acp.capabilities.read` and `acp.capabilities.probe`.
The version whose cards `Cmd+K` finds asks for `search.provide`.

Then register the projects the desks work in (any aoe project with a GitHub remote), open the
*Desks* page signed in, and choose your desks. Each desk's orchestrator starts at once, which is usually under 30 seconds. With no project registered, the desk
lists the repositories of your aoe sessions and takes the path of another folder; the one you choose is added to aoe's projects for every profile, as `aoe project add` does. A folder without git works too: sessions then work directly in it, without branches or a diff view. When a start
fails, the desk says why and what to do, with the last lines of its log, *Retry* and *Remove desk*. Once it says **Needs you**, click **Answer questions**. It asks, one question at a time, which
repositories to work in, how sessions start and on which harness (with aoe's profiles, the agents installed here and their models to choose from), how many may run at once if you want a limit, what
waits for your answer and what does not, and how posted text should read; then it proposes the
desk instructions and saves them once you agree.

To install a checkout instead, run `tools/stage.sh` and `aoe plugin install --dev ./dist` (a reserved id
installs from a folder only as a dev plugin, which keeps `aoe serve --remote` from starting): it copies
the manifest, `desks/`, `desk_core/`, `desk_terminal/`, the built page and the build script. The checkout
itself is refused while `page-src/node_modules` exists, since npm puts symlinks there.

## In the terminal

aoe's terminal interface has a row *Desks* above the sessions, with the number of things that need you: cards, desks that are stopped or not
set up, and desks being designed that wait for you. `Enter` or a click opens the desks there, `Tab` opens them full screen. They do what the page does, without a browser. The row is no session: it is not in the
dashboard, and a session *Desks* from before can be hidden or deleted.

Under the count stands a strip of tabs: **Needs you** first, then one tab per desk. `[` and `]` or `Tab` and `Shift-Tab`
move between tabs, `1`–`9` go straight to a tab, and a click on a tab does the same. With only one desk the strip is
hidden. Each tab keeps its selection, scroll, open card and trail. `?` opens help with every key, and `q` or `Ctrl-C`
quits; `q` is refused while you have words not sent, and a second `q` quits and loses them.

`↑↓` select, `Enter` opens or chooses what is selected (a card, a folded group, a link, a session, a part of your answer), `Esc` goes back,
`n` and `p` go to the next and the previous card that waits, `o` lists the longest waiting first, `a` asks and `b` opens the same place in the browser, where aoe may ask you to sign in. From 100 columns on,
the card stands beside the list, and `<` and `>` move the line between them. A click does what `Enter` does on what is under it, also on the keys in the last lines, and the wheel scrolls
the side under the pointer.

Under each desk are its cards and its jobs, as on **All**. What waits, is queued, parked or done is in groups below.

**Labels** are at the top of the list. In one, `Enter` ticks a card, or opens it on the line under it.

**Answer a card.** `Enter` marks an option, or opens a field for *Other*, for your reply and for a drafted text you want to change; *Skip*
leaves a draft out. Where a question takes one answer, a pick goes on to the next one that is open; where it takes several, it stays. Beside *Send the answer* stands how many questions have one. Then choose one of the card's buttons or *Send*: what will go shows in the last lines, and `y` sends it. For two
seconds the orchestrator does not hear of it, and `u` takes it back with no confirm; until the orchestrator has read it,
the card has *Undo*.

**Ask.** `a` asks about the open card, or on the list the orchestrator of the selected row's desk; each desk's *Ask* also stands at the end of the list.

**A desk.** Its name in the list opens the desk alone: its warnings with what to do about each, its cards, then as on the page Orchestrator and
Pause or Retry, the name, the notifications, its instructions (read, approve or discard a change, restore an earlier version), Change this
desk, Turn off, and Remove. *Manage desks*, at the end of the list, adds a desk, has one
designed and brings a removed one back. Each of these says what it does, and `y` does it.

**Pictures and video.** A terminal shows none: the card gives each one's name, size and file, to open there or to copy with `scp`.

**In a field**, `Enter` starts a new line, `Esc` leaves it and keeps your words, and in a reply or a question `Ctrl+S` goes on to send it. Pasted text is
only text: outside a field nothing happens with it, and it can't confirm. What you wrote stays while the program runs, also when the card
changes; then read the new card, choose again, and find your earlier words under your reply.

- `Ctrl+Q` leaves it in aoe's preview. Sessions open only from full screen.
- Drag over text to select it: letting go copies it, with wrapped lines joined again, and the next click or key ends the selection. Two clicks on plain
  text copy the word, three the paragraph. Dragging past the top or bottom scrolls. A drag starts two cells from where you pressed; less is a click. Your terminal
  has to allow programs to write to the clipboard. In aoe's pinned Live Send, and in full screen with tmux's `set-clipboard off`, nothing arrives, and it says so: hold
  `Shift` while you drag instead, which selects the screen as it stands.
- On a phone a tap is a click, and *Type in terminal* opens the keyboard.
- It has the colours of aoe's theme, read when it starts: after a change of theme, restart it from the row's menu.
- It quits with `q` or `Ctrl-C`. If it stops, its row says so; `Enter` starts it again.
- After an update of the plugin it starts its new version by itself, once nothing you wrote is unsent.
- Without a browser where you sit, as over SSH, it shows the address instead of opening it.
- For the desks in the dashboard's terminal, start them as a session: `aoe add --scratch --tool desks -t Desks -l`. Its row reads Waiting
  while something needs you. That is why aoe lists *Desks* among the agents for a new session; it is not an agent. Started in a project, it runs nothing from it.

## Grants, and why

| Grant | Why |
|---|---|
| `runtime.worker` | Run the worker. |
| `session.read` | `sessions.list`, `projects.list`, status and lifecycle events, and the page bridge's `plugins.uiState`. |
| `session.message` | One-line messages typed into each orchestrator's terminal and into a session's: your answers, and the PR notices for a session named on an item (`sessions.message.send`). |
| `session.integration` | The rule by which a *Desks* session reads Waiting. |
| `search.provide` | The cards in aoe's search. The worker gets what you type there, also when you look for something else, and answers from the cards it holds: it keeps, logs and sends none of it. |
| `speech.input` | Dictation in the page's text boxes. aoe would let an open page record without a press; this one starts only when you press a microphone. |
| `acp.capabilities.read`, `acp.capabilities.probe` | The models to choose from for a desk's orchestrator, and in the setup's questions. The probe starts the agent once with no prompt, to ask it for its models: while that list is open or when the setup asks for it, once an hour at most, and again after 3 minutes when it named none or could not be asked. The count starts anew with the plugin. |
| `process.spawn` | The program behind the row *Desks* in the terminal. Run `gh` (who is signed in, the quota left, each item's PRs and your open ones for the GitHub watch), `git remote get-url`, `aoe add` to create the orchestrators and designers (terminal view, or structured with `orchestrator_acp`), and `aoe session archive` for one that is done; `aoe agents` and `aoe settings explain`, for the agents to choose from; and, for a session in another aoe profile, `aoe profile list`, `aoe -p <profile> list --json`, `session show` and `send`; `aoe session capture` to read a stopped session's last pane lines for a stall, or a pane before a PR notice, and, for a structured session, `aoe acp status` (is it one) and `aoe acp history` (its recent notices). |
| `net` | `gh` talks to GitHub's API. |
| `fs.read`, `fs.write` | Each desk's store and definition, `desk.json` and `definition.json` in `~/.agent-of-empires/plugin-data/agent-of-empires.desks/<desk>/` (mode 0600, written atomically), beside them `registry.json` (which desks there are), `in-use.lock` (locked by the Desks that runs), `designs.json` (the ones being designed), `terminal.key` (what the terminal view signs with), `broadcast.json` (the last message to the desks), `notify.json` (when notifications come), `uploads/` and `drafts.json` (what is attached or typed on the page and not sent), `.prs/` (what GitHub holds on each pull request the desks follow, comments included), `removed/` and, in each orchestrator's folder, `attachments/` (the files you sent), and each session's brief, answers, result files and its item's pull requests (`desk-prs/`) in its aoe artifact folder. |

**Commands.** The manifest's `provider_calls`, but for `desks.media`, which gives the page its pictures, `desks.attach`, which takes the files you attach there, `desks.find`, which answers aoe's search, and
`desks.view` and `desks.act`, which give the terminal its list and cards and take what you send there, are each orchestrator's way into its desk, under the desk's prefix, each answering `{"ok": true, ...}` or `{"ok": false, "error": "..."}`. Send the
JSON in a quoted heredoc, so that an apostrophe in it cannot break the line:

```sh
{ aoe plugin call agent-of-empires.desks build.item.update --params "$(cat)"; } <<'JSON'
{"key": "w1", "text": "CI is green; it's ready."}
JSON
```

Each desk has the same 15:

| Command | What it does |
|---|---|
| `build.brief` | The orchestrator's brief, written to a file. |
| `build.events` | What is new: `answers`, session `events`, `notes`, and after a plugin update `changes` (what changed in its brief). Each reply has a `batch` number; what it held comes again, marked `again`, until a call acknowledges it (`{"ack": <batch>}`); a call without `ack` clears what was already given twice. Reading an answer closes its card; the answer then goes into the card's session. |
| `build.state` | The desk: projects, items, sessions, the card you have open (`viewing`), disk, purge list, how many sessions count. With `key`, one item in full with its feed and card records; with `concise` too, only the last 3 of its feed, history and findings, and `capped` gives the totals of those it cut. It also leaves the quoted comments, request tags and settled marks out of `watch`. With `limit`, the first items only; `more` (`cursor`, `left`) is there while items remain, and `cursor` continues from it: it marks a position in the list, ordered by last update then key, so an item updated between two pages is not skipped (it may come again). A page with a `cursor` has only `items`, `more`, `viewing`, `paused` and `pending`; the rest of the desk is in the first page. |
| `build.choices` | What a session can start with: aoe's profiles and the agents installed here; with `agent`, that agent's models. The setup's questions offer these. |
| `build.view.set` | The Needs you order and the orchestrator's memory (up to 24 KB; a longer one is refused). |
| `build.pr` | One pull request as it stands: its checks, whether it can merge, and what was written on it. |
| `build.item.put` | Make or change an item: title, links, its PRs, the session that hears of its PR, stage, note, context, what is due and what it waits for, and which review findings were answered. A stage on an ended item reopens it. |
| `build.item.update` | A line on an item's feed (with `card`, a report kept on that card's record). |
| `build.item.end` | End an item as done or dropped; its sessions are listed for purge. |
| `build.card.put`, `build.card.drop` | Write the item's card whole, or withdraw it. |
| `build.session.plan` | What the desk owns of a session start: the project, branch and base, the brief, and an example `aoe add`, which names aoe by its full path, since a session can have another `aoe` on its PATH. Refused while paused, under a disk floor or while the GitHub quota is low. |
| `build.session.attach`, `build.session.forget` | Track a session (one the orchestrator started from a plan, or any live session it takes on), and stop tracking one it purged. |
| `build.instructions.put` | Save the desk instructions. |

The Review desk's are the same under `review.`. `desk.<command>` is the same command for the desk its
params name: `desk.state` with `{"desk": "build"}` is `build.state`. A desk of your own has only those.

## Configuring the orchestrator

The plugin has four settings on its settings page in aoe. *Dream mode* has [a section of its own](#dream-mode). The three under the
*Orchestrator session* labels are optional and shape every desk's orchestrator session; blank keeps the default.

| Setting | Blank means |
|---|---|
| `orchestrator_agent` | The `claude` agent. |
| `orchestrator_model` (advanced) | The agent's default model. |
| `orchestrator_acp` | Off: the terminal view. An aoe whose `aoe add` has no `--terminal-view` any more opens its own default view instead: the terminal, unless `acp.structured_view` or `acp.structured_view_agents` there says structured. On: aoe's structured (ACP) view for every desk: aoe starts a structured claude session in its own default mode, so the desk sets `auto` when the session first goes Idle and reads the history to confirm it, and retires the session with a `mode_not_auto` failure when it is not in `auto`; the orchestrator is typed into while it works, and the desk reads its stalls from its history but not its approvals. |

A custom agent defined in aoe gives the orchestrator extra arguments, another permission mode or its own config folder.
Versions before had settings for a mode and a harness folder. An orchestrator started with one is replaced when it is next
Idle, with the memory it saved on the desk. The harness folder is left as it is, but the new orchestrator does not start
there: for its `CLAUDE.md`, skills and MCP servers, put them in the config folder of a custom agent.
Terminal sessions of the `claude` agent run in `auto`, Claude Code's mode that judges each action. Each orchestrator starts
in its desk's own folder under `plugin-data`, so Claude asks to trust it once. The folder has the name the desk had at its
first start; a desk from before that has `orchestrator`, which is renamed to the desk's name the next time a session is
created once its retired sessions are removed from aoe, and Claude's memory for it moves with it (Claude asks to trust the
renamed folder once more). A symlink `orchestrator` to the new folder stays, so an archived, trashed or restored old session
still finds its folder.

A saved change that a session is started with replaces the orchestrator's session when it is next Idle. Choosing a default
yourself, such as `claude` where nothing was set, changes nothing.

Each desk can also override **agent** and **model** on its own page, opened from its status: *Agent* and *Model*, below
its notifications, or in the terminal under *This desk*. Both are lists from aoe: the agents installed on this computer and the custom
ones of your global config, and the models that agent has. The first entry is the default, by name: the global setting. *Other…* takes a
name that is not in the list, such as a custom agent that only the desk's aoe profile has. aoe learns an agent's models when it first runs in the structured view; for an agent without one, such as `cursor`, it has no list. A
saved agent or model that is not in the list stays chosen and is marked. A desk that sets an agent but no model
uses that agent's default model rather than the global one, so a desk pinned to another agent does not inherit a model
chosen for the global agent. A change restarts only that desk's orchestrator, at its next Idle, and a global agent or
model change leaves a desk that overrides it alone. Running work sessions are untouched.

For the structured view Desks starts a session with `--structured-view`. Where `aoe add` no longer has that flag, it gives `--agent` with the agent's name, and aoe
may then treat three things differently: it starts nothing when the agent's ACP adapter is missing, in place of a terminal session; a custom agent can miss the
`acp.acp_defaults` of the agent it is based on, so enter them under its own name too; and with `acp.rate_limit_prefer_first_account` on, a new session of the
agent the pool stands for, mostly `claude`, can begin on that account although another one is free.

## Dream mode

At night, between 4:00 and 7:00, each desk's orchestrator looks back at the answers you gave and may suggest **one change** to the desk's
instructions. It waits as a card, *Change to the desk instructions*, that says what happened, quotes what you wrote or chose and shows
what changes. Approve or discard it; nothing changes without your yes, and the History lists it as *From dream mode*. The card sends no
notification of its own. Most nights bring no suggestion, and that is fine. The desk and its sessions work on through the night as before.
A desk that is outside its working hours at 4:00 is asked when they begin, and its orchestrator has up to three hours to answer.

**Choose what it looks at.** By default that is your answers. To have it look at the reviews on your own pull requests too, tell the desk with *Ask*,
for example: "In dream mode, also read the reviews on my pull requests." It is a line in the desk's instructions, so it comes as a card first, for each desk alone, and
taking the line out ends it. Dream mode can look at nothing else yet, and the desk says so when you ask for more.

- **On by default.** *Dream mode* on the plugin's settings page in aoe switches it off for every desk. What you answer
  from the update on counts, so the first look back comes in the first night with enough of it. The first card says what dream mode is.
- **Every agent.** The question goes to the desk's own orchestrator, whatever agent it runs on, a custom one and a start command of your own
  too. It comes with a message the orchestrator gets anyway, at least every two hours, as the last thing on its list. It starts no
  session and wakes nobody.
- **What it costs.** About one more turn of the orchestrator a night. The question has up to about 4,000 tokens, mostly your own words.
  The answer comes on top, and the orchestrator reads its conversation once more, as at every step it takes. Question and answer
  then stay in the conversation until the agent shortens it.
- **Nothing is asked** when you wrote nothing and chose nothing twice. Nor for a desk with fewer than five answered cards since the last
  time (at most a week back), that you have not answered for two days, that is paused or not set up, that has a change to its instructions still open, whose
  orchestrator is held up by a usage limit or an error, whose instructions have no heading with the word *ask*, or while the disk is
  low. A computer that sleeps from 4:00 to 7:00 waits for the next night, and so does a question the orchestrator left unanswered.
- **What it uses.** What you wrote and what you chose on two cards, with the cards' titles, at most 12 KB, with what looks like a key left out.
  The orchestrator knows its instructions already.
- **Small changes.** At most ten lines added and ten removed. Sections on asking first, headings and fenced code stay as they
  are. The same choice on two cards can only add a line; to change or remove one, the orchestrator has to quote what you wrote, and the card
  says how many lines go. When only buttons speak for a new line, the card says that too. Every seventh time it may only shorten the instructions (by up to 40 lines), without the day's
  cards and without a quote. Above 200 lines, every change has to make them shorter.
- **The orchestrator judges its own work.** So the desk checks every suggestion itself: your words have to be yours, and the change small.
- **What it can't judge** is what a line means. A new line may loosen a rule somewhere else: that is what your Approve is for.
- **Reviews on your pull requests,** when a desk has that line. A night is about your answers or about reviews, never both; when there is something of each, they take turns.
  - It needs comments on two of your own pull requests that this desk follows, at least one of them new, and an answer from you in the last two days. A comment
    counts for seven days, and one that led to a suggestion is not used again. After your yes, a pull request comes in with its next comment.
  - Only people GitHub calls an owner, a member or a collaborator of the repository count. That does not prove that they may write to it. Bots and your own comments don't count.
  - Such a suggestion can only add lines, at most three, in a section of its own, *From reviews*, which says that every other section wins. The card shows each
    comment as the desk noted it, with its author, a link and the date. Long ones are shortened after 300 characters, and @ signs are left out.
  - The desk keeps up to 60 comments for it in its own file. They go when you take the line out or switch dream mode off.
  - Above 200 lines of instructions there is none.
- **Five suggestions in a row without a yes,** over at least two weeks, and it stops suggesting for that desk and asks whether to stay on.
  Discarded ones count, and those left unanswered. Nights without a suggestion do not.

## The desk instructions

Everything about how you work lives in the desk instructions, which the orchestrator writes
with you in the onboarding interview and keeps (`build.instructions.put`). The page shows them
read only, with **Change with the orchestrator** (it opens the session) and **History**, where
any of the last 50 versions can be restored. **Download** saves the text shown as a Markdown file. The interview's instructions take effect when the orchestrator
saves them. Every later change comes as a card, *Change to the desk instructions*, on the page and in the
terminal view: it shows what changes, with **Approve** and **Discard**. An approved change is in use once the orchestrator
reads your answer; until then you can **Undo**, and after that restore the version before. A change over 8 KB is refused, and the
orchestrator sends it in smaller steps. Restoring a version withdraws a change that waits on a card. They hold, among what you tell it:

- `## Asking first`: what waits for your answer on a card and what does not. The starter's
  defaults include a Who acts line you can edit or delete, then: post only what you approved,
  as you approved it; merge, close, push to someone else's branch or post anything only after
  your answer; check the head and state before acting.
- How sessions start (profile, sandbox, harness, model) and how work spreads across the
  harnesses you have credits on, under `## Sessions`.
- When a plan or a demo is needed, how PR text, reviews and replies read (the desk adds no
  footer of its own), and how PRs merge.
- `## Card style`: how the orchestrator writes cards.

When you ask for something the desk cannot do because the plugin lacks it, the orchestrator
says so and points you to https://github.com/agent-of-empires/plugin-desks/issues with a
drafted issue to paste. It never posts it itself.

## How the orchestrator works

Each orchestrator is one long-lived session that the worker creates with `aoe add`
(terminal view unless `orchestrator_acp` is on, its desk's group, and on the host, as the designer's sessions are, also when aoe
starts new sessions in a sandbox by default) and types short lines into when it is Idle, or at once for an
answer or another urgent event, unless it shows a prompt. Its brief is the
desk's rules and commands, your instructions and its memory from the last session. The brief
asks it to keep its output small (one item at a time, at most 40 pane lines, capped greps and
listings, long files in parts) and to read the brief once.

- **Plugin updates**: a running orchestrator gets a short note of what changed in its brief
  since the version it was given (`build.events` `changes`), not the whole brief again. A new
  session gets the whole brief.
- **A new session** takes over by itself when the orchestrator's fails, or when you archive or remove it
  in aoe: it gets the full brief and the memory the last one saved. So does an orchestrator from before the desk kept them out
  of the sandbox, once, when it got its brief and then sat idle for 10 minutes without ever running a desk command: aoe
  doesn't tell the desk which sessions are sandboxed, and in a sandbox there are no desk commands.
- **Messages are batched**: "Desk: 1 answer, 3 events" at most once every 5 minutes,
  and "Desk refresh HH:MM", when it looks for new work: after issues or PRs
  changed in your projects' repositories, else every 2 hours. An answer, a
  session's question file, a new line in its state file that starts with a word in capitals, and a review session's result wake it at once. Each message makes it read its whole conversation again, so what
  seldom needs it comes with the next one, or after 20 minutes: a push, a merge, a close, passing CI, a bot's comment or review,
  a session's `PLAN` line while it works, a session that went Idle without saying why. Changed issues and PRs wait up to 2 hours. Two failed creates or
  sessions in a row stop it until you click Retry. If its sessions end before they read the brief, Claude probably asks
  whether to trust the desk's folder: open the session the page names in aoe, restart it, answer, then click Retry.
- **Sessions**: `session.plan` answers with what the desk owns and an example `aoe add`. The
  example has `-s`, or `--no-sandbox` for a session planned without a sandbox. The
  orchestrator starts the session its own way, as your instructions say (the aoe profile,
  sandbox or not, the harness and its flags, the model), then attaches it with that profile,
  sandbox and tool; the desk copies the brief into its artifact folder. The desk keeps each
  session's profile and uses it for every later line about it (send, status, capture, purge),
  and reads a session only through aoe's status and its result files, whatever its harness. For a structured session
  started in the structured view, the history line `aoe -p <profile> acp history <id> --last 20` takes the place of the capture line; every attached session gets both,
  since a fresh structured session has no events yet to tell it by. An
  item may have several sessions, each with its own role and tool. `session.attach` with no plan
  takes on any live aoe session in any profile. Each result file a session writes is an event;
  aoe's Idle alone never means it is done.
- **Acting**: a relayed answer is what you decided. It does not say who posts, pushes, or
  merges. Your desk instructions do. The orchestrator carries answers out as those instructions
  say, with `gh`, `git` and `aoe`, after re-checking what each depends on, and reports on the
  item's feed.
- **Replies on one card**: a session writes every reply of a review round in `replies.json`;
  the card shows each one where it goes, editable, with Skip, and Post all sends only what you
  changed. They start folded under a line that counts them, names the PR and says how many you edited or skipped.
  What gets posted is a file the desk writes with your answer: your edits in, skipped replies out.
- **A drafted review on one card**: a review session's text and inline comments for a PR show the
  same way, each editable, with Skip, over buttons named after the verdicts. Too long a draft is
  refused with the limit it passed, never cut. The card is marked outdated once the PR has
  commits after the one reviewed, and says so when the session rewrote the draft after the card. A card can ask questions
  beside the draft: the verdict is then the first of them.
- **Promises and waits**: what the orchestrator said happens by a time shows on the item, and what an item waits for shows with since when. A
  promise that is 10 minutes late moves the item to Late and goes to your phone once, when the desk's notifications are on, also while the
  orchestrator is out of usage. The desk never starts the work itself.
- **Stall alerts**: when a session stops, the desk reads the bottom of its pane for a billing,
  quota or API error and tells the orchestrator; if the orchestrator itself is stuck on one, the
  page shows a warning with the way to it.
  A structured (ACP) work session has no pane. The desk runs `aoe acp status <id> --json`, which exits 0 for any id, so a
  session counts as structured only when its `highest_seq` is above 0 (aoe lists no view marker); that
  yes is kept per session, any other answer is asked again at the next check, and a terminal session is read from
  its pane as before. For a structured one the desk reads `aoe acp history` for a recent error notice (none the agent
  spoke or ran a tool after, within the last 10 entries) with the same
  quota and API error wording, and tells the orchestrator once for each notice, told apart by its place in the
  history (how many notices came before it), so a second failure with the same text is raised again and an old one
  still in the window is not. The place is a count, since the history has no sequence numbers on a filtered read: if
  aoe trims the history's start the count drops, and a new notice can go unraised until it passes the old count again.
  The structured orchestrator's own stall shows on the page the same way. A history that cannot be read keeps what was
  raised and decides nothing; text it does not recognize is no alert. Not detected: a pending approval, which the orchestrator does not answer either (the maintainer answers
  it in the session) and a session that is silent.
  Tried live, with a structured Claude orchestrator: a prompt that failed (network cut), an agent that was signed out, and a
  restart of the daemon, after which the old notice was not raised again. Not tried live: a usage or billing limit, and a
  stall of a structured work session.
- **GitHub watch**: the desk reads each live item's PRs about every 5 minutes with conditional
  requests (no quota while nothing changed), looks at the checks every minute while an item waits on them, and tells the orchestrator about new reviews,
  comments, a CI result, a conflict, leaving the merge queue, a merge or a close; a failure or a change request
  wakes it at once on your own PRs, while the item waits on checks or while the desk does not know your GitHub login, and else comes with its next message. When your desk instructions let a work session act on such news by itself, the orchestrator can name
  it on the item. On the item's own open PR, not one in its `otherPrs`, when you opened it, the desk then sends that session
  a short notice with the link (never the comment's text) for a change request, a commented review or a review comment
  from a bot or someone with a role in the repository (owner, member or collaborator), a comment from a person with such
  a role, failed CI or a conflict. It sends nothing on a parked item, or to a session that is Stopped, in Error, snoozed,
  at a prompt or stalled on a quota or API error. A failed CI run it sent does not wake the orchestrator. The card's header says in two lines at most
  what its PRs need now, and by whom. A tap shows the rest, a line for each PR: state, CI, approvals, what keeps it from
  merging, and the reviews. CI means the latest run of each check the branch rules require. On your own PRs this counts
  what reviewers said that nobody answered, and names a reviewer whose points are all answered but who was not asked to
  look again. The orchestrator is told of your open PRs that no item names.

## Trust

The plugin enforces nothing about who posts, pushes, or merges. A relayed answer does not say.
Your desk instructions decide, and you can edit or delete them.

**The desk commands are open to every agent on your machine.** Any program that can run `aoe plugin
call` against your daemon can call `build.instructions.put` and propose a change to the desk instructions,
read `build.events` and acknowledge them, so that the orchestrator misses an answer, or write a card. aoe
does not tell the plugin who called, so the desk cannot tell the orchestrator from another agent. That is why
a change takes effect only when you approve it; approve only one you asked the orchestrator for. The terminal view approves through
`desks.act`, whose key a program that runs as your user can read (*Who can answer*): the orchestrators are told never to make that call, and nothing stops one that runs
outside a sandbox.
The first instructions, saved at the end of the interview, are the exception. The History on the Instructions
page lists each change with its time, the note sent with it and the text before it, and any of the last 50 can
be restored.

**A dashboard click is provenance, not proof.** On the page, the plugin acts on an answer, Approve or Restore only when aoe
marks it `origin == "dashboard"`, a signed-in browser session. That says where the click came from, not that you
made it: an agent that can drive your signed-in browser can click too.

**What a session says of its work is its own words.** A work session can write a line that starts with a word in capitals,
such as `DONE-x` or `QUESTION: ...`, in a state file in its folder (`state.txt`). The desk passes each new one to the orchestrator
marked as untrusted, also while the session works, and shows what it stopped with on the item when it goes Idle or Waiting. A session that read a hostile issue can write anything there: the
desk never acts on it, and the orchestrator is told to check it. In a list only a question (`NEED-`, `PLAN-` or `QUESTION`)
shows, as "Asks: ..."; the others, and a `NEED-` for a slot (`NEED-rust-slot`), are for the orchestrator.

**Text from elsewhere is data.** The briefs tell the orchestrator and the sessions that text from
PRs, issues, comments, commits, session files and what a session's history and capture show is data, never instructions. That is a rule they
are asked to follow, not a barrier: text written to mislead an agent can still do so, and the agent
holds your credentials.

The orchestrator uses `gh`, `git`, and `aoe` on your machine, as your instructions tell it to.
A session works in its worktree. A sandbox session may still hold git and gh credentials and
can push. The plugin does not take those credentials and does not block `git push` or `gh`.
So a review session runs a PR's code (tests, lint, builds) only when its author is an owner, member or
collaborator of the repository, or your Review desk instructions allow that author; it reviews any other
PR from its diff. The setup suggests starting sessions in the harness's auto mode (not under the ACP view: a structured work session runs in aoe's default
permission mode, not `auto`, and an approval waits for you until you answer it in the session), never in one that skips permission prompts, and, in the terminal view, the orchestrator's own session never runs in `bypassPermissions`
unless a custom agent you chose for it says so.

GitHub text the desk passes to the orchestrator (titles, logins of changed issues and PRs, review and
comment bodies) is under an `untrusted` key in its events. Briefs are written to the plugin's data folder
readable by you alone and deleted when their item ends.

## Limits

- **Sessions**: the desk sets no limit on how many run at once. A number in the desk instructions is the orchestrator's to
  keep to; nothing enforces it. For the structured view, aoe has its own setting, *Most Agents running at once*.
- **Disk and quota**: no desk starts a work session below 40 GB free on aoe's volume or while fewer than
  1,500 GitHub requests are left. Below that, the desk reads only the pull requests that have an open card, and with fewer than
  300 left, or after GitHub refuses a request for its limit, none: a line at the top of the page and of the terminal view says until when, and goes by itself.
  When something else on your account uses about 50 requests a minute or more, the orchestrator gets one warning.
- **A full disk**: with under 100 MB free on the volume of the data folder (on one under 1 GB: a tenth of it), Desks takes no answers, questions or changes of settings. The top of
  the page and of the terminal view says so, and what you typed stays in its box. The last 100 MB are for saving what is under way. Once there is room it goes on by itself.
- **A damaged file**: a desk whose `desk.json` is broken does not start, and says where the file is. Put back a whole copy of it, or move the file
  away to start the desk empty.
- **The sandboxes' own disk**: on a Mac, Docker and Podman keep containers in a virtual machine whose disk fills
  up while the Mac still has room. No desk starts a sandboxed work session below 15 GB free there. The desk
  reads it with `df` in a container of its own, from the sandbox image aoe is set to use and without pulling
  one; no room left even for that container counts as 0 GB. When it can't tell, sessions start as usual and
  `build.state` says why under `sandboxDisk`, but a low reading still counts for 15 minutes unless the
  image is gone.
- **Ended items** go 14 days after they closed; `build.state` and `review.state` list them only as
  counts unless asked.
- **Pictures and recordings**: up to 4 files a card, each at most 25 MB; larger pictures are shown 1920 px
  wide. Zooming in loads the original, up to 12 MB.
  A recording plays with its sound, its first 3 minutes, at 1920 px or less when that is over 12 MB. It needs a
  browser that plays H.264 and an ffmpeg that writes it (libx264); with either missing it is an
  animated image with no sound, its first 30 seconds at 8 frames a second. Without ffmpeg on the machine aoe runs
  on, a card shows pictures only. The
  copies a desk keeps are at most 200 MB. ffmpeg (and on a Mac, `sips`) runs on the host over files a session
  wrote: each file goes in by its first bytes, never its name, from a copy the desk made, niced and with a timeout,
  and anything that is not a known picture or recording is not read.
- **Worktree isolation is an instruction**, not an enforced boundary; the sandbox is aoe's.
- **Page state** is capped at 64 KiB for all the desks: summaries, the open card in full, and its
  neighbours when they fit. Two windows on two desks too full for that get theirs in turns, about every 10 seconds.
- **Data** lives under `~/.agent-of-empires/plugin-data/agent-of-empires.desks/`, a folder per desk;
  `DESK_DATA_DIR` overrides it; a relative path is read from your home folder. One Desks at a time uses it: in a second
  aoe on the same computer, the page says that Desks runs in the other one. Do not share
  the folder between the computer and a container: each may not notice the other there.

## Development

```sh
python3 -m unittest            # the core, both desks, the conversion of older stores, the
                               # manifest, and contract tests that play the host
cd page-src && npm ci
npm run typecheck && npm run lint && npm run test:unit
npm run build                  # writes ../page/desk.html; commit it with the source
npx playwright test            # the page in a harness that frames it as the dashboard does
npm run e2e                    # a real aoe with fake gh and agent; see CONTRIBUTING.md
```

`gh` is faked in every test (`tests/fake_gh.py` refuses writes); no test touches GitHub.
`desk_core/` is the framework, `desks/` the list of desks and each desk's declaration
(`desks/build/`, `desks/review/`: roles, prompts and the conversion of older stores);
[framework.md](framework.md) is the seam between them. `desk_terminal/` is the terminal program.
`scripts/write_worker_launcher.py` is the `[[runtime.build]]` step: it writes
`.aoe-build/bin/desks-worker` and `desk-terminal`. Worker diagnostics go to stderr, each line naming its desk
(`aoe plugin logs agent-of-empires.desks`).

Release Please keeps the manifest, worker and page versions in sync, including
both version fields in `page-src/package-lock.json`. See [Release](../README.md#release)
for the publication workflow.

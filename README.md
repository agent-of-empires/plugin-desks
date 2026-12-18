<h1 align="center">Desks</h1>

<p align="center"><b>You answer cards. Agents do the work.</b></p>

<p align="center">
A plugin for <a href="https://agent-of-empires.com">Agent of Empires</a> that runs your GitHub work through coding agents.<br>
<a href="#install">Install</a> · <a href="docs/guide.md">Guide</a> · <a href="docs/framework.md">Build a desk</a> · <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
<img src="https://github.com/user-attachments/assets/ea8491de-ac6b-4274-b129-07325cb5a186" alt="Desks on a desktop: an idea becomes a card, a session builds it, and the pull request is answered on a card" width="900">
</p>

<details>
<summary><b>The same on a phone</b></summary>

<p align="center">
<img src="https://github.com/user-attachments/assets/4f90c78c-3fff-42ed-b5e6-9981f4b4ff28" alt="Desks on a phone" width="300">
</p>

</details>

<sub>Full-quality videos: <a href="https://github.com/user-attachments/assets/ac0ed154-b2c8-48e3-b6ae-52c6baec3092">desktop</a> · <a href="https://github.com/user-attachments/assets/26ee21d9-ecd4-48cb-a2e9-492553a7704a">phone</a>. The dashboard and the desks are real. The agents, GitHub and the acme/widgets project are stand-ins, and waits are
cut.</sub>

## How it works

1. **Say what you want**, in your own words or as an issue number, to the desk's orchestrator: a long-lived agent
   session that plans and hands out the work.
2. **Answer its card.** It shows the plan with buttons such as *Start* and *Not now*, and room for a reply. You can ask
   about a card before you answer it.
3. **A work session builds it** in its own worktree and branch. Its progress shows on the same item.
4. **The next decision is a card too**: a question, a demo with pictures, the pull request, the merge. The
   orchestrator carries out your answer with `gh`, `git` and `aoe`.

You answer on the dashboard, on a desktop or a phone. The cards can also be read
[in the terminal](docs/guide.md#in-the-terminal).

## The desks

| Desk | What it does |
|---|---|
| **Build** | Takes your ideas and issues to merged pull requests. |
| **Review** | Brings you the pull requests and issues that need you, each with a drafted review. Edit or skip any comment, then choose the verdict. |
| **Your own** | Say what it is for. A designer session drafts its stages, rules and questions, and you approve the draft. |

## Install

```sh
aoe plugin install gh:agent-of-empires/plugin-desks
```

You need aoe 1.30.0 or later, Python 3.11 or later, `gh` signed in on the machine that runs aoe, and a container
runtime if sessions run in a sandbox.

1. Serve the dashboard with a sign-in, such as `aoe serve --auth passphrase`. Desks takes answers only from a
   signed-in browser.
2. Open the *Desks* page and choose your desks.
3. Click **Set up with the orchestrator**. It asks which repositories to work in, how sessions start, how many may
   run at once and what waits for you, then writes the desk's instructions with you.

## You set the rules

Each desk follows instructions in plain words. The starter ones say that posting, merging, closing and pushing to
someone else's branch wait for your answer on a card. To change them, tell the orchestrator; a change takes effect
when you approve it on the page.

These are instructions to agents, not a barrier: the sessions may hold your `git` and `gh` credentials. Read
[Trust](docs/guide.md#trust) before you point a desk at a repository you care about.

## The practices behind it

Desks follows the way of working in
[Rethinking Claude Code best practices](https://claude.dev/blog/rethinking-claude-code-best-practices/):

- **One coordinator.** Each desk has one orchestrator, which starts the other sessions and talks to you.
- **It proposes, you approve.** New work arrives as a card before a session starts.
- **A plan first.** By default, anything beyond one small file gets a plan to approve.
- **A fresh reviewer.** A second session, on another harness if you like, can review a change before you see it.
- **A cap on parallel sessions.** It is a setting for each desk, and the desk refuses to start one more.

## More

- [The guide](docs/guide.md): the page, cards, notifications, permissions, settings, trust and limits.
- [The framework](docs/framework.md): how a desk is built.
- [Development](docs/guide.md#development) and [Contributing](CONTRIBUTING.md).

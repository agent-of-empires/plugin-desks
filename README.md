<h1 align="center">Desks</h1>

<p align="center"><b>You answer cards. Agents do the work.</b></p>

<p align="center">
A plugin for <a href="https://agent-of-empires.com">Agent of Empires</a> that runs your GitHub work through coding agents.<br>
<a href="#install">Install</a> · <a href="docs/guide.md">Guide</a> · <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
<img src="https://github.com/user-attachments/assets/ea8491de-ac6b-4274-b129-07325cb5a186" alt="Desks on a desktop: an idea becomes a card, a session builds it, and the pull request is answered on a card" width="900">
</p>

<details>
<summary><b>On a phone</b></summary>

<p align="center">
<img src="https://github.com/user-attachments/assets/4f90c78c-3fff-42ed-b5e6-9981f4b4ff28" alt="Desks on a phone" width="300">
</p>

</details>

## How it works

1. Tell a desk's orchestrator what you want, or give it an issue.
2. It asks on a card: the plan, with *Start* and *Not now*.
3. A work session builds it on its own branch.
4. Every next decision is a card too: a question, a demo, the pull request, the merge.

You answer on the dashboard, on a desktop or a phone. The **Build** desk takes ideas to merged pull requests, the
**Review** desk drafts your reviews, and you can design desks of your own.

## Install

```sh
aoe plugin install gh:agent-of-empires/plugin-desks
```

Then serve the dashboard with a sign-in (`aoe serve --auth passphrase`), open the *Desks* page, and click
**Answer questions** once it says *Needs you*. It needs an aoe that has `speech.input` (until a release after 1.30.0 has it, a build
of aoe's current main: an older one refuses the plugin or shows no Stop while you dictate), Python 3.11 or later, and `gh` signed in.

## You set the rules

Each desk follows instructions in plain words. By default, posting, merging, closing and pushing to someone else's
branch wait for your answer. These are instructions to agents, not a barrier, so read
[Trust](docs/guide.md#trust) first.

## More

[The guide](docs/guide.md) · [Build a desk](docs/framework.md) · [Contributing](CONTRIBUTING.md)

## Release

Release Please opens a PR with the next version and changelog. If GitHub
requests approval to run the bot's checks, select **Approve workflows to run**
on the latest commit. Review the release PR and merge after CI passes.

Before enabling publication, configure a tag ruleset that blocks updates and
deletions of `v*` tags without granting the publisher a bypass. Allow Release
Please to create the tags. GitHub does not bind publication to an existing
tag's commit, so the workflow's last tag check does not replace this rule.

The merge tags the release commit and creates a draft. GitHub Actions checks
that exact commit and uploads the source archive and SHA-256 before making
it public. Retry an unpublished draft with
`gh workflow run release.yml --ref main -f tag=vX.Y.Z`. Do not move release tags
or use this workflow to change an already published release.

If Release Please fails before creating a draft, fix the failure and rerun
**Release Please** from `main` (`gh workflow run release-please.yml --ref main`).
Use `release.yml` only after a draft exists. If a tag exists but the draft
cannot be recovered, leave the tag unchanged and ask a maintainer to recover
the draft for that exact commit.

If GitHub refuses to publish an older draft after workflow files changed on
`main`, leave it unpublished and ask a maintainer to review the pinned release.

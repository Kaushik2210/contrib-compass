# contrib-compass

Check whether a GitHub issue is really open for you **before** you spend hours on it.

Picking an issue to contribute to is mostly detective work: is someone already on it,
is there a PR, does the project even take outside contributions, what are its rules about
AI-assisted code, how many PRs may a newcomer have open? `contrib-compass` does that
checking from the command line and gives one answer: **GO**, **CAUTION** or **SKIP**.

It uses only the Python standard library. No dependencies.

## Install

```
pip install git+https://github.com/Kaushik2210/contrib-compass
```

It reads your token from `GH_TOKEN` / `GITHUB_TOKEN`, or from the GitHub CLI if you are
logged in with `gh auth login`. Without a token it still works, but GitHub allows very few
requests.

## Use

```
$ contrib-compass check jaegertracing/jaeger-ui#4737
jaegertracing/jaeger-ui#4737: refactor: Remove obsolete Redux layout preferences
Verdict: SKIP
  [x] PR #4957 by Kaushik2210 that references it is still open.
  [!] PR #4112 by aprv10 that references it was merged, but the issue is still open; it may be partly done.
  [i] AGENTS.md mentions sign-off (DCO): commit with `git commit -s`.
  [+] Label 'help wanted'.
```

| Command | What it does |
| --- | --- |
| `contrib-compass check owner/repo#123` | Judge one issue (a full issue URL works too). |
| `contrib-compass policy owner/repo` | Show the project's contribution rules found in its docs. |
| `contrib-compass scan owner/repo` | Rank open, unassigned issues (default label: `good first issue`). |
| `contrib-compass status [login]` | List your open PRs and issues in other people's repos, with how long each has been quiet. |

Add `--json` to any command for machine-readable output. Exit codes: `0` GO, `1` CAUTION,
`2` SKIP, `3` error, so it works in scripts.

## What it looks for

On the issue:

- closed, locked, a PR rather than an issue, or already assigned
- someone saying "I'll take this" / "can I work on this?" recently (older claims only warn)
- pull requests that reference the issue (open ones block, merged ones warn, abandoned ones are noted)
- labels that mean "not for you" (`wontfix`, `maintainer-only`), "not ready" (`needs-triage`) or "welcome" (`good first issue`)
- a maintainer inviting a PR

In the repository's docs (`CONTRIBUTING.md`, `AGENTS.md`, `AI_POLICY.md`, the README, the PR template):

- "not accepting contributions" banners
- AI rules: a ban blocks, disclosure rules warn
- limits on open PRs for new contributors
- "wait to be assigned" and "open an issue first" rules
- DCO sign-off and CLA requirements

These are text heuristics, not guarantees. Treat the verdict as a fast filter, then read the
thread yourself. If it gets a real project wrong, please open an issue with the link.

## Develop

```
python -m pip install -e .
python -m unittest discover -s tests
```

MIT licensed.

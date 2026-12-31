# drover

**English** | [简体中文](README.zh-CN.md) | [日本語](README.ja.md) | [한국어](README.ko.md)

> A drover moves a herd over a long road. drover moves your coding agents through a change.

Your coding agent stops doing everything itself. It judges how hard a task is. It then has
**another agent build the change** in its own git worktree, checks the result itself, and has
**fresh agents from a different model family review it**. Bigger changes get more reviewers, each
with one job. Findings go back to the builder until every check and review passes. Only then is
the change committed to a branch, for you to merge.

drover runs on [herdr-core](https://herdr.dev) (`hc`), so every agent is a live terminal. In the
Herdr app they appear under the coordinating agent: you can watch any of them, steer it, or take it
over.

## Why

Many developers run teams of agents by feel. drover follows the research summarised in
*5 agent orchestration patterns backed by research* (YK Sugi, Google Cloud):

- **Separate the builder and the verifier.** Models judge their own work poorly and favour their
  own output, so a fresh agent from another model family reviews.
- **Split work into lanes only when it splits cleanly.** Agents editing overlapping code do worse
  than one agent.
- **Best of N** when an automatic check can pick the winner.
- **A council of models** for open questions with no automatic check.
- **A team of reviewers**, each with a different job, for large changes.

drover picks the pattern per task, and enforces the parts that should not depend on a model's word.

## How it works

```
you ── /drover <goal> ──▶ coordinator (Claude Code, in a Herdr pane)
                            │ 1. triage: simple · medium · lanes · best of N · council
                            ▼
                 builder agent(s) in their own git worktrees      (pi, Codex, Claude, …)
                            │ 2. drover check: scope, acceptance command, score, change size
                            ▼
                 fresh reviewers of another model family           (1, or 4 roles if large)
                            │ 3. drover guard + verdict: read-only? evidence for every finding?
                            ├── findings ──▶ back to the builder that owns them, next round
                            ▼
                 4. commit to branch drover/<id>  ─▶  you merge
```

| Path | When | What runs |
|---|---|---|
| simple | small, obvious; tests give feedback | one builder (or the coordinator), check, commit |
| medium | a normal change | one builder, check, review, fix until everything passes |
| lanes | the work splits into parts with no shared files | one builder per lane, each in its own worktree; combined, then as medium |
| best of N | hard, with an automatic score | 2–5 tries (mix model families); the best passing score is kept, then as medium |
| council | hard and open-ended | each family proposes and judges the others blind; you approve a merged plan, built as medium |

## Requirements

- [herdr-core](https://herdr.dev) (`hc`) on PATH. The coordinating agent runs inside an hc
  terminal, for example a Herdr pane.
- Python 3.9+ and git. No other dependencies.
- At least two coding agents, ideally from different vendors. drover knows Claude Code, Codex, pi, omp,
  Gemini CLI, opencode and Letta Code, and any other can be added (see [Agents](#agents)).

## Install

```sh
git clone https://github.com/wangsoft/drover && cd drover && ./install.sh
```

This links the `drover` command into `~/.local/bin`, and the `/drover` skill into `~/.agents/skills`
(read by Codex, pi, Cursor, Gemini CLI and others) and `~/.claude/skills` (Claude Code). Re-run it
after moving the folder. Update with `git pull`; for a fixed release, check out its tag
(`git checkout v0.1.0`, see [Releases](https://github.com/wangsoft/drover/releases)). `drover --version` says which you have.

For an agent with another skills folder, add the skill with [`npx skills`](https://github.com/vercel-labs/skills):
`npx skills add wangsoft/drover`. It still needs the `drover` command from `./install.sh`. The
coordinator must be able to run `hc`: Claude Code and pi can; Codex can't from inside its
`workspace-write` sandbox.

## Install in Herdr

drover is made for [Herdr](https://herdr.dev): every builder and reviewer it starts shows up as a
terminal under the agent that started it.

1. Install the Herdr app from [herdr.dev](https://herdr.dev). In a Herdr terminal, check that
   `hc --version` prints a version.
2. In a Herdr terminal, run the install line above. Or let your agent do it: open Claude Code in a
   pane and ask *"Install drover from https://github.com/wangsoft/drover: clone it and run
   ./install.sh"*.
3. Start a new Claude Code session in a pane, so it loads the `/drover` skill.
4. While drover runs, the builders and reviewers are listed under that session in the Agents
   sidebar. Click one to peek at it (Keep gives it a tab of its own), or type in it to steer it.
   If `drover wait` reports one as `needs_look`, it is waiting at a prompt, such as a trust
   dialog: open it and answer.

## Quick start

In a git repository with a clean commit, open Claude Code in a Herdr pane and type:

```
/drover add export_csv(rows, path) to src/report.py, with tests
```

The coordinator says which path it chose and why. It then starts the builder and reviewers as
terminals you can see under it, and reports back with the branch, the commit, each round's
checks and verdicts, and which agents built and reviewed.

## Configure

drover uses the coding agents installed here; `drover setup` (which `install.sh` runs) chooses which
take part, and the default builder and reviewers. For more, copy `config.example.json` to
`~/.config/drover/config.json` (yours) or `<repo>/.drover.json` (per project; it wins):

```json
{
  "agents": {
    "pi":     { "argv": ["pi"], "vendor": "moonshot" },
    "claude": { "argv": ["claude", "--permission-mode", "auto"], "vendor": "anthropic" },
    "codex":  { "argv": ["codex", "--no-daemon", "--sandbox", "workspace-write", "--ask-for-approval", "never"], "vendor": "openai" }
  },
  "builder": "pi",
  "reviewers": ["codex", "claude"],
  "verify": "pytest -q"
}
```

| Field | Meaning |
|---|---|
| `agents` | `name → {argv, vendor}`. `argv` starts the agent interactively; the task is appended as its last argument. `vendor` is the model's maker. |
| `builder` | the agent that writes the change; may name a model and effort (see below) |
| `reviewers` | agents that review, rotated across roles. Any agent from a builder's vendor is skipped. |
| `roles` | review roles for large changes (`prompts/roles/<role>.md`); default security, edge cases, simplicity, UX |
| `large_lines` | changed lines from which one reviewer per role is used (default 300) |
| `max_rounds` | build/fix rounds before the user is asked (default 3) |
| `prepare` | run once in each new worktree (`uv sync`, `npm ci`): a worktree has only committed files, no installed dependencies. If it fails or leaves files git sees, `start` fails and removes the worktrees. Not run for a council. |
| `verify`, `allowed` | the project's acceptance command, and the globs a change may touch |
| `agents.<name>.only` | globs: the models offered for that agent (pi can list dozens) |
| `agents.<name>.models` | per model: `use`, `tier`, `cost`, `vendor`; yours win over the CLI's list and research |

Agents must not stop to ask permission: give each one flags that let it work in its worktree. To
choose models and efforts, see [Models and effort](#models-and-effort).

## Agents

drover isn't tied to any agent. It knows these, and uses the ones installed:

| Agent | Starts as | Gets its task | Model | Effort | Status to hc |
|---|---|---|---|---|---|
| Codex | `codex` (workspace-write sandbox) | last argument | `-m` | `-c model_reasoning_effort=` | yes |
| Claude Code | `claude --permission-mode auto` | last argument | `--model` | `--effort` | yes |
| pi | `pi` | last argument | `--model` | `--thinking` | yes |
| omp | `omp` | last argument | `--model` | `--thinking` | yes |
| Gemini CLI | `gemini --yolo` | last argument | `-m` | — | no |
| opencode | `opencode --auto` | `--prompt` | `-m` | — | no |
| Letta Code | `letta --new` | typed in once it is ready | `-m` | set inside letta | no |

`drover setup` lists them with their versions and asks which take part; `--probe` starts each once
with no task (no model call) to see whether it needs a login first.

An agent's turn is over when it says so to hc, or, for one that doesn't report a status, when its
result file is written and left alone for 3 seconds. One without a status that is stuck is found by
the dialog on its screen (trust, login), or by a screen that hasn't changed for 3 minutes with no
result (an error it can't report, such as a missing API key). Gemini CLI, opencode and Letta Code are checked against
their `--help` (versions in `drover/agents.json`).

Any other coding CLI can take part. Add the command that starts it interactively without asking
for permission; `task` is left out when the task is its last argument, or `"send"` to type it in:

```json
"agents": { "mycli": { "argv": ["mycli", "--yes"], "vendor": "acme",
                       "task": ["--prompt"], "model": ["--model", "{model}"] } }
```

## Models and effort

Anywhere drover takes an agent (`--agents`, `--agent`, `builder`, `reviewers`), it takes
`agent[:model][@effort]`. A plain `agent` uses its CLI's default model and effort.

```sh
drover build <id> --agents pi:openrouter/moonshotai/kimi-k3@high
drover review <id> --agent claude:opus@xhigh
```

drover passes them to Claude Code (`--model`, `--effort`), Codex (`-m`, `-c model_reasoning_effort=`)
and pi (`--model`, `--thinking`). For another CLI, give its agent templates:
`"model": ["--flag", "{model}"]`, `"effort": ["--flag", "{effort}"]`.

The coordinator picks a model and effort per task (a fast, cheap one for simple work, a strong one at
high effort for hard work and security reviews) from the menu:

```sh
drover models --refresh    # ask each CLI what it can run
drover models --research   # find what each model is for, on the web
drover models [agent...]   # the menu: maker, efforts, tier, cost, use
```

- `--refresh` asks each CLI: `claude --help`, `codex debug models`, `pi --list-models`. Codex says
  what each model is for; the others give names only. `install.sh` runs it.
- `--research` has an agent that can search the web (Claude Code by default; `--agent` picks
  another) look each model up. Every answer needs a source link, or it is dropped. It searches for
  the model's own name only, never the provider path, which can name a private server. Answers are
  kept for 90 days; models without one are researched on the next run.
- Results go to `~/.config/drover/models.json`. What you write under an agent's `models` wins.
- An unknown model or effort is refused before any agent starts. The reviewer rule uses the model's
  maker, from its name: pi running a Claude model can't be reviewed by Claude.

## Auto mode

`/drover --auto <goal>`: the coordinator asks you once, then works until there is a commit or a
reason to stop.

1. It shows its plan in one message: the path, the builders, who takes over if they can't finish
   (a stronger model or effort, then another vendor), the acceptance command, the allowed paths and
   the budget. For a council, it also asks what follows the vote: build the top proposal, build a
   plan it merges from the best ideas, or stop with the ranking. You confirm or change it.
2. Then `drover run` drives the loop with no model in it: build, check, review, fix, again. It
   answers the trust dialog an agent shows on a new worktree, and when builders use up their rounds,
   say CANNOT or get stuck, the next ones in `--escalate` take over with the edits so far and the
   problems still open.
3. It ends with a commit on `drover/<id>`, or stops (exit 4) when the budget (default 6 rounds,
   12 agents, 90 minutes) or the escalation list is used up. Either way you get a report, and nothing
   is merged or pushed.

```sh
drover start <id> --goal "..." --verify "pytest -q" --auto \
  --builders pi:openrouter/moonshotai/kimi-k3@medium --escalate codex@high claude:opus@xhigh \
  [--budget rounds=6 agents=12 minutes=90] [--council-plan top|merge|stop]
drover run <id>      # returns within --timeout (480 s); run it again while it says running
```

drover refuses auto mode without an acceptance command: with nothing to check, "done" means
nothing. Without `--auto`, `drover run` drives the same loop and returns at each decision for the
coordinator to ask you.

## Commands

The skill drives these. You can also run them yourself. Every command prints JSON; exit codes are
0 ok, 1 failed check or verdict, 2 usage error, 3 rounds used up (ask the user), 4 auto mode stopped.

```sh
drover start <id> --goal "..." [--verify "pytest -q"] [--allow "src/*" "tests/*"]
drover build <id> [--agents pi codex]   # builders, in their own hc terminals
drover wait <id>                        # until every agent of the step finished its turn
drover check <id>                       # scope, verify, score, combine parts, size the review
drover review <id>                      # fresh reviewers of another family; one per role if large
drover guard <id> [--restore]           # did anything edit the worktree since the check?
drover verdict <id>                     # did every reviewer pass, with evidence?
drover fix <id>                         # failures and findings, verbatim, to the builder that owns them
drover commit <id> -m "..."             # exactly the checked, reviewed tree
drover close <id>                       # end the agents; worktrees and branches stay
drover gc [--all] [--yes]               # preview cleanup of merged tasks
drover setup [--probe] [--agents a b] [--builder a] [--reviewers b]   # which agents take part
drover models [--refresh | --research] [agent...]   # see Models and effort
drover run <id> [--timeout 480]                     # the loop by itself, until done or a decision

drover start <id> --goal "..." --lane web "web/*" --lane api "api/*"    # lanes
drover start <id> --goal "..." --tries 3 --score "python3 bench.py"    # best of N
drover start <id> --goal "<question>" --council                        # council:
drover propose <id>; drover judge <id>; drover tally <id>              #   propose, judge blind, rank
```

`drover gc` lists tasks in the current repository, including legacy worktrees. `--all` also scans every repository
under the configured worktrees root. A task is eligible when each task and part branch is already merged into
the main checkout's `HEAD` or has been deleted, every worktree is clean, and each recorded terminal has finished
or been confirmed removed. Add `--yes` to remove eligible worktrees and their remaining branches.

## What drover enforces

The coordinator decides; `drover` checks. None of these rests on a model's word:

- **Isolation.** Builders work in `<root>/<repo-name>-<hash6>/<id>` on the branch `drover/<id>`.
  The `worktrees` config key sets `<root>` (default `~/.drover/worktrees`), and `<hash6>` is the first six
  hex digits of the SHA-1 hash of the resolved absolute path to the main checkout.
  Your checkout is never touched, and nothing is pushed or merged.
- **Scope.** Files outside `allowed` fail the check. A move counts as a removal plus an addition, so
  moving a file out of scope is caught.
- **Verify.** drover runs the acceptance command itself. Files it creates stay out of the commit. If
  it edits tracked files (a formatter, a snapshot update), the check fails, because those edits
  would go unchecked.
- **Another family reviews.** A reviewer from any kept builder's vendor is refused.
- **Reviewers are read-only.** `guard` compares the worktree with the checked tree. An edit voids
  the review and can be undone with `--restore`.
- **Evidence.** A finding without a `repro` or a `cite` makes the review invalid: it is run again,
  and its findings are not sent to the builder.
- **Reviews belong to one tree.** Each check voids the reviews of the tree before it. A commit needs
  passing reviews of exactly the tree that was checked.
- **Lanes** stay in their own globs. A lane touching another lane's file fails, and fixes go only to
  the lane that owns what failed.
- **Best of N.** drover verifies and scores every try itself. The highest passing score wins, the
  other builders are ended, and the winner stays the winner.
- **Council.** Proposals are relabelled A, B, C… before judging, and no judge sees a proposal from
  its own family.
- **The commit** contains exactly the checked, reviewed tree, plus a trailer naming the builders,
  the reviewers, the rounds and the acceptance command.

Agents report through files in `<worktree>/.drover/`. That folder ignores itself in git, so it never
shows up in the change, and it works inside sandboxes (such as Codex's) where `hc` cannot be
reached.

## Limits

- On first use in a repo, Claude Code asks whether to trust it. `drover wait` reports the
  agent as `needs_look`; answer once (`hc read <t>`, then `hc keys <t> ...`) and it remembers.
  Codex doesn't ask: drover trusts the folder it starts Codex in, for that session only. Codex then
  loads the repo's own `.codex` settings, so mind that when reviewing code you don't trust.
- `start` runs `prepare`, and `check` the acceptance command, in the foreground. For a slow suite, run
  `hc run -- drover check <id>` (the same for `start`) so the coordinator stays reachable.
- pi has no sandbox: its reviews rely on `guard`, not on being unable to write.
- Lanes and tries each get their own worktree (`<root>/<repo-name>-<hash6>/<id>--<part>`) and branch; `close`
  lists them. A worktree with untracked leftovers (`__pycache__`) needs
  `git worktree remove --force` once you have merged the task's branch.
- In a council, nothing checks that a proposal doesn't name its author (the prompt forbids it).
- pi's list doesn't say what its models are for, and can be long: set `only`, then
  `drover models pi --research`. `codex debug models` is a debugging command and may change.
- Best of N picks by the score alone. A score that doesn't measure what you want picks the wrong
  try. In one real run, the shortest try had renamed a public parameter, and review sent it back.

## Develop

```sh
python3 -m unittest discover tests   # a throwaway repo and a fake hc; no agents needed
```

Prompts are plain Markdown in `prompts/`; review roles are in `prompts/roles/`. To add a role, add a
file there and list it in `roles`.

## License

[MIT](LICENSE)

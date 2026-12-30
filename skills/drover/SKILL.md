---
name: drover
description: "Route a coding task by difficulty and run it with other agents over herdr-core (hc) — another agent builds in its own worktree (or several: parallel lanes, or best-of-N tries picked by a score; or a council of models proposes and judges blind), you check, fresh agents of a different model family review (more reviewers for bigger changes), findings go back until all pass. With --auto it asks once, then runs to a commit or a stop within a budget, stepping up to stronger models when builders can't finish. Use for \"/drover <goal>\", \"/drover --auto <goal>\", or when asked to delegate a change, get it built and reviewed by other agents, or use a builder/reviewer team."
---

# drover: you coordinate, other agents build and review

You are the coordinator. You decide; `drover` does the mechanical parts and is the only judge of
checks. You do not edit the project's files yourself (except on the simple path, below).

Requires: running inside an hc terminal (`$HC_TERMINAL_ID` set, e.g. a Herdr pane), `drover` on
PATH, and a clean commit to start from (the builder sees only committed work). If `drover` is
missing (this skill was installed alone, e.g. with `npx skills add`), tell the user to install it:
`git clone https://github.com/wangsoft/drover && cd drover && ./install.sh`. A coordinator in a
sandbox that can't reach `hc` (Codex's `workspace-write`) can't run drover.

## 1. Triage — pick one path, say which and why in one line

| The task | Path |
|---|---|
| One or two files, obvious fix, or tests give direct feedback | **simple** |
| A normal change that needs a second pair of eyes | **medium** (default) |
| Splits cleanly into parts with no shared files (web/, api/, docs/) | **lanes** |
| Hard, with an automatic score (benchmark, eval, size, speed) | **best of N** |
| Hard and open-ended (architecture, design) | **council**, then medium |

Parallel agents hurt when parts overlap or each step depends on the last; when unsure between
lanes and medium, pick medium. Lanes, best of N and council start several agents: say how many
before starting them.

Before starting, get from the user's message or the repo: the goal (precise, with the files or
behaviour it touches), the acceptance command (`.drover.json` `verify`, else ask; empty only if
the user says so), and allowed paths if the user limits scope. Pick a short id (`fix-login`).

### Choose agents, models and effort

Every place that takes an agent (`build --agents`, `review --agent`, `propose --agents`) takes a
spec `agent[:model][@effort]`: `pi:openrouter/moonshotai/kimi-k3@high`, `codex:gpt-6.2-astra@xhigh`,
`claude:opus`, `codex@low`. A plain `agent` uses its CLI's own default model and effort.

The agents are the ones the user chose in `drover setup` (any of Claude Code, Codex, pi, omp, Gemini
CLI, opencode, Letta Code, or their own). Run `drover models` once per task, after triage. It lists each agent's models with their maker
(`vendor`), efforts and, where known, `tier` (strong, balanced, fast), `cost` and `use`. Match them to
the task:
- simple: a `fast`, low-cost model, low effort.
- medium: a `balanced` model, its default effort.
- lanes: as medium per lane, or stronger for the lane that carries the design.
- best of N: different vendors, strong or balanced: diverse tries win more often than identical ones.
- council, and hard medium tasks: `strong` models, high effort.
- reviewers: never the builder's vendor (drover refuses it). A `balanced` model is enough for most
  roles; use a `strong` one, high effort, for security and for large changes.

Prefer what `use`/`tier` say over what a name suggests: names don't say which model is stronger.
With no `tier` or `use` for a model, choose from the ones that have them, or stay with the config's
`builder` and `reviewers`. Say which you chose and why, in one line, with the triage. If
`drover models` lists nothing, tell the user once that `drover models --refresh` (and
`--research`) would let you choose, and go on with the defaults.

## 2. Medium path

```sh
drover start <id> --goal "<goal>" [--verify "<cmd>"] [--allow "src/*" "tests/*"]
drover build <id>          # the builder agent starts in its own hc terminal
drover wait <id>           # returns when it has finished its turn
```

Then loop, at most `max_rounds` times (drover enforces it):

1. Read the builder's report (`build-report.md` in the task's out dir). "CANNOT" → go to step 4.
2. `drover check <id>` — scope, verify, size. For a slow verify, run it as
   `hc run --name <id>-check -- drover check <id>` so you stay reachable.
   - not ok → `drover fix <id>`, `drover wait <id>`, back to 1.
3. `drover review <id>` starts fresh reviewers: one general reviewer, or one per role when the
   change is large (`tier: roles`). Each is from a different model family than the builder.
   `drover wait <id>`, then `drover guard <id>`:
   - `edited` not empty → a reviewer changed the change: `drover guard <id> --restore`, and run
     those reviews again (`drover review <id> --roles <role>`).
   - only `new` (leftovers of a reviewer's test run) → `drover guard <id> --restore` removes them;
     the reviews stand.
   `drover verdict <id>`:
   - pass → step 5.
   - `redo` lists roles with a missing or malformed result → `drover review <id> --roles <those>`
     once; a second failure → step 4.
   - fail → `drover fix <id>` sends the findings verbatim; `drover wait <id>`; back to 1.
     You do not judge, trim or rewrite findings. The builder may argue one in its report; then you
     decide, and tell the user.
4. Needs the user (exit code 3, "CANNOT", the same finding two rounds running, an agent stuck): stop,
   show the reason and the last failure, and ask: retry with a note, or stop.
5. `drover commit <id> -m "<one-line summary>"`, then `drover close <id>`.

## 3. Simple path

`drover start`, make the change yourself in the worktree (or `drover build` for another agent),
`drover check <id>`, then `drover commit <id> -m "..." --no-review`.

## 4. Lanes

One builder per lane, each in its own worktree, owning only its globs; the parts are put
together in the task's worktree, verified together and reviewed as one change:

```sh
drover start <id> --goal "<the whole goal, with what each lane does and the interface between them>" \
  --lane web "web/*" --lane api "api/*" "tests/api/*" [--verify "<cmd>"]
drover build <id> [--agents pi codex]   # agents rotate across lanes
```

Then the medium loop from step 1. `check` fails a lane that touches another lane's files, and
`fix` sends each failure or finding only to the lane that owns the file (findings on no lane's
file go to all). If the lanes pass alone but fail together, every lane gets the failure: often
the interface in the goal was not precise enough — consider telling the user.

## 5. Best of N

The same task tried 2 to 5 times; the passing try with the highest score is kept:

```sh
drover start <id> --goal "<goal>" --tries 3 --score "<cmd printing a number last; higher is better>" \
  [--verify "<cmd>"]
drover build <id> --agents pi codex claude   # different families give different ideas
```

`check` verifies and scores every try, keeps the best (fewer changed lines breaks ties), ends the
other builders, and puts the winner into the task's worktree. Then the medium loop: review and
fixes go to the winner. Report every try's score. A score must measure what the user wants: if
none exists, this is not the path.

## 6. Council

Several model families propose, then judge each other's proposals with the authors hidden:

```sh
drover start <id> --goal "<the question>" --council
drover propose <id>       # one agent per vendor in the config (or --agents a b c)
drover wait <id>; drover guard <id>   # proposers must not edit
drover judge <id>         # each scores the others' proposals, blind
drover wait <id>
drover tally <id>         # ranking with authors revealed, and each one's best ideas
```

Read the top proposals and merge the strongest ideas into one plan (write it to a file). Show it
to the user with the ranking. Only after they approve: `drover close <id>`, then build it as a
medium task with `drover start <new id> --goal-file <plan>`. `tally` lists judges with a
malformed result under `redo`: run `drover judge` again only if most judges failed.

## 7. Auto mode: `/drover --auto <goal>`, or "just get it done"

Ask once, at the start; then nothing until the report.

1. Triage, choose agents and models (above), find the acceptance command, and set `--allow` to what
   the goal touches. No acceptance command found → it is part of the one question (drover refuses
   auto mode without one).
2. One message, one question: show the path, the builders, the escalation list (who takes over if
   they can't finish: a stronger model or effort, then another vendor, e.g.
   `codex:gpt-6.2-astra@high claude:opus@xhigh`), the acceptance command, the allowed paths and the
   budget (default `rounds=6 agents=12 minutes=90`). For a council, also ask what follows the vote:
   build the top proposal (`top`), build a plan you merge from the best ideas (`merge`), or stop
   with the ranking (`stop`). Ask the user to confirm or change any of it.
3. Start, then run until it returns something other than `running`:
   ```sh
   drover start <id> --goal "..." --verify "..." [--allow ...] [--lane ... | --tries N --score ... | --council] \
     --auto --builders <spec...> --escalate <spec...> [--budget rounds=6 agents=12 minutes=90] \
     [--council-plan top|merge|stop]
   drover run <id>        # returns within --timeout (480 s); "running" → run it again
   ```
   `drover run` builds, checks, reviews and sends fixes by itself, answers trust dialogs, and
   replaces builders that can't finish with the next in `--escalate`.
4. What it returns (`needs`), and what you do, without asking:
   - `commit`: `drover commit <id> -m "<summary>"`, `drover close <id>`, report.
   - `running`: `drover run <id>` again.
   - `plan` (council): `top` → `drover start <new id> --goal-file <the first proposal's file> --auto ...`
     with the same terms; `merge` → write the merged plan to a file, then the same. `drover run <new id>`.
   - `review_failed`, `reviewer_edits`: `drover review <id> --roles <roles> --agent <a reviewer of
     another vendor>`, then `drover run <id>`. A second time: stop and report.
   - `look`: an agent waits for something other than a trust dialog. `hc read <t> --lines 40`;
     answer only when the answer is obvious and safe, then `drover run <id>`; else stop and report.
   - exit 4 (`budget`, `exhausted`, `council_done`): stop and report.
5. Report as below, plus each escalation (`drover status <id>`, `escalations`) and the budget used.
   On a stop, also say what failed last and what you would try next. The branch and worktree stay.

## When `wait` says needs_look

An agent is `blocked` (asking permission), `error`, exited, or never took its task (`stalled`: a
trust or login dialog). Look with `hc read <terminal> --lines 40`. Answer a dialog yourself only
when the answer is obvious and safe (trusting the task's own worktree: `hc keys <t> enter`), then
`drover wait <id>` again. Anything else: ask the user. The user can watch or take over any
agent in Herdr (it is listed under you) or with `hc attach <t>`.

## Report to the user

Path chosen and why; the agents, models and efforts chosen and why; branch and commit; for lanes, each lane's builder; for best of N, every
try's score and the winner; files changed; the last lines of the verify output; each
round's check and verdict, with which agents built and reviewed; what is left uncommitted in the
worktree. Never push, merge or delete worktrees — the user does that (`close` lists them).

If a finding shows a rule that holds for the whole project, not a one-off slip, propose one line for its
`AGENTS.md` (or `CLAUDE.md`), which every builder reads first. Quote the finding; the user decides whether to add it.

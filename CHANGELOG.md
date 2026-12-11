# Changelog

Versions follow [semver](https://semver.org): before 1.0, a minor version may change commands,
config keys or the state file; each such change is listed here.

## 0.1.0 — 2026-12-11

The first release.

- **A builder/reviewer team over herdr-core.** Triage a task and run it on one of five paths:
  simple, medium (one builder), lanes (one builder per part), best of N (tries picked by a score) or
  a council (models propose and judge each other blind). drover checks scope, the acceptance command
  and size; fresh agents of another model family review until every check and review passes.
- **Any coding agent.** Claude Code, Codex, pi, omp, Gemini CLI, opencode and Letta Code are known;
  `drover setup` finds the installed ones and asks which take part, which builds and which review.
  Others are added in the config.
- **Models and effort per agent:** `agent[:model][@effort]` wherever drover takes an agent.
  `drover models --refresh` lists what each CLI can run; `--research` has a web-searching agent find
  what each model is for, with sources. Reviewers are never from the builder's model maker.
- **Auto mode** (`drover start --auto`, `drover run`): asks once, then builds, checks, reviews and
  fixes to a commit or a stop, stepping up to the next builder in `--escalate` within a budget of
  rounds, agents and minutes.
- **Worktrees in one place:** `~/.drover/worktrees/<repo>-<hash>/<task>` (config key `worktrees`).
- **Install** for every agent: `install.sh` links the command and the skill into `~/.agents/skills`
  and `~/.claude/skills`; `npx skills add wangsoft/drover` adds the skill alone.
- READMEs in English, Simplified Chinese, Japanese and Korean.

# Rules for coding agents working on drover

drover is a coordinator's tool: it starts other coding agents in hc (herdr-core) terminals, each in its own git
worktree, checks their work and has agents of another model family review it. This file is for an agent changing
drover itself. drover's own builder prompt tells agents to read it.

## Commands

```sh
cd tests && python3 -m unittest -q                           # the whole suite, about a minute; must pass
cd tests && python3 -m unittest -q test_run                  # one file while iterating
cd tests && python3 -m unittest test_run.RunTest.test_name   # one test
cd tests && /usr/bin/python3 -m unittest -q                  # the same on Python 3.9 (macOS's system Python)
bin/drover --help                                            # every command; each prints one JSON object
```

Run the tests from `tests/`: they import each other (`from test_drover import Base`).

## Layout

- `bin/drover`: the entry point; the code is in `drover/`.
- `drover/core.py`: config, hc calls, worktrees, task state, waiting for agents. `build.py` (start, build, check,
  fix, commit), `review.py` (review, guard, verdict, close, status), `council.py`, `run.py` (auto mode),
  `models.py` (agent specs and model lists), `setup.py`, `cli.py` (the commands and their arguments).
- `drover/agents.json`: the coding agents drover knows. Each entry is checked against that CLI's `--help` (or
  its source) and records the version in `checked`.
- `prompts/`: what the agents drover starts are told. `$name` placeholders are filled by `core.render`.
- `skills/drover/SKILL.md`: the coordinator's instructions. Keep its frontmatter valid YAML: quote values with `: `.
- Task state is `state.json` in `<worktree>/.drover/`; worktrees live in `~/.drover/worktrees/<repo>-<hash>/`.

## Rules

- Python 3.9 or later, standard library only. No dependency, no 3.10+ syntax (`match`, `X | Y` outside
  annotations); `from __future__ import annotations` makes the type hints work.
- A change in behaviour comes with a test. Tests never start a real agent or call a real hc: `tests/test_drover.py`
  `Base` puts a fake `hc` on `DROVER_HC`, fake agents on `DROVER_PATH`, the config in a temp `XDG_CONFIG_HOME` and
  the worktrees in a temp folder. The fake reads `FAKE_STATUS`, `FAKE_TURN`, `FAKE_SCREEN`, `FAKE_RUN_FILES`.
  Nothing a test does may touch the real `~/.drover` or `~/.config`.
- On macOS `/tmp` and `/var/folders` are links to `/private/...`: compare paths after `.resolve()`.
- Prove a new test can fail: break the code it covers once and see it fail, then restore it and `touch` the
  file (a restore within the same second can leave Python's bytecode cache on the broken version).
- The prompts in `prompts/` and `SKILL.md` are what agents read: change them only when the task is about them.
- Docs come in four languages: `README.md`, `README.zh-CN.md`, `README.ja.md`, `README.ko.md`. A change to one
  is made to all four, each in its own language.
- The version lives only in `drover/__init__.py`. `CHANGELOG.md` gets its section when a version is released;
  `scripts/release.sh` releases. Never tag, push or release unless asked.
- Keep lines to about 120 characters. Comments say why, not what.
- Commit messages: `<type>: <description>` (feat, fix, refactor, docs, test, chore, perf, ci).
- Leave the worktree with only the change: no caches, logs or scratch scripts.

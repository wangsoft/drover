"""drover: the deterministic half of agent orchestration over herdr-core (`hc`).

The coordinating agent decides (how hard a task is, what to do with findings). drover does the
parts that must not depend on a model's word: worktrees, launching agents in hc terminals,
waiting for them, scope and verify checks, scores, review-size tiers, catching reviewers that
edit, blind judging, and committing only what was checked.

Every command prints one JSON object. Exit codes: 0 ok, 1 check/verdict failed, 2 usage or
setup error, 3 needs the user (rounds used up), 4 stopped (auto: budget or escalation used up).
"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import __version__, build, council, gc, models, review, run, setup
from .core import Fail, git, load_config, out


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="drover", description=__doc__.split("\n\n")[0])
    p.add_argument("--version", action="version", version=f"drover {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def cmd(name, fn, help, *args):
        s = sub.add_parser(name, help=help)
        s.add_argument("id")
        s.set_defaults(fn=fn)
        return s

    s = cmd("start", build.cmd_start, "new task: worktree + branch drover/<id> from HEAD")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--goal")
    g.add_argument("--goal-file", help="the goal is this file's text (an approved plan)")
    s.add_argument("--verify", help="acceptance command (default: config)")
    s.add_argument("--allow", nargs="+", help="globs the change may touch (default: config, else anywhere)")
    s.add_argument("--lane", action="append", nargs="+", metavar="NAME GLOB",
                   help="a lane: its name and the globs only it may change (repeat per lane)")
    s.add_argument("--tries", type=int, help="best of N: this many independent tries (2-5)")
    s.add_argument("--score", help="best of N: command whose last line is a number, higher is better")
    s.add_argument("--council", action="store_true", help="propose and judge only; nothing is built")
    s.add_argument("--builders", nargs="+", metavar="SPEC", help="the first builders (default: config builder)")
    s.add_argument("--auto", action="store_true", help="drover run goes on without asking, within the budget")
    s.add_argument("--budget", nargs="+", metavar="K=N", help="auto: rounds=6 agents=12 minutes=90")
    s.add_argument("--escalate", nargs="+", metavar="SPEC",
                   help="auto: builders to switch to, in order, when the current ones can't finish")
    s.add_argument("--council-plan", choices=["top", "merge", "stop"],
                   help="auto council: build the top proposal, a merged plan, or stop after the vote")
    s = cmd("build", build.cmd_build, "start the builders in hc terminals")
    s.add_argument("--agents", nargs="+", help="builders as agent[:model][@effort], rotated across lanes or tries")
    s.add_argument("--parts", nargs="+", help="only these parts: their builders are replaced, edits kept")
    s = cmd("wait", build.cmd_wait, "until the last step's agents finished their turn")
    s.add_argument("--timeout", type=int, default=900)
    cmd("check", build.cmd_check, "stage, scope, verify, score, integrate, size the review")
    s = cmd("review", review.cmd_review, "start fresh read-only reviewers for this round")
    s.add_argument("--agent", help="agent[:model][@effort]")
    s.add_argument("--roles", nargs="+")
    s = cmd("guard", review.cmd_guard, "did anything edit the worktree since the check?")
    s.add_argument("--restore", action="store_true")
    cmd("verdict", review.cmd_verdict, "read this round's review results")
    cmd("fix", build.cmd_fix, "send the failures to the builders that own them; next round")
    s = cmd("commit", review.cmd_commit, "commit exactly the checked, reviewed tree")
    s.add_argument("-m", "--message", required=True)
    s.add_argument("--no-review", action="store_true")
    cmd("close", review.cmd_close, "end the task's agent terminals")
    s = sub.add_parser("gc", help="list task worktrees eligible for cleanup")
    s.add_argument("--all", action="store_true", help="include every repository under the worktrees root")
    s.add_argument("--yes", action="store_true", help="remove eligible worktrees and branches")
    s.set_defaults(fn=gc.cmd_gc)
    cmd("status", review.cmd_status, "the task's state")
    s = cmd("run", run.cmd_run, "go on by itself until done or something needs a judgement (auto: within budget)")
    s.add_argument("--timeout", type=int, default=480,
                   help="longest wait in this call; then it returns needs: running (run it again to go on)")
    s = cmd("propose", council.cmd_propose, "council: each agent writes a proposal")
    s.add_argument("--agents", nargs="+", help="default: one agent per vendor in the config")
    cmd("judge", council.cmd_judge, "council: each agent scores the others' proposals, authors hidden")
    cmd("tally", council.cmd_tally, "council: the ranking, authors revealed")
    s = sub.add_parser("models", help="each agent's models and efforts; --refresh lists them, --research "
                                      "looks up what each is for")
    s.add_argument("agents", nargs="*", help="only these agents (default: all in the config)")
    s.add_argument("--refresh", action="store_true", help="ask each agent's CLI what it can run")
    s.add_argument("--research", action="store_true", help="have a web-searching agent find what each model is for")
    s.add_argument("--agent", help="the researcher, agent[:model][@effort] (default: the first with \"search\")")
    s.add_argument("--timeout", type=int, default=1800)
    s.set_defaults(fn=cmd_models)
    s = sub.add_parser("setup", help="find the installed coding agents and choose which take part")
    s.add_argument("--agents", nargs="+", help="these take part (default: ask, or every installed one)")
    s.add_argument("--builder", help="the default builder")
    s.add_argument("--reviewers", nargs="+", help="the default reviewers")
    s.add_argument("--probe", action="store_true", help="start each once, with no task, to see if it needs a login")
    s.add_argument("--yes", action="store_true", help="don't ask: every installed agent takes part")
    s.set_defaults(fn=setup.cmd_setup)
    return p


def cmd_models(a) -> None:
    """Works outside a git repository too: then only your own config is read."""
    top = git(Path.cwd(), "rev-parse", "--show-toplevel", check=False).strip()
    models.cmd_models(a, load_config(Path(top) if top else None))


def main() -> None:
    a = parser().parse_args()
    try:
        a.fn(a)
    except Fail as e:
        out({"error": str(e)}, 2)

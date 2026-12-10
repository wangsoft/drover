"""Council, for hard tasks with no automatic score (architecture, design):
several model families each propose, each judges the others' proposals with the authors hidden,
the votes are tallied. The coordinator merges the best ideas into a plan for the user to approve;
the approved plan is then built as a normal task (`drover start <id> --goal-file plan.md`).
"""
from __future__ import annotations

import json
import random
import re
import shutil
import string
from pathlib import Path

from .core import Fail, launch, load, load_config, out, render, save
from .models import resolve, vendor_of


def fsname(spec: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", spec)  # claude:opus@high -> claude_opus_high


def slug(agent: str) -> str:
    return re.sub(r"[^a-z0-9]", "", agent.lower())[:8] or "agent"


def default_proposers(cfg: dict) -> list[str]:
    """One agent per vendor: the builder, the reviewers, then any other configured agent."""
    seen, picked = set(), []
    for key in [cfg["builder"], *cfg["reviewers"], *cfg["agents"]]:
        vendor = vendor_of(cfg, key)
        if vendor and vendor not in seen:
            seen.add(vendor)
            picked.append(key)
    return picked


def council_task(tid: str) -> tuple[dict, Path, dict]:
    st, d = load(tid)
    if st["mode"] != "council":
        raise Fail(f"{tid} is not a council task (start it with --council)")
    return st, d, load_config(Path(st["repo"]))


def cmd_propose(a) -> None:
    st, d, cfg = council_task(a.id)
    agents = a.agents or default_proposers(cfg)
    if len(agents) < 2:
        raise Fail("a council needs at least two agents (of different vendors, ideally)")
    resolved = {key: resolve(cfg, key) for key in agents}  # all valid before any starts
    st["pending"] = []
    proposers = {}
    for i, key in enumerate(agents):
        result = d / f"proposal-{fsname(key)}.md"
        result.unlink(missing_ok=True)
        prompt = render("propose.md", goal=st["goal"], worktree=st["worktree"], result=result)
        t = launch(st, f"{a.id}-p{i + 1}-{slug(key)}", st["worktree"], resolved[key]["argv"], prompt,
                   resolved[key]["task"], result)
        proposers[key] = {"terminal": t, "result": str(result), "vendor": resolved[key]["vendor"]}
    st["council"] = {"proposers": proposers}
    save(st, d)
    out({"proposers": [{"agent": k, **v} for k, v in proposers.items()], "next": f"drover wait {a.id}"})


def cmd_judge(a) -> None:
    st, d, cfg = council_task(a.id)
    proposers = st["council"].get("proposers") or {}
    missing = [Path(p["result"]).name for p in proposers.values() if not Path(p["result"]).exists()]
    if not proposers or missing:
        raise Fail(f"missing proposals: {', '.join(missing) or 'run `drover propose` first'}")
    authors = random.sample(list(proposers), len(proposers))  # who gets which letter: nobody can tell
    blind = dict(zip(string.ascii_uppercase, authors))
    (d / "blind").mkdir(exist_ok=True)
    for letter, author in blind.items():
        shutil.copyfile(proposers[author]["result"], d / "blind" / f"{letter}.md")
    st["pending"] = []
    judges = {}
    vendor = lambda k: proposers[k].get("vendor") or vendor_of(cfg, k) or k  # noqa: E731
    for i, key in enumerate(proposers):  # each judges, never a proposal of its own family
        letters = [L for L, author in blind.items() if vendor(author) != vendor(key)]
        if not letters:
            continue
        result = d / f"judge-{fsname(key)}.json"
        result.unlink(missing_ok=True)
        files = "\n".join(f"- {L}: {d / 'blind' / f'{L}.md'}" for L in letters)
        prompt = render("judge.md", goal=st["goal"], worktree=st["worktree"], files=files, result=result,
                        example=json.dumps({"scores": {L: 7 for L in letters}, "best_ideas": {L: "..." for L in letters}}))
        r = resolve(cfg, key)
        t = launch(st, f"{a.id}-j{i + 1}-{slug(key)}", st["worktree"], r["argv"], prompt, r["task"], result)
        judges[key] = {"terminal": t, "result": str(result), "letters": letters}
    st["council"].update(blind=blind, judges=judges)
    save(st, d)
    out({"judges": [{"agent": k, "terminal": v["terminal"], "judges": v["letters"]} for k, v in judges.items()],
         "next": f"drover wait {a.id}"})


def read_judge(path: str, letters: list[str]) -> dict | None:
    try:
        r = json.loads(Path(path).read_text())
        scores = r["scores"]
        if sorted(scores) != sorted(letters) or not all(
                isinstance(v, (int, float)) and 1 <= v <= 10 for v in scores.values()):
            return None
        return r
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def cmd_tally(a) -> None:
    st, d, cfg = council_task(a.id)
    judges, blind = st["council"].get("judges"), st["council"].get("blind")
    if not judges:
        raise Fail("no judges yet: run `drover judge` first")
    votes = {L: [] for L in blind}
    ideas = {L: [] for L in blind}
    redo = []
    for key, j in judges.items():
        r = read_judge(j["result"], j["letters"])
        if r is None:
            redo.append(key)
            continue
        for L, score in r["scores"].items():
            votes[L].append(score)
            idea = (r.get("best_ideas") or {}).get(L)
            if idea:
                ideas[L].append(idea)
    ranking = sorted(({"letter": L, "author": blind[L], "mean": round(sum(v) / len(v), 2) if v else None,
                       "scores": v, "best_ideas": ideas[L], "proposal": st["council"]["proposers"][blind[L]]["result"]}
                      for L, v in votes.items()), key=lambda x: -(x["mean"] or 0))
    out({"ranking": ranking, "redo": redo,
         "next": "merge the best ideas into a plan, ask the user, then `drover start <new id> --goal-file <plan>`"},
        1 if redo else 0)

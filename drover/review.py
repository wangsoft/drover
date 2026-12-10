"""Reviewing and finishing: fresh reviewers of another model family, the guard, the verdict, commit."""
from __future__ import annotations

import json
from pathlib import Path

from .core import (PROMPTS, Fail, end_terminal, git, launch, load, load_config, out, render,
                   save, stage)
from .models import resolve, vendor_of


def builder_vendors(st: dict) -> set[str]:
    return {st["parts"][n]["vendor"] for n in st.get("selected") or [] if st["parts"][n]["vendor"]}


def pick_reviewer(cfg: dict, vendors: set[str], index: int, forced: str | None) -> str:
    if forced:
        if resolve(cfg, forced)["vendor"] in vendors:
            raise Fail(f"{forced!r} is a builder's vendor ({', '.join(sorted(vendors))}); a model judging its "
                       "own family's work is the bias this avoids")
        return forced
    ok = [k for k in cfg["reviewers"] if vendor_of(cfg, k) not in vendors]
    if not ok:
        raise Fail(f"no reviewer in {cfg['reviewers']} has a vendor other than the builders' "
                   f"({', '.join(sorted(vendors))})")
    return ok[index % len(ok)]


def cmd_review(a) -> None:
    st, d = load(a.id)
    cfg = load_config(Path(st["repo"]))
    if not st.get("check_ok"):
        raise Fail("run `drover check` first: only a change that passed its checks is reviewed")
    rnd = str(st["round"])
    roles = a.roles or (["general"] if st["tier"] == "single" else cfg["roles"])
    vendors = builder_vendors(st)
    st["pending"] = []
    started = []
    for i, role in enumerate(roles):
        role_file = PROMPTS / "roles" / f"{role}.md"
        if not role_file.exists():
            raise Fail(f"no role {role!r} in {PROMPTS / 'roles'}")
        key = pick_reviewer(cfg, vendors, i, a.agent)
        result = d / f"review-r{rnd}-{role}.json"
        result.unlink(missing_ok=True)
        prev = st["reviews"].get(str(st["round"] - 1), {}).get(role)
        previous = ""
        if prev and Path(prev["result"]).exists():
            previous = render("review-again.md", round=rnd, prev_tree=st["trees"][str(st["round"] - 1)],
                              tree=st["checked_tree"], worktree=st["worktree"],
                              findings=Path(prev["result"]).read_text())
        prompt = render("review.md", worktree=st["worktree"], base=st["base"], goal=st["goal"],
                        verify=st["verify"] or "(none)", files="\n".join(st["files"]), result=result,
                        role=role_file.read_text(), previous=previous)
        r = resolve(cfg, key)
        t = launch(st, f"{a.id}-r{rnd}-{role.replace('_', '')}", st["worktree"], r["argv"], prompt, r["task"], result)
        st["reviews"].setdefault(rnd, {})[role] = {"agent": key, "terminal": t, "result": str(result)}
        started.append({"role": role, "agent": key, "terminal": t})
    save(st, d)
    out({"round": st["round"], "reviewers": started, "next": f"drover wait {a.id}"})


def cmd_guard(a) -> None:
    """Did anything change the worktree since the check? --restore puts it back.

    edited: files of the checked tree modified or deleted (a reviewer editing: the review is void).
    new: files that were not there (often a reviewer's test run leftovers): removed on --restore."""
    st, d = load(a.id)
    w = st["worktree"]
    if not st.get("checked_tree"):
        raise Fail("nothing checked yet")
    stage(w, st["byproducts"])
    edited, new = [], []
    for line in git(w, "diff", "--cached", "--name-status", "--no-renames", st["checked_tree"]).splitlines():
        status, path = line.split("\t", 1)
        (new if status == "A" else edited).append(path)
    if (edited or new) and a.restore:
        git(w, "read-tree", "--reset", "-u", st["checked_tree"])
    clean = not edited and not new
    out({"clean": clean, "edited": edited, "new": new, "restored": bool(not clean and a.restore)},
        0 if clean else 1)


def read_review(path: str) -> dict:
    try:
        r = json.loads(Path(path).read_text())
    except FileNotFoundError:
        return {"verdict": "MISSING", "findings": []}
    except json.JSONDecodeError as e:
        return {"verdict": "INVALID", "error": str(e), "findings": []}
    findings = r.get("findings") or []
    if r.get("verdict") not in ("PASS", "FAIL") or any(not (f.get("repro") or f.get("cite")) for f in findings):
        return {"verdict": "INVALID", "error": "needs verdict PASS|FAIL and repro or cite on every finding",
                "findings": findings}
    return r


def passed(r: dict) -> bool:
    return r["verdict"] == "PASS" and not r.get("findings")


def cmd_verdict(a) -> None:
    st, d = load(a.id)
    roles = st["reviews"].get(str(st["round"]), {})
    if not roles:
        raise Fail("no review in this round")
    res = {role: read_review(r["result"]) for role, r in roles.items()}
    summary = {role: {"verdict": r["verdict"], "findings": len(r.get("findings", [])),
                      "agent": roles[role]["agent"], **({"error": r["error"]} if "error" in r else {})}
               for role, r in res.items()}
    ok = all(passed(r) for r in res.values())
    redo = [role for role, r in res.items() if r["verdict"] in ("MISSING", "INVALID")]
    out({"pass": ok, "round": st["round"], "roles": summary, "redo": redo}, 0 if ok else 1)


def cmd_commit(a) -> None:
    st, d = load(a.id)
    w = st["worktree"]
    if not st.get("check_ok"):
        raise Fail("the last check did not pass")
    if stage(w, st["byproducts"]) != st["checked_tree"]:
        raise Fail("the worktree changed since the check: run `drover guard --restore` or check again")
    reviews = st["reviews"].get(str(st["round"]), {})
    reviewers = sorted({r["agent"] for r in reviews.values()})
    if not a.no_review:
        if not reviews:
            raise Fail("no review in this round (use --no-review only for simple tasks)")
        bad = [role for role, r in reviews.items() if not passed(read_review(r["result"]))]
        if bad:
            raise Fail(f"not every reviewer passed: {', '.join(bad)}")
    builders = "+".join(st["parts"][n]["agent"] or "main agent" for n in st["selected"] or [])
    trailer = (f"drover: built by {builders or 'main agent'}, "
               f"reviewed by {'+'.join(reviewers) if reviewers and not a.no_review else 'nobody (simple)'}, "
               f"{st['round']} round(s); verify: {st['verify'] or 'none'}")
    git(w, "commit", "-q", "-m", a.message, "-m", st["goal"], "-m", trailer)
    sha = git(w, "rev-parse", "HEAD").strip()
    st["commit"] = sha
    save(st, d)
    out({"commit": sha, "branch": st["branch"], "worktree": w,
         "left_over": [f for f in git(w, "status", "--porcelain").splitlines() if f]})


def cmd_close(a) -> None:
    """End this task's agent terminals. Worktrees and branches stay for you to merge or remove."""
    st, d = load(a.id)
    ts = [p["terminal"] for p in st["parts"].values() if p["terminal"]]
    ts += [r["terminal"] for rnd in st["reviews"].values() for r in rnd.values()]
    ts += [r["terminal"] for step in st["council"].values() for r in step.values() if isinstance(r, dict)]
    for t in ts:
        end_terminal(t)
    out({"closed": ts, "worktrees": sorted({st["worktree"], *(p["worktree"] for p in st["parts"].values())}),
         "branch": st["branch"]})


def cmd_status(a) -> None:
    st, _ = load(a.id)
    out(st)

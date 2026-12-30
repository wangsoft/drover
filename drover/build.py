"""Building: start a task, run its builders (one, lanes or tries), wait, check, send fixes.

A task has parts. Each part is one builder in one worktree:
  single  one part, "build", working in the task's own worktree;
  lanes   one part per lane, each in its own worktree, owning only its globs; all are kept;
  best    N tries of the same task; the passing try with the highest score is kept.
The task's worktree always holds the base plus the kept parts' changes: that is what is
verified, reviewed and committed. Fixes go back to the part that owns what failed.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .core import (PART_RE, Fail, apply_diff, changed_files, changed_lines, check_id, discard_worktree,
                   end_terminal, git, hc, launch, legacy_worktree_of, load, load_config, main_repo, matches, needs_look,
                   new_worktree, out, out_dir, prepare, render, run_shell, run_verify, save, stage, term_info,
                   verify_reasons, wait_terminal, worktree_of)
from .models import resolve
from .review import read_review


def cmd_start(a) -> None:
    repo = main_repo()
    cfg = load_config(repo)
    check_id(a.id)
    modes = [m for m, on in (("lanes", a.lane), ("best", a.tries), ("council", a.council)) if on]
    if len(modes) > 1:
        raise Fail("pick one of --lane, --tries, --council")
    mode = modes[0] if modes else "single"
    goal = Path(a.goal_file).read_text().strip() if a.goal_file else a.goal
    if mode == "best" and not a.score:
        raise Fail("--tries needs --score: a command whose last output line is a number, higher is better")
    if mode == "best" and not 2 <= a.tries <= 5:
        raise Fail("--tries is 2 to 5")
    lanes = {}
    for lane in a.lane or []:
        if len(lane) < 2 or not PART_RE.match(lane[0]) or lane[0] in lanes:
            raise Fail(f"bad lane {lane}: --lane NAME GLOB [GLOB...], NAME 1-8 of a-z 0-9, unique")
        lanes[lane[0]] = lane[1:]
    auto = start_auto(a, cfg, mode, a.verify if a.verify is not None else cfg["verify"])
    root = cfg["worktrees"]
    w = worktree_of(repo, a.id, root=root)
    for path in (w, legacy_worktree_of(repo, a.id)):
        if path.exists():
            raise Fail(f"task {a.id!r} exists ({path}); pick another id")

    base = git(repo, "rev-parse", "HEAD").strip()
    dirty = bool(git(repo, "status", "--porcelain").strip())
    new_worktree(repo, w, f"drover/{a.id}", base)
    names = {"single": {"build": []}, "lanes": lanes, "best": {f"try{i + 1}": [] for i in range(a.tries or 0)},
             "council": {}}[mode]
    parts = {}
    for name, globs in names.items():
        pw = w if mode == "single" else worktree_of(repo, a.id, name, root=root)
        if pw != w:
            new_worktree(repo, pw, f"drover/{a.id}--{name}", base)
        parts[name] = {"worktree": str(pw), "globs": globs, "agent": None, "vendor": None, "terminal": None,
                       "byproducts": [], "reasons": [], "tree": None, "score": None, "verify": None}
    if cfg["prepare"] and mode != "council":  # a council only reads
        made = {w: f"drover/{a.id}", **{Path(p["worktree"]): f"drover/{a.id}--{n}" for n, p in parts.items()
                                        if p["worktree"] != str(w)}}
        try:
            prepare(list(made), cfg["prepare"], cfg["verify_timeout"])
        except BaseException:  # Ctrl-C too: a half-prepared task would only hold its id
            for path, branch in made.items():
                discard_worktree(repo, path, branch)
            raise
    st = {
        "id": a.id, "mode": mode, "goal": goal, "repo": str(repo), "worktree": str(w), "branch": f"drover/{a.id}",
        "base": base, "verify": a.verify if a.verify is not None else cfg["verify"],
        "allowed": a.allow if a.allow else cfg["allowed"], "score": a.score, "round": 1, "parts": parts,
        "selected": None, "checked_tree": None, "trees": {}, "check_ok": None, "byproducts": [], "reviews": {},
        "pending": [], "council": {}, "auto": auto, "rung": 0, "rung_round": 1, "builders": a.builders,
    }
    if mode == "council":  # nothing is built: proposers and judges must leave the base as it is
        st["checked_tree"] = git(w, "rev-parse", f"{base}^{{tree}}").strip()
    save(st, out_dir(w))
    out({"id": a.id, "mode": mode, "worktree": str(w), "branch": st["branch"], "base": base,
         "out": str(out_dir(w)), "parts": {n: p["worktree"] for n, p in parts.items()},
         "note": "uncommitted changes in your checkout are NOT in the worktree" if dirty else None})


BUDGET = {"rounds": 6, "agents": 12, "minutes": 90}


def start_auto(a, cfg: dict, mode: str, verify: str) -> dict | None:
    """Auto mode's terms, all settled before anything starts: nothing is asked after this."""
    if not a.auto:
        if a.budget or a.escalate or a.council_plan:
            raise Fail("--budget, --escalate and --council-plan go with --auto")
        return None
    if not verify and mode != "council":
        raise Fail("auto mode needs an acceptance command (--verify, or `verify` in the config): ask the user")
    if mode == "council" and not a.council_plan:
        raise Fail("auto council: ask the user what follows the vote, then pass --council-plan top|merge|stop")
    budget = dict(BUDGET)
    for item in a.budget or []:
        k, _, v = item.partition("=")
        if k not in BUDGET or not v.isdigit() or int(v) < 1:
            raise Fail(f"bad budget {item!r}: rounds=N agents=N minutes=N")
        budget[k] = int(v)
    for spec in [*(a.builders or []), *(a.escalate or [])]:
        resolve(cfg, spec)  # a typo found now, not an hour in
    return {"budget": budget, "escalate": a.escalate or [], "council_plan": a.council_plan,
            "started": time.time(), "agents": 0}


def part_scope(st: dict, name: str) -> str:
    globs = st["parts"][name]["globs"] or st["allowed"]
    return ", ".join(globs) or "anywhere in the repository"


def build_note(st: dict, name: str) -> str:
    if st["mode"] == "lanes":
        others = "; ".join(f"{n} ({', '.join(p['globs'])})" for n, p in st["parts"].items() if n != name)
        return (f"You are the builder of the lane \"{name}\". Other builders work at the same time on the other "
                f"lanes, each in its own worktree: {others}. Do not change their files. Where your part depends "
                "on theirs, follow the interface the task describes and say what you assumed in your report.")
    if st["mode"] == "best":
        return ("Other agents try the same task independently, each in its own worktree. Of the tries that pass "
                f"the acceptance command, the one with the highest score from `{st['score']}` (its last output "
                "line, a number; higher is better) is kept. You may run it to measure your own.")
    return ""


def term_name(st: dict, name: str) -> str:
    return {"single": f"{st['id']}-build", "lanes": f"{st['id']}-b-{name}", "best": f"{st['id']}-{name}"}[st["mode"]]


def cmd_build(a) -> None:
    st, d = load(a.id)
    if st["mode"] == "council":
        raise Fail("a council task builds nothing: use `drover propose`")
    cfg = load_config(Path(st["repo"]))
    agents = [resolve(cfg, spec) for spec in a.agents or st.get("builders") or [cfg["builder"]]]
    names = a.parts or list(st["parts"])
    unknown = [n for n in names if n not in st["parts"]]
    if unknown:
        raise Fail(f"no part {', '.join(unknown)}; parts: {', '.join(st['parts'])}")
    left = feedback_targets(st) if a.parts else {}  # what the builder being replaced left unsolved
    st["pending"] = []
    started = []
    for i, name in enumerate(names):
        part = st["parts"][name]
        r = agents[i % len(agents)]
        if part["terminal"]:
            end_terminal(part["terminal"])
        report = out_dir(part["worktree"]) / "build-report.md"
        report.unlink(missing_ok=True)
        note = build_note(st, name)
        if a.parts:
            note += ("\n\nAnother builder worked on this before you; its edits are still in the worktree. Keep "
                     "what is right and finish the task." + ("\nProblems still open:\n" + "\n".join(left[name])
                                                                if left.get(name) else ""))
        prompt = render("build.md", goal=st["goal"], worktree=part["worktree"], base=st["base"],
                        allowed=part_scope(st, name), verify=st["verify"] or "(none)", report=report,
                        note=note.strip())
        t = launch(st, term_name(st, name), part["worktree"], r["argv"], prompt, r["task"], report)
        part.update(agent=r["spec"], vendor=r["vendor"], terminal=t)
        started.append({"part": name, "agent": r["spec"], "terminal": t, "report": str(report)})
    if a.parts:  # a new attempt: its rounds count afresh, and the last check is no longer current
        st["round"] += 1
        st.update(rung=st.get("rung", 0) + 1, rung_round=st["round"], check_ok=None)
    save(st, d)
    out({"builders": started, "next": f"drover wait {a.id}"})


def cmd_wait(a) -> None:
    """Until every terminal of the last step has taken a turn and stopped working."""
    st, d = load(a.id)
    began = time.time()
    results = [wait_terminal(p, began, began + a.timeout) for p in st["pending"]]
    running = [r["name"] for r in results if not r["done"] and not r["stalled"]]
    look = [r["name"] for r in results if needs_look(r)]
    settled = not running and not look
    if settled:
        st["pending"] = []
        save(st, d)
    out({"settled": settled, "running": running, "needs_look": look, "terminals": results}, 0 if settled else 1)


def check_part(st: dict, cfg: dict, name: str) -> list[str]:
    """Stage a part and check its scope; a try also runs verify and its score. Returns its files."""
    p = st["parts"][name]
    if st["mode"] == "single":  # the part is the task's own worktree: same verify leftovers
        p["byproducts"] = st["byproducts"]
    p["tree"] = stage(p["worktree"], p["byproducts"])
    files = changed_files(p["worktree"], st["base"])
    p["lines"] = changed_lines(p["worktree"], st["base"])
    p["reasons"], p["verify"], p["score"] = [], None, None
    if not files:
        p["reasons"].append("no file was changed")
    outside = [f for f in files if (p["globs"] and not matches(f, p["globs"]))
               or (st["allowed"] and not matches(f, st["allowed"]))]
    if outside:
        p["reasons"].append("outside your allowed paths, restore these to the base: " + ", ".join(outside))
    if st["mode"] == "best" and not p["reasons"]:
        if st["verify"]:
            p["verify"] = run_verify(st["verify"], p["worktree"], p["byproducts"], cfg["verify_timeout"])
            p["reasons"] += verify_reasons(p["verify"])
        if not p["reasons"]:
            code, output = run_shell(st["score"], p["worktree"], cfg["verify_timeout"])
            last = (output.strip().splitlines() or [""])[-1]
            try:
                p["score"] = float(last) if code == 0 else None
            except ValueError:
                p["score"] = None
            if p["score"] is None:
                p["reasons"].append(f"score command gave no number (exit {code}, last line {last!r})")
    return files


def select(st: dict, names: list[str]) -> list[str] | None:
    parts = st["parts"]
    if st["mode"] == "best":
        if st["selected"]:
            return st["selected"] if not parts[st["selected"][0]]["reasons"] else None
        ok = [n for n in names if not parts[n]["reasons"]]
        if not ok:
            return None
        winner = max(ok, key=lambda n: (parts[n]["score"], -parts[n]["lines"]))
        for n in names:  # the others are done for: free their agents
            if n != winner and parts[n]["terminal"]:
                end_terminal(parts[n]["terminal"])
        return [winner]
    return names if all(not parts[n]["reasons"] for n in names) else None


def integrate(st: dict) -> None:
    """The task's worktree := the base plus every kept part's change."""
    w = st["worktree"]
    git(w, "read-tree", "--reset", "-u", st["base"])
    # The last verify's leftovers go: a part may now add one of those paths for real, and the
    # verify that follows records its own.
    for f in st["byproducts"]:
        if (Path(w) / f).is_file():
            (Path(w) / f).unlink()
    st["byproducts"] = []
    for name in st["selected"]:
        apply_diff(w, st["base"], st["parts"][name]["tree"])


def cmd_check(a) -> None:
    st, d = load(a.id)
    if st["mode"] == "council":
        raise Fail("a council task has nothing to check: use `drover tally`")
    cfg = load_config(Path(st["repo"]))
    names = st["selected"] if st["mode"] == "best" and st["selected"] else list(st["parts"])
    files_of = {n: check_part(st, cfg, n) for n in names}
    if st["mode"] == "lanes":  # two lanes may own the same file only if one of them leaves it alone
        for f in {f for fs in files_of.values() for f in fs}:
            owners = [n for n in names if f in files_of[n] and matches(f, st["parts"][n]["globs"])]
            for n in owners if len(owners) > 1 else []:
                st["parts"][n]["reasons"].append(f"also changed by {', '.join(o for o in owners if o != n)}: {f}")
    prefix = (lambda n: "") if st["mode"] == "single" else (lambda n: f"{n}: ")
    reasons = [prefix(n) + r for n in names for r in st["parts"][n]["reasons"]]
    st["checked_parts"] = names  # fix sends check failures to these only (never to ended tries)
    chosen = select(st, names)
    verify = None
    if chosen is not None:
        st["selected"] = chosen  # in best of N the winner stays the winner from here on
        reasons = []  # in best of N, the tries that lost don't fail the task
        if st["mode"] != "single":
            integrate(st)
        if st["verify"] and st["mode"] != "best":  # a try was verified in its own worktree already
            verify = run_verify(st["verify"], st["worktree"], st["byproducts"], cfg["verify_timeout"])
            reasons += verify_reasons(verify)
    elif st["mode"] == "best" and not st["selected"]:
        reasons.insert(0, "no try passed")
    w = st["worktree"]
    tree = stage(w, st["byproducts"])
    files = changed_files(w, st["base"])
    lines = changed_lines(w, st["base"])
    tier = "roles" if lines >= cfg["large_lines"] else "single"
    outside = [f for f in files if st["allowed"] and not matches(f, st["allowed"])]
    if outside and chosen is not None:  # what is committed, whatever put it there
        reasons.append("outside the allowed paths, restore these to the base: " + ", ".join(outside))
    st["reviews"].pop(str(st["round"]), None)  # reviews were of the tree before this check
    st.update(check_ok=not reasons, check_reasons=reasons, verify_result=verify, files=files, lines=lines,
              tier=tier, checked_tree=tree)
    st["trees"][str(st["round"])] = tree
    save(st, d)
    res = {"ok": not reasons, "reasons": reasons, "round": st["round"], "files": files, "lines": lines,
           "tier": tier, "review_roles": cfg["roles"] if tier == "roles" else ["general"], "verify": verify}
    if st["mode"] == "best":
        res["winner"] = st["selected"][0] if st["selected"] else None
        res["tries"] = {n: {"score": st["parts"][n]["score"], "reasons": st["parts"][n]["reasons"]} for n in names}
    out(res, 0 if not reasons else 1)


def feedback_targets(st: dict) -> dict[str, list[str]]:
    """Which part gets which feedback: its own check failures, or the findings on its files."""
    parts, kept = st["parts"], st["selected"] or []
    targets: dict[str, list[str]] = {}
    if st.get("check_ok") is False:
        for n in st.get("checked_parts") or list(parts):
            p = parts[n]
            if p["reasons"]:
                v = p.get("verify") or {}
                targets[n] = p["reasons"] + ([f"Last output of `{v['cmd']}`:\n{v['tail']}"] if v.get("code") else [])
        if not targets:  # the parts pass alone; together they don't
            v = st.get("verify_result") or {}
            msg = st["check_reasons"] + ([f"Last output of `{v['cmd']}` on all parts together:\n{v['tail']}"]
                                         if v else [])
            targets = {n: msg for n in kept}
        return targets
    for role, r in st["reviews"].get(str(st["round"]), {}).items():
        review = read_review(r["result"])
        if review["verdict"] not in ("PASS", "FAIL"):
            continue  # missing, or findings without evidence: run that review again instead
        for f in review.get("findings", []):
            owners = [n for n in kept if st["mode"] == "lanes" and f.get("file")
                      and matches(f["file"], parts[n]["globs"])] or kept
            for n in owners:
                targets.setdefault(n, []).append(json.dumps({"role": role, **f}, ensure_ascii=False))
    return targets


def cmd_fix(a) -> None:
    st, d = load(a.id)
    cfg = load_config(Path(st["repo"]))
    if st["mode"] == "council" or not any(p["terminal"] for p in st["parts"].values()):
        raise Fail("no builder to fix with")
    targets = feedback_targets(st)
    if not targets:
        raise Fail("nothing to fix: the check passed and no valid review reported a finding "
                   "(`drover verdict` lists reviews to run again under redo)")
    used = st["round"] - st.get("rung_round", 1) + 1  # rounds of the current builders
    if used >= cfg["max_rounds"]:
        out({"ask_user": f"{used} round(s) used by these builders (max_rounds {cfg['max_rounds']}); still failing",
             "feedback": targets}, 3)
    st["round"] += 1
    st["check_ok"] = None
    st["pending"] = []
    for name, lines in targets.items():
        p = st["parts"][name]
        report = out_dir(p["worktree"]) / "build-report.md"
        report.unlink(missing_ok=True)
        turn = term_info(p["terminal"])["turn"]
        hc("send", p["terminal"], render("fix.md", round=st["round"], feedback="\n".join(lines), report=report,
                                          verify=st["verify"] or "(none)", allowed=part_scope(st, name)))
        st["pending"].append({"terminal": p["terminal"], "name": term_name(st, name), "turn": turn,
                              "since": time.time(), "result": str(report)})
    save(st, d)
    out({"round": st["round"], "sent_to": sorted(targets), "next": f"drover wait {a.id}"})

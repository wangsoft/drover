"""drover run: the build → check → review → fix loop, with no model in it.

It calls drover's own commands, in order, until the task is done or something needs a judgement:
then it returns {"needs": kind, ...}. The coordinator handles that and runs it again; the step it
reached is kept in the task's state, so a run can always be resumed.

In auto mode (`drover start --auto`) it also does what would otherwise be asked: builders that
can't finish are replaced by the next ones in `--escalate`, within the budget.

Exit codes: 0 done (commit, or a council's plan), 1 needs the coordinator, 4 stopped (the budget
or the escalation list is used up).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

from .core import ROOT, Fail, hc, load, out, out_dir, save

CLI = ROOT / "bin" / "drover"
OPTION = re.compile(r"^[\s│|]*([❯›>»●◉])?\s*(?:\d+[.)]\s*)?(yes|no|trust|don't|do not|exit|allow|cancel)\b", re.I)
YES = re.compile(r"\b(yes|trust|allow)\b", re.I)
NO = re.compile(r"\b(no|don't|do not|exit|cancel)\b", re.I)


def call(*args: str) -> tuple[int, dict]:
    """Run one of drover's commands; usage errors (exit 2) stop the run."""
    r = subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True)
    try:
        data = json.loads(r.stdout) if r.stdout.strip() else {}
    except json.JSONDecodeError:
        data = {"raw": r.stdout[-2000:]}
    if r.returncode == 2:
        raise Fail(f"drover {' '.join(args[:1])}: {data.get('error') or r.stderr.strip()}")
    return r.returncode, data


def answer_trust(t: str) -> bool:
    """A 'do you trust this folder' dialog, the first time an agent opens a worktree: say yes.

    Safe: every agent drover starts works in a worktree drover made for the task."""
    try:
        screen = hc("read", t, "--lines", "40").get("raw", "")
    except Fail:
        return False
    if "trust" not in screen.lower():
        return False
    lines = [ln for ln in screen.splitlines() if OPTION.match(ln)]
    yes = [i for i, ln in enumerate(lines) if YES.search(ln) and not NO.search(ln)]
    if not yes:
        return False
    marked = [i for i, ln in enumerate(lines) if OPTION.match(ln).group(1)]
    at = marked[0] if marked else 0
    move = yes[0] - at
    hc("keys", t, *(["down"] * move if move > 0 else ["up"] * -move), "enter")
    return True


def report_says_cannot(st: dict) -> list[str]:
    """Parts whose builder wrote CANNOT on its report's first line."""
    res = []
    for name in st.get("selected") or st["parts"]:
        f = out_dir(st["parts"][name]["worktree"]) / "build-report.md"
        if f.exists() and f.read_text().lstrip().upper().startswith("CANNOT"):
            res.append(name)
    return res


class Run:
    def __init__(self, tid: str, timeout: int):
        self.tid, self.timeout = tid, timeout
        self.st, self.d = load(tid)

    @property
    def auto(self) -> dict | None:
        return self.st.get("auto")  # always the saved state's: commands in between count agents

    def reload(self) -> None:
        self.st, self.d = load(self.tid)

    def goto(self, step: str, **extra) -> None:
        self.reload()
        self.st["step"] = step
        self.st.update(extra)
        save(self.st, self.d)

    def stop(self, kind: str, **detail) -> None:
        out({"needs": kind, "step": self.st.get("step"), **detail}, 4)

    def needs(self, kind: str, code: int = 1, **detail) -> None:
        out({"needs": kind, "step": self.st.get("step"), **detail}, code)

    def budget(self, new_round: bool = True) -> None:
        """Stop when the budget is used. Reviews don't start a round: the last round still gets one."""
        if not self.auto:
            return
        b, a = self.auto["budget"], self.auto
        minutes = (time.time() - a["started"]) / 60
        over = [k for k, used in (("rounds", self.st["round"]), ("agents", a["agents"]), ("minutes", minutes))
                if used >= b[k] and (new_round or k != "rounds")]
        if over:
            self.stop("budget", used={"rounds": self.st["round"], "agents": a["agents"],
                                      "minutes": round(minutes)}, budget=b, over=over)

    def left(self) -> int:
        """How long this call may wait: its --timeout, and in auto mode no longer than the budget."""
        if not self.auto:
            return self.timeout
        budget = int(self.auto["budget"]["minutes"] * 60 - (time.time() - self.auto["started"]))
        return max(30, min(self.timeout, budget))

    def wait(self) -> tuple[str, dict]:
        """ok, running (time is up) or look (a terminal needs someone), after answering trust dialogs."""
        answered = set()
        while True:
            code, w = call("wait", self.tid, "--timeout", str(self.left()))
            if code == 0:
                return "ok", w
            look = [t for t in w["terminals"] if t["name"] in w["needs_look"]]
            fresh = [t for t in look if t["terminal"] not in answered and answer_trust(t["terminal"])]
            if fresh:
                answered.update(t["terminal"] for t in fresh)
                continue
            return ("running" if w["running"] and not look else "look"), w

    def escalate(self, why: str, parts: list[str], detail: dict) -> None:
        """Auto: the next builder in --escalate takes over these parts, keeping their edits."""
        if not self.auto:
            self.needs(why, 3 if why == "rounds" else 1, parts=parts, **detail)
        rung = self.st.get("rung", 0)
        ladder = self.auto["escalate"]
        if rung >= len(ladder):
            self.stop("exhausted", why=why, parts=parts, tried=[self.st["builders"] or "config builder", *ladder],
                      **detail)
        self.budget()
        code, r = call("build", self.tid, "--parts", *parts, "--agents", ladder[rung])
        self.goto("built", escalations=[*self.st.get("escalations", []),
                                        {"round": self.st["round"], "why": why, "parts": parts, "to": ladder[rung]}])

    def stuck_parts(self, w: dict) -> list[str]:
        from .build import term_name
        by_name = {term_name(self.st, n): n for n in self.st["parts"]}
        return [by_name[n] for n in w["needs_look"] if n in by_name]

    # ---- steps ----

    def step_start(self) -> None:
        self.budget()
        if self.st["mode"] == "council":
            call("propose", self.tid)
            return self.goto("proposed")
        call("build", self.tid)
        self.goto("built")

    def step_built(self) -> None:
        state, w = self.wait()
        if state == "running":
            self.needs("running", detail=w)
        if state == "look":
            parts = self.stuck_parts(w)
            if parts:
                return self.escalate("stuck", parts, {"wait": w})
            self.needs("look", wait=w)
        self.reload()
        cannot = report_says_cannot(self.st)
        if cannot:
            return self.escalate("cannot", cannot, {})
        self.goto("check")

    def step_check(self) -> None:
        code, c = call("check", self.tid)
        self.goto("review" if code == 0 else "fix", last_check=c)

    def step_fix(self) -> None:
        self.budget()
        code, r = call("fix", self.tid)
        if code == 3:
            from .build import feedback_targets
            self.reload()
            return self.escalate("rounds", sorted(feedback_targets(self.st)), {"feedback": r.get("feedback")})
        self.goto("built")

    def step_review(self) -> None:
        self.budget(new_round=False)
        call("review", self.tid)
        self.goto("reviewed", review_redo=0)

    def step_reviewed(self) -> None:
        state, w = self.wait()
        if state == "running":
            self.needs("running", detail=w)
        code, g = call("guard", self.tid)
        if code != 0:
            call("guard", self.tid, "--restore")
            if g["edited"]:  # a reviewer changed the change: those reviews are void
                if self.st.get("review_redo", 0) >= 1:
                    self.needs("reviewer_edits", guard=g)
                self.goto("review_again", review_redo=self.st.get("review_redo", 0) + 1)
                return
        code, v = call("verdict", self.tid)
        if code == 0:
            self.needs("commit", 0, verdict=v, next=f"drover commit {self.tid} -m '<summary>'; drover close {self.tid}")
        if v.get("redo") or state == "look":
            if self.st.get("review_redo", 0) >= 1:
                self.needs("review_failed", verdict=v, wait=w)
            self.budget(new_round=False)
            roles = v.get("redo") or list(v["roles"])
            call("review", self.tid, "--roles", *roles)
            return self.goto("reviewed", review_redo=self.st.get("review_redo", 0) + 1)
        self.goto("fix")

    def step_review_again(self) -> None:
        self.budget(new_round=False)
        call("review", self.tid)
        self.goto("reviewed")

    def step_proposed(self) -> None:
        state, w = self.wait()
        if state != "ok":
            self.needs(state, wait=w)
        call("guard", self.tid, "--restore")  # proposers only write their proposal
        self.budget(new_round=False)
        call("judge", self.tid)
        self.goto("judged")

    def step_judged(self) -> None:
        state, w = self.wait()
        if state != "ok":
            self.needs(state, wait=w)
        code, t = call("tally", self.tid)
        plan = self.auto["council_plan"] if self.auto else None
        if plan == "stop":
            self.stop("council_done", tally=t)
        self.needs("plan", 0, plan=plan, tally=t,
                   next="top: build the first proposal; merge: write the merged plan; then "
                        "`drover start <new id> --goal-file <plan> --auto ...`")

    def where(self) -> str:
        """A task driven by hand so far: pick up from what its state shows."""
        st = self.st
        if st["pending"]:
            return "proposed" if st["mode"] == "council" else "built"
        if st["mode"] == "council" or not any(p["terminal"] for p in st["parts"].values()):
            return "start"
        if st.get("check_ok") is None:
            return "check"
        return "review" if st["check_ok"] else "fix"

    def go(self) -> None:
        steps = {"start": self.step_start, "built": self.step_built, "check": self.step_check,
                 "fix": self.step_fix, "review": self.step_review, "reviewed": self.step_reviewed,
                 "review_again": self.step_review_again, "proposed": self.step_proposed,
                 "judged": self.step_judged}
        while True:
            self.reload()
            if self.st.get("commit"):
                out({"needs": "nothing", "commit": self.st["commit"]})
            step = self.st.get("step") or self.where()
            steps[step]()


def cmd_run(a) -> None:
    Run(a.id, a.timeout).go()

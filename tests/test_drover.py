"""drover against a throwaway git repo and a fake `hc`. Run: python3 -m unittest discover tests"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parent.parent / "bin" / "drover"

FAKE_HC = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    with open(os.environ["FAKE_HC_LOG"], "a") as f:
        f.write(json.dumps(sys.argv[1:]) + "\\n")
    cmd = sys.argv[1]
    if cmd == "run":
        n = sum(1 for _ in open(os.environ["FAKE_HC_LOG"]))
        name = sys.argv[sys.argv.index("--name") + 1]
        for part, path, text in json.loads(os.environ.get("FAKE_RUN_FILES", "[]")):
            if part in name:  # this agent's work, done as it starts
                open(path, "w").write(text)
        if os.environ.get("FAKE_RUN_WRITE"):  # the agent's work: a result file, written as it starts
            path, text = json.loads(os.environ["FAKE_RUN_WRITE"])
            open(path, "w").write(text)
        print(json.dumps({"address": f"t{n}"}))
    elif cmd == "get":
        if os.environ.get("FAKE_GET_ERROR"):
            print('{"error": "hc unavailable"}', file=sys.stderr)  # like hc: errors go to stderr
            sys.exit(1)
        calls = [json.loads(line) for line in open(os.environ["FAKE_HC_LOG"])]
        if ["rm", sys.argv[2]] in calls:
            print(json.dumps({"error": {"kind": "not_found", "message": f"no terminal {sys.argv[2]!r}"}}),
                  file=sys.stderr)
            sys.exit(3)
        sends = sum(1 for call in calls if call[:2] == ["send", sys.argv[2]])
        print(json.dumps({"state": os.environ.get("FAKE_TERMINAL_STATE", "live"),
                          "turn": int(os.environ.get("FAKE_TURN", 1 + sends)),
                          "status": None if os.environ.get("FAKE_STATUS") == "none"
                          else {"state": os.environ.get("FAKE_STATUS", "done")}}))
    elif cmd == "read":
        print(os.environ.get("FAKE_SCREEN", ""))
    else:
        print("{}")
""")


class Base(unittest.TestCase):
    """A throwaway repo, a fake hc, and helpers. No tests of its own."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.repo = self.tmp / "proj"
        self.repo.mkdir()
        self.worktrees = self.tmp / "worktrees"
        (self.repo / ".drover.json").write_text(json.dumps({"worktrees": str(self.worktrees)}))
        fake = self.tmp / "hc"
        fake.write_text(FAKE_HC)
        fake.chmod(0o755)
        self.log = self.tmp / "hc.log"
        agents = self.tmp / "agents"  # the agents "installed" here: drover finds claude and codex
        agents.mkdir()
        for name in ("claude", "codex"):
            (agents / name).write_text("#!/bin/sh\n")
            (agents / name).chmod(0o755)
        self.env = {**os.environ, "DROVER_HC": str(fake), "FAKE_HC_LOG": str(self.log), "DROVER_PATH": str(agents),
                    "XDG_CONFIG_HOME": str(self.tmp / "config"),
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                    "GIT_COMMITTER_EMAIL": "t@t"}
        self.git("init", "-q", "-b", "main")
        (self.repo / "src").mkdir()
        (self.repo / "src" / "a.py").write_text("x = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", str(cwd or self.repo), *args], check=True, capture_output=True,
                              text=True, env=getattr(self, "env", None)).stdout

    def run_cli(self, *args, code=0, env=None):
        r = subprocess.run([sys.executable, str(CLI), *args], cwd=self.repo, capture_output=True, text=True,
                           env={**self.env, **(env or {})})
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def start(self, *extra):
        s = self.run_cli("start", "t1", "--goal", "make x two", *extra)
        return Path(s["worktree"]), Path(s["out"])

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def review_result(self, out, role, verdict, findings=()):
        (out / f"review-r1-{role}.json").write_text(json.dumps({"verdict": verdict, "findings": list(findings)}))

    def runs(self):
        """Every `hc run` as {name, cwd, argv (the agent's), prompt}."""
        res = []
        for c in self.calls():
            if c[0] == "run":
                i = c.index("--")
                res.append({"name": c[c.index("--name") + 1], "cwd": c[c.index("--cwd") + 1],
                            "argv": c[i + 1:-1], "prompt": c[-1]})
        return res

    def sends(self):
        return [{"to": c[1], "text": c[2]} for c in self.calls() if c[0] == "send"]


class DroverTest(Base):

    def test_start_uses_the_configured_worktrees_root(self):
        w, out = self.start()
        digest = hashlib.sha1(str(self.repo.resolve()).encode("utf-8")).hexdigest()[:6]
        self.assertEqual(w, self.worktrees / f"proj-{digest}" / "t1")
        self.assertTrue((out / "state.json").is_file())

    def test_same_named_repos_use_different_worktree_folders(self):
        first, _ = self.start()
        second_repo = self.tmp / "other" / self.repo.name
        self.git("clone", "-q", str(self.repo), str(second_repo))
        self.repo = second_repo
        second, _ = self.start()
        self.assertEqual(first.parent.parent, self.worktrees)
        self.assertEqual(second.parent.parent, self.worktrees)
        self.assertNotEqual(first.parent, second.parent)

    def test_legacy_task_is_found_and_reserves_its_id(self):
        legacy = self.repo.parent / "proj.drover" / "t1"
        self.git("worktree", "add", "-qb", "drover/t1", str(legacy))
        out = legacy / ".drover"
        out.mkdir()
        state = {"id": "t1", "worktree": str(legacy)}
        (out / "state.json").write_text(json.dumps(state))
        self.assertEqual(self.run_cli("status", "t1", env={"DROVER_PATH": ""}), state)
        error = self.run_cli("start", "t1", "--goal", "duplicate", code=2)["error"]
        self.assertIn(f"task 't1' exists ({legacy})", error)

    def test_start_makes_worktree_on_its_own_branch(self):
        w, _ = self.start()
        self.assertTrue((w / "src" / "a.py").exists())
        self.assertEqual(self.git("branch", "--show-current", cwd=w).strip(), "drover/t1")

    def test_bad_id_is_refused(self):
        self.assertIn("bad id", self.run_cli("start", "Bad_ID", "--goal", "g", code=2)["error"])

    def test_check_fails_without_changes(self):
        self.start()
        r = self.run_cli("check", "t1", code=1)
        self.assertIn("no file was changed", r["reasons"])

    def test_check_flags_files_outside_allowed(self):
        w, _ = self.start("--allow", "src/*")
        (w / "README.md").write_text("hi\n")
        r = self.run_cli("check", "t1", code=1)
        self.assertIn("README.md", r["reasons"][0])

    def test_check_runs_verify_and_ignores_its_byproducts(self):
        w, _ = self.start("--verify", "python3 -c 'import sys; open(\"cov.dat\",\"w\"); sys.exit(0)'")
        (w / "src" / "a.py").write_text("x = 2\n")
        r = self.run_cli("check", "t1")
        self.assertTrue(r["ok"])
        self.assertEqual(r["files"], ["src/a.py"])
        self.assertEqual(r["tier"], "single")
        # the verify command's file is not part of the change and does not count as an edit
        self.assertTrue(self.run_cli("guard", "t1")["clean"])

    def test_a_second_check_still_ignores_the_verify_leftovers(self):
        w, _ = self.start("--allow", "src/*", "--verify", "python3 -c 'open(\"cov.dat\",\"w\")'")
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1")
        self.assertEqual(self.run_cli("check", "t1")["files"], ["src/a.py"])

    def test_check_reports_failing_verify(self):
        w, _ = self.start("--verify", "echo boom; exit 3")
        (w / "src" / "a.py").write_text("x = 2\n")
        r = self.run_cli("check", "t1", code=1)
        self.assertEqual(r["verify"]["code"], 3)
        self.assertIn("boom", r["verify"]["tail"])

    def test_large_change_is_reviewed_by_roles(self):
        w, _ = self.start()
        (w / "src" / "a.py").write_text("".join(f"x{i} = {i}\n" for i in range(400)))
        r = self.run_cli("check", "t1")
        self.assertEqual(r["tier"], "roles")
        self.assertEqual(r["review_roles"], ["security", "edge_cases", "simplicity", "ux"])

    def test_review_needs_a_passing_check(self):
        self.start()
        self.assertIn("check", self.run_cli("review", "t1", code=2)["error"])

    def test_reviewer_of_the_builders_vendor_is_refused(self):
        w, _ = self.start()
        self.run_cli("build", "t1")  # default builder: codex (openai)
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1")
        self.assertIn("vendor", self.run_cli("review", "t1", "--agent", "codex", code=2)["error"])
        r = self.run_cli("review", "t1")
        self.assertEqual([x["agent"] for x in r["reviewers"]], ["claude"])
        launched = [c for c in self.calls() if c[0] == "run"][-1]
        self.assertEqual(launched[launched.index("--name") + 1], "t1-r1-general")
        # the prompt is the agent's last argument, after the configured argv
        self.assertEqual(launched[launched.index("--") + 1:-1], ["claude", "--permission-mode", "auto"])
        self.assertTrue(launched[-1].startswith("You are a read-only reviewer"))

    def test_guard_catches_and_restores_a_reviewer_edit(self):
        w, _ = self.start()
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1")
        (w / "src" / "a.py").write_text("x = 3\n")
        (w / "new.txt").write_text("junk\n")
        r = self.run_cli("guard", "t1", "--restore", code=1)
        self.assertEqual(r["edited"], ["src/a.py"])
        self.assertEqual(r["new"], ["new.txt"])
        self.assertEqual((w / "src" / "a.py").read_text(), "x = 2\n")
        self.assertFalse((w / "new.txt").exists())
        self.assertTrue(self.run_cli("guard", "t1")["clean"])

    def test_verdict_and_fix_loop_then_commit(self):
        w, out = self.start()
        self.run_cli("build", "t1")
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1")
        self.run_cli("review", "t1")
        finding = {"kind": "bug", "file": "src/a.py", "line": 1, "what": "off by one", "repro": "", "cite": "x = 2"}
        self.review_result(out, "general", "FAIL", [finding])
        self.assertFalse(self.run_cli("verdict", "t1", code=1)["pass"])
        # results live in the worktree's ignored .drover folder: not part of the change
        self.assertTrue(self.run_cli("guard", "t1")["clean"])
        self.assertTrue(out.is_relative_to(w) if hasattr(out, "is_relative_to") else str(out).startswith(str(w)))
        self.assertIn("not every reviewer passed", self.run_cli("commit", "t1", "-m", "m", code=2)["error"])
        fix = self.run_cli("fix", "t1")
        self.assertEqual(fix["round"], 2)
        sent = [c for c in self.calls() if c[0] == "send"][-1]
        self.assertIn("off by one", sent[2])
        # round 2: fixed, checked, reviewed again
        (w / "src" / "a.py").write_text("x = 'two'\n")
        self.run_cli("check", "t1")
        self.run_cli("review", "t1")
        (out / "review-r2-general.json").write_text(json.dumps({"verdict": "PASS", "findings": []}))
        self.assertTrue(self.run_cli("verdict", "t1")["pass"])
        c = self.run_cli("commit", "t1", "-m", "make x two")
        msg = self.git("log", "-1", "--format=%B", cwd=w)
        self.assertIn("built by codex, reviewed by claude, 2 round(s)", msg)
        self.assertEqual(self.git("rev-parse", "drover/t1").strip(), c["commit"])

    def test_finding_without_evidence_makes_the_review_invalid(self):
        w, out = self.start()
        self.run_cli("build", "t1")
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1")
        self.run_cli("review", "t1")
        self.review_result(out, "general", "FAIL", [{"kind": "bug", "what": "feels wrong", "repro": "", "cite": ""}])
        self.assertEqual(self.run_cli("verdict", "t1", code=1)["redo"], ["general"])

    def test_rounds_run_out_asks_the_user(self):
        w, _ = self.start("--verify", "exit 1")
        (self.tmp / "config" / "drover").mkdir(parents=True)
        (self.tmp / "config" / "drover" / "config.json").write_text(json.dumps({"max_rounds": 1}))
        self.run_cli("build", "t1")
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1", code=1)
        self.assertIn("ask_user", self.run_cli("fix", "t1", code=3))

    def test_wait_returns_when_the_agent_finished_its_turn(self):
        self.start()
        self.run_cli("build", "t1")
        r = self.run_cli("wait", "t1", "--timeout", "5")
        self.assertTrue(r["settled"])

    def test_simple_task_commits_without_review(self):
        w, _ = self.start()
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1")
        self.assertIn("no review", self.run_cli("commit", "t1", "-m", "m", code=2)["error"])
        self.assertIn("reviewed by nobody", self.run_cli("commit", "t1", "-m", "m", "--no-review") and
                      self.git("log", "-1", "--format=%B", cwd=w))



class VersionTest(unittest.TestCase):
    def test_the_version_has_its_changelog_section(self):
        v = subprocess.run([sys.executable, str(CLI), "--version"], capture_output=True, text=True).stdout.split()[-1]
        changelog = (CLI.parent.parent / "CHANGELOG.md").read_text()
        self.assertIn(f"\n## {v} ", changelog)


if __name__ == "__main__":
    unittest.main()

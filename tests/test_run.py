"""drover run: the loop without a model, and auto mode's escalation and budget."""
import json
import unittest
from pathlib import Path

from test_drover import Base

PASS = json.dumps({"verdict": "PASS", "findings": []})


class RunTest(Base):
    def setUp(self):
        super().setUp()
        cfg = self.tmp / "config" / "drover"
        cfg.mkdir(parents=True)
        (cfg / "config.json").write_text(json.dumps({"max_rounds": 1, "agents": {"claude": {"models": {"opus": {}}}}}))

    def begin(self, *extra, verify="true"):
        w, out = self.start("--verify", verify, *extra)
        (w / "src" / "a.py").write_text("x = 2\n")  # the builder's edit
        return w, out

    def files(self, out, *pairs):
        return {"FAKE_RUN_FILES": json.dumps([[name, str(out / f), text] for name, f, text in pairs])}

    def test_runs_to_the_commit(self):
        _, out = self.begin("--auto")
        r = self.run_cli("run", "t1", env=self.files(out, ("-r1-general", "review-r1-general.json", PASS)))
        self.assertEqual(r["needs"], "commit")
        self.assertEqual([x["name"] for x in self.runs()], ["t1-build", "t1-r1-general"])

    def test_auto_escalates_then_stops_when_the_list_is_used_up(self):
        self.begin("--auto", "--escalate", "claude:opus@high", verify="false")
        r = self.run_cli("run", "t1", code=4)
        self.assertEqual((r["needs"], r["why"]), ("exhausted", "rounds"))
        runs = self.runs()
        self.assertEqual([x["name"] for x in runs], ["t1-build", "t1-build"])
        self.assertEqual(runs[1]["argv"][-4:], ["--model", "opus", "--effort", "high"])
        self.assertIn("Another builder worked on this before you", runs[1]["prompt"])
        self.assertIn("verify command failed", runs[1]["prompt"])
        st = self.run_cli("status", "t1")
        self.assertEqual(st["escalations"][0]["to"], "claude:opus@high")

    def test_findings_go_back_and_the_fix_is_reviewed_again(self):
        cfg = self.tmp / "config" / "drover" / "config.json"
        cfg.write_text(json.dumps({"max_rounds": 3}))
        _, out = self.begin("--auto")
        finding = {"kind": "bug", "file": "src/a.py", "what": "off by one", "repro": "python3 -c ..."}
        r = self.run_cli("run", "t1", env=self.files(
            out, ("-r1-general", "review-r1-general.json", json.dumps({"verdict": "FAIL", "findings": [finding]})),
            ("-r2-general", "review-r2-general.json", PASS)))
        self.assertEqual(r["needs"], "commit")
        sends = [c for c in self.calls() if c[0] == "send"]
        self.assertEqual(len(sends), 1)
        self.assertIn("off by one", sends[0][2])
        self.assertEqual([x["name"] for x in self.runs()], ["t1-build", "t1-r1-general", "t1-r2-general"])

    def test_the_last_round_is_still_reviewed(self):
        (self.tmp / "config" / "drover" / "config.json").write_text(json.dumps({"max_rounds": 3}))
        _, out = self.begin("--auto", "--budget", "rounds=2")
        finding = {"kind": "bug", "file": "src/a.py", "what": "off by one", "repro": "python3 -c ..."}
        r = self.run_cli("run", "t1", env=self.files(
            out, ("-r1-general", "review-r1-general.json", json.dumps({"verdict": "FAIL", "findings": [finding]})),
            ("-r2-general", "review-r2-general.json", PASS)))
        self.assertEqual(r["needs"], "commit")

    def test_auto_council_that_stops_after_the_vote(self):
        out = Path(self.run_cli("start", "t1", "--goal", "how?", "--council", "--auto", "--council-plan", "stop")["out"])
        r = self.run_cli("run", "t1", code=4, env=self.files(
            out, ("-p1-", "proposal-codex.md", "plan A\n"), ("-p2-", "proposal-claude.md", "plan B\n")))
        self.assertEqual(r["needs"], "council_done")
        self.assertEqual(sorted(x["name"][:5] for x in self.runs()), ["t1-j1", "t1-j2", "t1-p1", "t1-p2"])

    def test_without_auto_it_asks(self):
        self.begin(verify="false")
        r = self.run_cli("run", "t1", code=3)
        self.assertEqual(r["needs"], "rounds")

    def test_budget_stops_it(self):
        self.begin("--auto", "--budget", "agents=1", "--escalate", "claude", verify="false")
        r = self.run_cli("run", "t1", code=4)
        self.assertEqual((r["needs"], r["over"]), ("budget", ["agents"]))
        self.assertEqual(len(self.runs()), 1)

    def test_cannot_goes_to_the_next_builder(self):
        w, out = self.begin()
        report = self.tmp / "proj.drover" / "t1" / ".drover" / "build-report.md"
        r = self.run_cli("run", "t1", code=1, env={"FAKE_RUN_FILES": json.dumps([["-build", str(report), "CANNOT: no"]])})
        self.assertEqual((r["needs"], r["parts"]), ("cannot", ["build"]))

    def test_trust_dialog_is_answered(self):
        self.begin()
        screen = "Do you trust this folder?\n ❯ No, exit\n   Yes, I trust this folder\n"
        r = self.run_cli("run", "t1", code=1, env={"FAKE_TURN": "0", "FAKE_STATUS": "blocked", "FAKE_SCREEN": screen})
        self.assertEqual([c[2:] for c in self.calls() if c[0] == "keys"], [["down", "enter"]])
        self.assertEqual(r["needs"], "stuck")  # the fake never moves on: then it is a real look

    def test_auto_needs_its_terms_up_front(self):
        self.assertIn("acceptance command", self.run_cli("start", "t1", "--goal", "g", "--auto", code=2)["error"])
        self.assertIn("--council-plan", self.run_cli("start", "t2", "--goal", "g", "--auto", "--council", code=2)["error"])
        self.assertIn("unknown agent", self.run_cli("start", "t3", "--goal", "g", "--auto", "--verify", "true",
                                                     "--escalate", "nope", code=2)["error"])
        self.assertIn("go with --auto", self.run_cli("start", "t4", "--goal", "g", "--budget", "rounds=2", code=2)["error"])

    def test_picks_up_a_task_run_by_hand(self):
        _, out = self.begin()
        self.run_cli("build", "t1")
        self.run_cli("wait", "t1")
        self.run_cli("check", "t1")
        r = self.run_cli("run", "t1", env=self.files(out, ("-r1-general", "review-r1-general.json", PASS)))
        self.assertEqual(r["needs"], "commit")
        self.assertEqual(len(self.runs()), 2)  # no second build


if __name__ == "__main__":
    unittest.main()

"""Agents: whichever are installed take part; how each gets its task; finishing without a status."""
import json
import os
import textwrap
import time
import unittest

from test_drover import Base


class AgentsTest(Base):
    def install(self, *names, scripts=None):
        d = self.tmp / "agents"
        for f in d.iterdir():
            f.unlink()
        for name in names:
            (d / name).write_text((scripts or {}).get(name, "#!/bin/sh\necho 1.0\n"))
            (d / name).chmod(0o755)

    def config(self, **cfg):
        d = self.tmp / "config" / "drover"
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.json").write_text(json.dumps(cfg))

    def test_the_installed_agents_take_part(self):
        self.install("omp", "gemini")
        m = self.run_cli("models")["agents"]
        self.assertEqual(sorted(m), ["gemini", "omp"])
        self.start()
        self.run_cli("build", "t1")
        self.assertEqual(self.runs()[0]["argv"], ["omp"])  # the first in drover's order builds
        self.assertEqual(self.run_cli("status", "t1")["parts"]["build"]["vendor"], "omp")  # many families

    def test_use_keeps_the_chosen_ones(self):
        self.install("claude", "codex", "gemini")
        self.config(use=["gemini", "claude"])
        self.assertEqual(sorted(self.run_cli("models")["agents"]), ["claude", "gemini"])
        self.config(use=["nope"])
        self.assertIn("not installed or configured", self.run_cli("models", code=2)["error"])

    def test_nothing_installed(self):
        self.install()
        self.assertIn("no coding agent found", self.run_cli("models", code=2)["error"])

    def test_task_after_a_flag_and_task_typed_in(self):
        self.install("opencode", "letta")
        self.start()
        self.run_cli("build", "t1", "--agents", "opencode")
        run = [c for c in self.calls() if c[0] == "run"][-1]
        self.assertEqual(run[run.index("--") + 1:-1], ["opencode", "--auto", "--prompt"])
        self.run_cli("build", "t1", "--agents", "letta", "--parts", "build", env={"FAKE_SCREEN": "› ready"})
        run = [c for c in self.calls() if c[0] == "run"][-1]
        self.assertEqual(run[run.index("--") + 1:], ["letta", "--new"])  # no task on the command line
        send = [c for c in self.calls() if c[0] == "send"][-1]
        self.assertIn("You are the builder", send[2])

    def test_an_agent_without_a_status_is_done_when_its_report_is_written(self):
        self.install("gemini")
        w, out = self.start()
        report = out / "build-report.md"
        self.run_cli("build", "t1", env={"FAKE_RUN_FILES": json.dumps([["-build", str(report), "DONE\n"]])})
        os.utime(report, (time.time() - 10, time.time() - 10))
        r = self.run_cli("wait", "t1", env={"FAKE_STATUS": "none", "FAKE_TURN": "0"})
        self.assertTrue(r["settled"])

    def test_without_its_report_it_is_still_working(self):
        self.install("gemini")
        self.start()
        self.run_cli("build", "t1")
        r = self.run_cli("wait", "t1", "--timeout", "3", code=1, env={"FAKE_STATUS": "none", "FAKE_TURN": "0"})
        self.assertEqual((r["running"], r["needs_look"]), (["t1-build"], []))

    def test_a_still_screen_without_its_report_is_stalled(self):
        # an error it can't report (no API key, the service down) leaves the same screen
        self.install("gemini")
        self.start()
        self.run_cli("build", "t1")
        r = self.run_cli("wait", "t1", "--timeout", "20", code=1,
                         env={"FAKE_STATUS": "none", "FAKE_TURN": "0", "FAKE_SCREEN": "API key is missing",
                              "DROVER_QUIET_LIMIT": "1"})
        self.assertEqual(r["needs_look"], ["t1-build"])

    def test_codex_trusts_the_real_path_of_its_worktree(self):
        self.install("codex")
        w, _ = self.start()
        self.run_cli("build", "t1")
        run = [c for c in self.calls() if c[0] == "run"][-1]
        argv = run[run.index("--") + 1:]
        self.assertEqual(argv[:3], ["codex", "-c", 'projects={"%s"={trust_level="trusted"}}' % os.path.realpath(w)])

    def test_gemini_trust_dialog(self):
        self.install("gemini")
        self.start("--verify", "true")
        screen = "│ ● 1. Trust folder (proj)\n│   2. Trust parent folder (tmp)\n│   3. Don't trust\n"
        self.run_cli("run", "t1", code=1, env={"FAKE_TURN": "0", "FAKE_STATUS": "blocked", "FAKE_SCREEN": screen})
        self.assertEqual([c[2:] for c in self.calls() if c[0] == "keys"], [["enter"]])  # the folder, not its parent

    def test_setup_writes_the_choice(self):
        self.install("claude", "codex", "omp")
        r = self.run_cli("setup", "--agents", "omp", "claude", "--builder", "omp")
        self.assertEqual((r["use"], r["builder"], r["reviewers"]), (["omp", "claude"], "omp", ["claude"]))
        self.assertIn("omp", r["note"])  # many vendors: say how the reviewer rule learns the maker
        cfg = json.loads((self.tmp / "config" / "drover" / "config.json").read_text())
        self.assertEqual(cfg["use"], ["omp", "claude"])
        self.assertEqual(sorted(self.run_cli("models")["agents"]), ["claude", "omp"])
        self.assertEqual(self.run_cli("setup", "--yes")["use"], ["codex", "claude", "omp"])
        self.assertIn("unknown agent", self.run_cli("setup", "--agents", "nope", code=2)["error"])
        self.assertIn("not one of", self.run_cli("setup", "--agents", "omp", "--builder", "claude", code=2)["error"])

    def test_listing_omp_and_gemini(self):
        omp = textwrap.dedent("""\
            #!/bin/sh
            echo '{"models": [{"selector": "p/glm-9", "kind": "chat", "thinking": ["low", "high"]},
                              {"selector": "p/plain", "kind": "chat", "thinking": null},
                              {"selector": "p/embed", "kind": "embedding"}]}'
        """)
        gemini = textwrap.dedent("""\
            #!/bin/sh
            printf 'Available Gemini Models:\\n\\nauto (Auto)\\n  Description: x\\n\\ngemini-9-pro (Pro)\\n'
        """)
        self.install("omp", "gemini", scripts={"omp": omp, "gemini": gemini})
        self.config(agents={"omp": {"argv": [str(self.tmp / "agents" / "omp")]},
                            "gemini": {"argv": [str(self.tmp / "agents" / "gemini"), "--yolo"]}})
        self.assertEqual(self.run_cli("models", "--refresh")["refreshed"], {"omp": {"models": 2}, "gemini": {"models": 2}})
        m = self.run_cli("models")["agents"]
        self.assertEqual(m["omp"]["models"]["p/glm-9"]["efforts"], "low|high")
        self.assertEqual(sorted(m["gemini"]["models"]), ["auto", "gemini-9-pro"])
        self.assertEqual(m["gemini"]["models"]["gemini-9-pro"]["vendor"], "google")


if __name__ == "__main__":
    unittest.main()

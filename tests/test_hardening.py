"""Ways a change could slip past the checks, and inputs that used to break them."""
import json
from pathlib import Path

from test_drover import Base
from test_parts import LanesRepo


def passing_review(out, rnd=1):
    (out / f"review-r{rnd}-general.json").write_text(json.dumps({"verdict": "PASS", "findings": []}))


class SinglePathTest(Base):
    def test_a_new_check_voids_the_reviews_of_the_old_tree(self):
        w, out = self.start()
        self.run_cli("build", "t1")
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1")
        self.run_cli("review", "t1")
        passing_review(out)
        (w / "src" / "a.py").write_text("x = 'unreviewed'\n")
        self.run_cli("check", "t1")
        self.assertIn("no review", self.run_cli("commit", "t1", "-m", "m", code=2)["error"])

    def test_files_the_verify_command_changes_fail_the_check(self):
        (self.repo / "setup.cfg").write_text("[x]\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "cfg")
        w, _ = self.start("--allow", "src/*", "--verify", "echo changed >> setup.cfg")
        (w / "src" / "a.py").write_text("x = 2\n")
        r = self.run_cli("check", "t1", code=1)
        self.assertIn("setup.cfg", " ".join(r["reasons"]))

    def test_a_rename_out_of_scope_is_seen(self):
        (self.repo / "secret.py").write_text("k = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "secret")
        w, _ = self.start("--allow", "docs/*")
        (w / "docs").mkdir()
        (w / "secret.py").rename(w / "docs" / "secret.py")
        r = self.run_cli("check", "t1", code=1)
        self.assertIn("secret.py", r["reasons"][0])
        self.assertIn("secret.py", r["files"])

    def test_non_ascii_paths_are_matched_as_written(self):
        w, _ = self.start("--allow", "src/*")
        (w / "src" / "café.py").write_text("x = 1\n")
        r = self.run_cli("check", "t1")
        self.assertEqual(r["files"], ["src/café.py"])

    def test_findings_of_an_invalid_review_are_not_sent(self):
        w, out = self.start()
        self.run_cli("build", "t1")
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1")
        self.run_cli("review", "t1")
        (out / "review-r1-general.json").write_text(json.dumps(
            {"verdict": "FAIL", "findings": [{"kind": "bug", "what": "a hunch", "repro": "", "cite": ""}]}))
        self.assertIn("nothing to fix", self.run_cli("fix", "t1", code=2)["error"])
        self.assertEqual(self.sends(), [])


class LanesHardeningTest(LanesRepo, Base):
    def test_a_lane_may_add_a_file_an_earlier_verify_left_behind(self):
        main, parts = self.start_lanes("--verify", "test -f api/gen.json || echo '{}' > api/gen.json")
        self.run_cli("build", "t1")
        (parts["web"] / "web" / "main.py").write_text("# web quota\n")
        (parts["api"] / "api" / "main.py").write_text("# api quota\n")
        self.run_cli("check", "t1")  # verify leaves api/gen.json in the main worktree
        (parts["api"] / "api" / "gen.json").write_text('{"real": true}\n')
        r = self.run_cli("check", "t1")
        self.assertIn("api/gen.json", r["files"])
        self.assertEqual((main / "api" / "gen.json").read_text(), '{"real": true}\n')

    def test_non_utf8_text_is_integrated(self):
        main, parts = self.start_lanes()
        self.run_cli("build", "t1")
        (parts["web"] / "web" / "main.py").write_bytes(b"# caf\xe9\n")
        (parts["api"] / "api" / "main.py").write_text("# api quota\n")
        self.run_cli("check", "t1")
        self.assertEqual((main / "web" / "main.py").read_bytes(), b"# caf\xe9\n")


class BestHardeningTest(Base):
    SCORE = "python3 -c \"print(len(open('src/a.py').read()))\""

    def test_the_winner_stays_the_winner_and_alone_gets_later_failures(self):
        s = self.run_cli("start", "t1", "--goal", "g", "--tries", "3", "--score", self.SCORE,
                         "--verify", "python3 -c \"import ast; ast.parse(open('src/a.py').read())\"")
        parts = {k: Path(v) for k, v in s["parts"].items()}
        self.run_cli("build", "t1")
        (parts["try1"] / "src" / "a.py").write_text("x = 'the longest valid try'\n")
        (parts["try2"] / "src" / "a.py").write_text("x = (\n")
        (parts["try3"] / "src" / "a.py").write_text("x = 3\n")
        self.assertEqual(self.run_cli("check", "t1")["winner"], "try1")
        self.run_cli("review", "t1")
        (Path(s["worktree"]) / ".drover" / "review-r1-general.json").write_text(json.dumps(
            {"verdict": "FAIL", "findings": [{"kind": "bug", "file": "src/a.py", "what": "w", "cite": "x"}]}))
        self.run_cli("fix", "t1")
        (parts["try1"] / "src" / "a.py").write_text("x = (\n")  # the fix broke it
        r = self.run_cli("check", "t1", code=1)
        self.assertEqual(r["winner"], "try1")
        st = self.run_cli("status", "t1")
        before = len(self.sends())
        self.run_cli("fix", "t1")
        self.assertEqual([x["to"] for x in self.sends()[before:]], [st["parts"]["try1"]["terminal"]])
        (parts["try1"] / "src" / "a.py").write_text("x = 11\n")
        self.assertEqual(self.run_cli("check", "t1")["winner"], "try1")  # not try3, ended in round 1


class CouncilHardeningTest(Base):
    def setUp(self):
        super().setUp()
        (self.tmp / "config" / "drover").mkdir(parents=True)
        (self.tmp / "config" / "drover" / "config.json").write_text(json.dumps({"agents": {
            "openrouter-kimi": {"argv": ["kimi"], "vendor": "moonshot"},
            "openrouter-glm": {"argv": ["glm"], "vendor": "zhipu"},
            "claude-opus": {"argv": ["claude"], "vendor": "anthropic"}}}))
        s = self.run_cli("start", "t1", "--goal", "design", "--council")
        self.out = Path(s["worktree"]) / ".drover"

    def test_agents_with_a_common_prefix_get_their_own_terminals(self):
        self.run_cli("propose", "t1", "--agents", "openrouter-kimi", "openrouter-glm")
        names = [r["name"] for r in self.runs()]
        self.assertEqual(len(set(names)), 2, names)

    def test_no_judge_scores_its_own_familys_proposal(self):
        self.run_cli("propose", "t1", "--agents", "claude", "claude-opus", "codex")
        for a in ("claude", "claude-opus", "codex"):
            (self.out / f"proposal-{a}.md").write_text(f"plan {a}\n")
        r = self.run_cli("judge", "t1")
        blind = {p.stem: p.read_text().split()[-1] for p in (self.out / "blind").glob("*.md")}
        for j in r["judges"]:
            judged = {blind[L] for L in j["judges"]}
            if j["agent"].startswith("claude"):
                self.assertEqual(judged, {"codex"})


class BlockedAtStartTest(Base):
    def test_a_dialog_before_the_first_turn_is_reported_at_once(self):
        self.start()
        self.run_cli("build", "t1")
        import time
        t0 = time.time()
        r = self.run_cli("wait", "t1", "--timeout", "30", code=1, env={"FAKE_TURN": "0", "FAKE_STATUS": "blocked"})
        self.assertLess(time.time() - t0, 10)
        self.assertEqual(r["needs_look"], ["t1-build"])

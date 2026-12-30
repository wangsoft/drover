"""Lanes (disjoint parts built in parallel) and best of N (tries scored, the best kept)."""
import json
from pathlib import Path

from test_drover import Base


class LanesRepo:
    """Mixin: a repo with web/ and api/, and a two-lane task over them."""

    def setUp(self):
        super().setUp()
        for d in ("web", "api"):
            (self.repo / d).mkdir()
            (self.repo / d / "main.py").write_text(f"# {d}\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "lanes")

    def start_lanes(self, *extra):
        s = self.run_cli("start", "t1", "--goal", "quota banner", "--lane", "web", "web/*",
                         "--lane", "api", "api/*", *extra)
        return Path(s["worktree"]), {k: Path(v) for k, v in s["parts"].items()}


class PrepareTest(LanesRepo, Base):
    def configure(self, cmd):
        (self.repo / ".gitignore").write_text("deps/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "ignore")
        (self.repo / ".drover.json").write_text(json.dumps({"worktrees": str(self.worktrees), "prepare": cmd}))

    def assert_nothing_left(self):
        self.assertEqual(self.git("branch", "--list", "drover/*"), "")
        self.assertEqual(self.git("worktree", "list", "--porcelain").count("worktree "), 1)

    def test_it_runs_in_the_tasks_worktree_and_every_lanes(self):
        self.configure("mkdir deps && touch deps/lib")
        main, parts = self.start_lanes()
        for w in (main, *parts.values()):
            self.assertTrue((w / "deps" / "lib").is_file(), w)
        self.assertFalse((self.repo / "deps").exists())

    def test_a_failure_removes_the_worktrees_and_frees_the_id(self):
        self.configure("echo no network; test ! -d ../t1--web")
        error = self.run_cli("start", "t1", "--goal", "g", "--lane", "web", "web/*", code=2)["error"]
        self.assertIn("no network", error)
        self.assert_nothing_left()
        self.start()  # one worktree: the same command passes, and the id is free

    def test_files_git_sees_fail_the_start(self):
        self.configure("touch leftover")
        self.assertIn("leftover", self.run_cli("start", "t1", "--goal", "g", code=2)["error"])
        self.assert_nothing_left()

    def test_a_council_does_not_run_it(self):
        self.configure("false")
        self.start("--council")


class LanesTest(LanesRepo, Base):
    def test_each_lane_builds_in_its_own_worktree(self):
        main, parts = self.start_lanes()
        self.assertEqual(set(parts), {"web", "api"})
        self.assertNotEqual(parts["web"], main)
        self.run_cli("build", "t1")
        runs = {r["name"]: r for r in self.runs()}
        self.assertEqual(set(runs), {"t1-b-web", "t1-b-api"})
        self.assertEqual(Path(runs["t1-b-web"]["cwd"]), parts["web"])
        self.assertIn("web/*", runs["t1-b-web"]["prompt"])
        self.assertIn("api/*", runs["t1-b-web"]["prompt"])  # it is told whose files it must not touch

    def test_passing_lanes_are_integrated_into_the_main_worktree(self):
        main, parts = self.start_lanes("--verify", "test -f web/main.py && grep -q quota api/main.py")
        self.run_cli("build", "t1")
        (parts["web"] / "web" / "main.py").write_text("# web quota\n")
        (parts["api"] / "api" / "main.py").write_text("# api quota\n")
        r = self.run_cli("check", "t1")
        self.assertEqual(sorted(r["files"]), ["api/main.py", "web/main.py"])
        self.assertEqual((main / "web" / "main.py").read_text(), "# web quota\n")
        self.assertEqual((main / "api" / "main.py").read_text(), "# api quota\n")

    def test_a_lane_outside_its_folder_fails_and_only_it_gets_the_fix(self):
        main, parts = self.start_lanes()
        self.run_cli("build", "t1")
        (parts["web"] / "web" / "main.py").write_text("# web quota\n")
        (parts["api"] / "api" / "main.py").write_text("# api quota\n")
        (parts["api"] / "web" / "main.py").write_text("# api was here\n")
        r = self.run_cli("check", "t1", code=1)
        self.assertTrue(any(x.startswith("api:") and "web/main.py" in x for x in r["reasons"]))
        self.assertFalse(any(x.startswith("web:") for x in r["reasons"]))
        self.run_cli("fix", "t1")
        sends = self.sends()
        self.assertEqual(len(sends), 1)
        self.assertEqual(sends[0]["to"], self.run_cli("status", "t1")["parts"]["api"]["terminal"])

    def test_findings_go_to_the_lane_that_owns_the_file_and_fixes_are_reintegrated(self):
        main, parts = self.start_lanes()
        self.run_cli("build", "t1")
        (parts["web"] / "web" / "main.py").write_text("# web quota\n")
        (parts["api"] / "api" / "main.py").write_text("# api quota\n")
        self.run_cli("check", "t1")
        self.run_cli("review", "t1")
        out = main / ".drover"
        (out / "review-r1-general.json").write_text(json.dumps({"verdict": "FAIL", "findings": [
            {"kind": "bug", "file": "api/main.py", "line": 1, "what": "no limit", "cite": "# api quota"}]}))
        self.run_cli("fix", "t1")
        st = self.run_cli("status", "t1")
        self.assertEqual([s["to"] for s in self.sends()], [st["parts"]["api"]["terminal"]])
        (parts["api"] / "api" / "main.py").write_text("# api quota with limit\n")
        self.run_cli("check", "t1")
        self.assertEqual((main / "api" / "main.py").read_text(), "# api quota with limit\n")
        self.assertEqual((main / "web" / "main.py").read_text(), "# web quota\n")

    def test_bad_lane_name_is_refused(self):
        r = self.run_cli("start", "t1", "--goal", "g", "--lane", "Front_End", "web/*", code=2)
        self.assertIn("lane", r["error"])

    def test_commit_names_every_lane_builder(self):
        main, parts = self.start_lanes()
        self.run_cli("build", "t1")
        (parts["web"] / "web" / "main.py").write_text("# web quota\n")
        (parts["api"] / "api" / "main.py").write_text("# api quota\n")
        self.run_cli("check", "t1")
        self.run_cli("review", "t1")
        (main / ".drover" / "review-r1-general.json").write_text(json.dumps({"verdict": "PASS", "findings": []}))
        self.run_cli("commit", "t1", "-m", "quota")
        self.assertIn("built by codex+codex", self.git("log", "-1", "--format=%B", cwd=main))


class BestOfNTest(Base):
    SCORE = "python3 -c \"print(len(open('src/a.py').read()))\""

    def start_best(self, *extra):
        s = self.run_cli("start", "t1", "--goal", "make x longer", "--tries", "3", "--score", self.SCORE, *extra)
        return Path(s["worktree"]), {k: Path(v) for k, v in s["parts"].items()}

    def test_tries_get_their_own_worktrees_and_rotate_agents(self):
        main, parts = self.start_best()
        self.assertEqual(sorted(parts), ["try1", "try2", "try3"])
        self.run_cli("build", "t1", "--agents", "codex", "claude")
        agents = [r["argv"][0] for r in self.runs()]
        self.assertEqual(agents, ["codex", "claude", "codex"])

    def test_highest_passing_score_wins_and_the_rest_are_ended(self):
        main, parts = self.start_best("--verify", "python3 -c \"import ast; ast.parse(open('src/a.py').read())\"")
        self.run_cli("build", "t1")
        (parts["try1"] / "src" / "a.py").write_text("x = 'medium length'\n")
        (parts["try2"] / "src" / "a.py").write_text("x = 'the longest of them all, but broken'(\n")  # fails verify
        (parts["try3"] / "src" / "a.py").write_text("x = 'a little longer than try1'\n")
        r = self.run_cli("check", "t1")
        self.assertEqual(r["winner"], "try3")
        self.assertEqual({k: v["score"] for k, v in r["tries"].items()}, {"try1": 20.0, "try2": None, "try3": 32.0})
        self.assertEqual((main / "src" / "a.py").read_text(), "x = 'a little longer than try1'\n")
        st = self.run_cli("status", "t1")
        killed = [c[1] for c in self.calls() if c[0] == "kill"]
        self.assertIn(st["parts"]["try1"]["terminal"], killed)
        self.assertIn(st["parts"]["try2"]["terminal"], killed)
        self.assertNotIn(st["parts"]["try3"]["terminal"], killed)

    def test_no_passing_try_fails_and_each_gets_its_own_feedback(self):
        main, parts = self.start_best("--verify", "exit 1")
        self.run_cli("build", "t1")
        for p in parts.values():
            (p / "src" / "a.py").write_text("x = 2\n")
        r = self.run_cli("check", "t1", code=1)
        self.assertIsNone(r["winner"])
        self.run_cli("fix", "t1")
        self.assertEqual(len(self.sends()), 3)

    def test_a_score_that_is_not_a_number_does_not_win(self):
        s = self.run_cli("start", "t1", "--goal", "g", "--tries", "2", "--score", "echo fast")
        parts = {k: Path(v) for k, v in s["parts"].items()}
        self.run_cli("build", "t1")
        for p in parts.values():
            (p / "src" / "a.py").write_text("x = 2\n")
        r = self.run_cli("check", "t1", code=1)
        self.assertIn("score", " ".join(r["reasons"]))

    def test_reviewers_differ_from_the_winners_vendor(self):
        main, parts = self.start_best()
        self.run_cli("build", "t1", "--agents", "claude")
        (parts["try1"] / "src" / "a.py").write_text("x = 'winner'\n")
        (parts["try2"] / "src" / "a.py").write_text("x = 2\n")
        (parts["try3"] / "src" / "a.py").write_text("x = 3\n")
        self.run_cli("check", "t1")
        (self.tmp / "config" / "drover").mkdir(parents=True)
        (self.tmp / "config" / "drover" / "config.json").write_text(json.dumps({"reviewers": ["claude", "codex"]}))
        r = self.run_cli("review", "t1")
        self.assertEqual([x["agent"] for x in r["reviewers"]], ["codex"])

    def test_tries_need_a_score(self):
        r = self.run_cli("start", "t1", "--goal", "g", "--tries", "3", code=2)
        self.assertIn("--score", r["error"])

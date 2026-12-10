"""Council: several model families propose, judge each other's proposals blind, the votes are tallied."""
import json
import re
from pathlib import Path

from test_drover import Base


class CouncilTest(Base):
    def setUp(self):
        super().setUp()
        (self.tmp / "config" / "drover").mkdir(parents=True)
        (self.tmp / "config" / "drover" / "config.json").write_text(json.dumps({
            "agents": {"pi": {"argv": ["pi"], "vendor": "moonshot"}},
            "builder": "pi", "reviewers": ["codex", "claude"]}))
        s = self.run_cli("start", "t1", "--goal", "design a cache", "--council")
        self.main = Path(s["worktree"])
        self.out = self.main / ".drover"

    def propose_all(self):
        self.run_cli("propose", "t1")
        for agent in ("pi", "codex", "claude"):
            (self.out / f"proposal-{agent}.md").write_text(f"# plan by {agent}\n")

    def test_one_proposer_per_vendor(self):
        r = self.run_cli("propose", "t1")
        self.assertEqual([p["agent"] for p in r["proposers"]], ["pi", "codex", "claude"])
        self.assertTrue(all("proposal-" in x["prompt"] for x in self.runs()))

    def test_judging_needs_every_proposal(self):
        self.run_cli("propose", "t1")
        (self.out / "proposal-pi.md").write_text("plan\n")
        self.assertIn("proposal-codex.md", self.run_cli("judge", "t1", code=2)["error"])

    def test_judges_are_blind_and_never_see_their_own(self):
        self.propose_all()
        self.run_cli("judge", "t1")
        blind = {p.stem: p.read_text() for p in (self.out / "blind").glob("*.md")}
        self.assertEqual(sorted(blind), ["A", "B", "C"])
        own = {v.split()[-1]: k for k, v in blind.items()}  # agent -> its letter
        for r in [x for x in self.runs() if x["name"].startswith("t1-j-")]:
            agent = r["name"][len("t1-j-"):]
            letters = set(re.findall(r"blind/([A-C])\.md", r["prompt"]))
            self.assertEqual(letters, {"A", "B", "C"} - {own[agent]})
            self.assertNotIn("codex", r["prompt"].replace(f"judge-{agent}", ""))  # no author names

    def test_tally_reveals_authors_and_ranks_by_mean_score(self):
        self.propose_all()
        self.run_cli("judge", "t1")
        blind = {p.stem: p.read_text().split()[-1] for p in (self.out / "blind").glob("*.md")}
        letter = {agent: k for k, agent in blind.items()}
        votes = {"pi": {"codex": 6, "claude": 9}, "codex": {"pi": 4, "claude": 8}, "claude": {"pi": 5, "codex": 7}}
        for judge, given in votes.items():
            (self.out / f"judge-{judge}.json").write_text(json.dumps(
                {"scores": {letter[a]: s for a, s in given.items()}, "best_ideas": {letter[a]: "x" for a in given}}))
        r = self.run_cli("tally", "t1")
        self.assertEqual([x["author"] for x in r["ranking"]], ["claude", "codex", "pi"])
        self.assertEqual(r["ranking"][0]["mean"], 8.5)

    def test_a_malformed_judge_is_reported(self):
        self.propose_all()
        self.run_cli("judge", "t1")
        for agent in ("pi", "codex", "claude"):
            (self.out / f"judge-{agent}.json").write_text('{"scores": {}}')
        r = self.run_cli("tally", "t1", code=1)
        self.assertEqual(sorted(r["redo"]), ["claude", "codex", "pi"])

    def test_proposers_must_not_edit(self):
        self.run_cli("propose", "t1")
        (self.main / "src" / "a.py").write_text("x = 9\n")
        self.assertEqual(self.run_cli("guard", "t1", code=1)["edited"], ["src/a.py"])

    def test_goal_from_a_file_for_the_approved_plan(self):
        plan = self.tmp / "plan.md"
        plan.write_text("Build the cache as in proposal B.\n")
        s = self.run_cli("start", "t2", "--goal-file", str(plan))
        self.assertEqual(self.run_cli("status", "t2")["goal"], "Build the cache as in proposal B.")

"""Models: listing each CLI's models, specs agent:model@effort, the vendor rule per model, research."""
import json
import textwrap
import unittest

from test_drover import Base

FAKE_CODEX = textwrap.dedent("""\
    #!/bin/sh
    cat <<'J'
    {"models": [
     {"slug": "gpt-big", "visibility": "list", "description": "Most capable.", "priority": 1,
      "default_reasoning_level": "medium",
      "supported_reasoning_levels": [{"effort": "low"}, {"effort": "medium"}, {"effort": "high"}]},
     {"slug": "gpt-hidden", "visibility": "hide", "supported_reasoning_levels": []}]}
    J
""")
FAKE_PI = textwrap.dedent("""\
    #!/bin/sh
    if [ "$1" = "--help" ]; then
      echo "  --thinking <level>             Set thinking level: off, low, high"
      exit 0
    fi
    echo "provider  model                 context  max-out  thinking  images"
    echo "prox      auto/kimi-k9          1M       64K      yes       yes"
    echo "prox      claude/claude-mini-9  200K     64K      no        yes"
    echo "prox      other/thing-1         1M       64K      yes       no"
""")
FAKE_CLAUDE = textwrap.dedent("""\
    #!/bin/sh
    echo "  --effort <level>                      Effort level for the current session"
    echo "                                        (low, medium, high, xhigh, max)"
""")


class ModelsTest(Base):
    def setUp(self):
        super().setUp()
        bin_ = self.tmp / "bin"
        bin_.mkdir()
        for name, text in (("codex", FAKE_CODEX), ("pi", FAKE_PI), ("claude", FAKE_CLAUDE)):
            (bin_ / name).write_text(text)
            (bin_ / name).chmod(0o755)
        self.cfg_dir = self.tmp / "config" / "drover"
        self.cfg_dir.mkdir(parents=True)
        self.config({
            "claude": {"argv": [str(bin_ / "claude")]},  # the default templates stay
            "codex": {"argv": [str(bin_ / "codex")]},
            "pi": {"argv": [str(bin_ / "pi")], "vendor": "moonshot",  # templates: known by name
                   "only": ["prox/auto/*", "prox/claude/*"]},
        })

    def config(self, agents, **extra):
        (self.cfg_dir / "config.json").write_text(json.dumps({"agents": agents, **extra}))

    def catalog(self):
        return json.loads((self.cfg_dir / "models.json").read_text())

    def test_refresh_lists_each_cli_and_menu_merges(self):
        r = self.run_cli("models", "--refresh")
        self.assertEqual(r["refreshed"], {"claude": {"models": 4}, "codex": {"models": 1}, "pi": {"models": 3}})
        m = self.run_cli("models")["agents"]
        self.assertEqual(m["codex"]["models"]["gpt-big"]["efforts"], "low|medium|high")
        self.assertEqual(m["codex"]["models"]["gpt-big"]["use"], "Most capable.")
        self.assertEqual(m["claude"]["models"]["opus"]["efforts"], "low|medium|high|xhigh|max")
        pi = m["pi"]["models"]
        self.assertEqual(sorted(pi), ["prox/auto/kimi-k9", "prox/claude/claude-mini-9"])  # "only" filters
        self.assertEqual(pi["prox/claude/claude-mini-9"]["vendor"], "anthropic")  # the maker, not pi's
        self.assertEqual(pi["prox/claude/claude-mini-9"]["efforts"], "off")  # can't think
        self.assertEqual(pi["prox/auto/kimi-k9"]["efforts"], "off|low|high")

    def test_failed_listing_keeps_the_last_one(self):
        self.run_cli("models", "--refresh")
        (self.tmp / "bin" / "codex").write_text("#!/bin/sh\nexit 3\n")
        r = self.run_cli("models", "codex", "--refresh")
        self.assertIn("error", r["refreshed"]["codex"])
        self.assertIn("gpt-big", self.run_cli("models", "codex")["agents"]["codex"]["models"])

    def test_spec_reaches_the_command_line(self):
        self.run_cli("models", "--refresh")
        self.start()
        b = self.run_cli("build", "t1", "--agents", "codex:gpt-big@high")["builders"][0]
        self.assertEqual(b["agent"], "codex:gpt-big@high")
        argv = self.runs()[0]["argv"]
        self.assertEqual(argv[-4:], ["-m", "gpt-big", "-c", "model_reasoning_effort=high"])

    def test_unknown_model_or_effort_starts_nothing(self):
        self.run_cli("models", "--refresh")
        self.start()
        self.assertIn("no model", self.run_cli("build", "t1", "--agents", "codex:gpt-nope", code=2)["error"])
        self.assertIn("effort must be one of",
                      self.run_cli("build", "t1", "--agents", "codex:gpt-big@max", code=2)["error"])
        self.assertIn("effort must be one of",
                      self.run_cli("build", "t1", "--agents", "pi:prox/claude/claude-mini-9@high", code=2)["error"])
        self.assertIn("bad agent", self.run_cli("build", "t1", "--agents", "codex:", code=2)["error"])
        self.assertEqual(self.runs(), [])

    def test_plain_agent_and_effort_only(self):
        self.start()
        self.run_cli("build", "t1", "--agents", "claude@high")  # no listing needed: claude has no list yet
        self.assertEqual(self.runs()[0]["argv"][-2:], ["--effort", "high"])

    def test_reviewer_rule_uses_the_models_maker(self):
        self.run_cli("models", "--refresh")
        w, _ = self.start()
        self.run_cli("build", "t1", "--agents", "pi:prox/claude/claude-mini-9")
        (w / "src" / "a.py").write_text("x = 2\n")
        self.run_cli("check", "t1")
        self.assertIn("builder's vendor", self.run_cli("review", "t1", "--agent", "claude:opus", code=2)["error"])
        self.config({"claude": {"argv": [str(self.tmp / "bin" / "claude")]},
                     "codex": {"argv": [str(self.tmp / "bin" / "codex")]},
                     "pi": {"argv": [str(self.tmp / "bin" / "pi")], "vendor": "moonshot"}},
                    reviewers=["claude", "codex:gpt-big@low"])
        r = self.run_cli("review", "t1")["reviewers"]
        self.assertEqual([x["agent"] for x in r], ["codex:gpt-big@low"])

    def research_result(self, models):
        path = self.cfg_dir / "research" / "research.json"
        return {"FAKE_RUN_WRITE": json.dumps([str(path), json.dumps({"models": models})])}

    def test_research_keeps_only_sourced_answers_to_what_was_asked(self):
        self.run_cli("models", "codex", "pi", "--refresh")
        env = self.research_result({
            "codex:gpt-big": {"vendor": "OpenAI", "tier": "strong", "cost": "high", "use": "hard tasks",
                              "sources": ["https://example.com/gpt-big"]},
            "pi:prox/auto/kimi-k9": {"use": "cheap coding", "sources": []},
            "pi:prox/other/thing-1": {"use": "filtered out", "sources": ["https://x"]},
            "codex:gpt-made-up": {"use": "?", "sources": ["https://x"]},
        })
        r = self.run_cli("models", "codex", "pi", "--research", env=env, code=0)
        self.assertEqual(r["researched"], 1)
        self.assertEqual(sorted(d["why"] for d in r["dropped"]),
                         ["no source link", "not one of the models asked about", "not one of the models asked about"])
        run = self.runs()[0]
        self.assertEqual(run["argv"][-1], "--search")  # the first agent that can search: codex, with its flag
        self.assertEqual(r["by"], "codex")
        self.assertIn("codex:gpt-big", run["prompt"])
        self.assertNotIn("thing-1", run["prompt"])
        self.assertIn('pi:prox/auto/kimi-k9: search for "kimi-k9"', run["prompt"])
        res = self.catalog()["research"]["codex:gpt-big"]
        self.assertEqual((res["vendor"], res["tier"], res["cost"]), ("openai", "strong", "high"))
        self.assertFalse((self.cfg_dir / "research" / "pending.json").exists())
        # a refresh keeps research; the menu shows it; your config's word wins
        self.run_cli("models", "codex", "--refresh")
        self.assertEqual(self.run_cli("models", "codex")["agents"]["codex"]["models"]["gpt-big"]["use"], "hard tasks")
        # what is researched is not asked again
        again = self.run_cli("models", "codex", "--research", env=env)
        self.assertEqual(again["researched"], 0)

    def test_config_use_wins_over_research(self):
        self.run_cli("models", "codex", "--refresh")
        self.run_cli("models", "codex", "--research", env=self.research_result(
            {"codex:gpt-big": {"use": "from the web", "sources": ["https://example.com"]}}))
        self.config({"codex": {"argv": [str(self.tmp / "bin" / "codex")],
                               "models": {"gpt-big": {"use": "mine", "tier": "balanced"}}}})
        m = self.run_cli("models", "codex")["agents"]["codex"]["models"]["gpt-big"]
        self.assertEqual((m["use"], m["tier"]), ("mine", "balanced"))

    def test_council_with_specs(self):
        self.run_cli("models", "--refresh")
        self.run_cli("start", "t1", "--goal", "how?", "--council")
        r = self.run_cli("propose", "t1", "--agents", "codex:gpt-big@high", "claude:opus")["proposers"]
        self.assertTrue(r[0]["result"].endswith("proposal-codex_gpt-big_high.md"))


if __name__ == "__main__":
    unittest.main()

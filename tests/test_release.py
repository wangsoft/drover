"""scripts/release.sh refuses a commit whose CI did not pass. Only --dry-run, against a temp origin and a fake gh."""
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

RELEASE = Path(__file__).resolve().parent.parent / "scripts" / "release.sh"

# Answers `gh run list` from FAKE_GH_RUNS (newest first) as gh does: --status filters, then the newest 20.
# Anything else (a release, say) fails loudly.
FAKE_GH = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    args = sys.argv[1:]
    if args[:2] != ["run", "list"]:
        sys.exit("fake gh: unexpected " + " ".join(args))
    runs = json.loads(os.environ["FAKE_GH_RUNS"])
    if "--status" not in args and os.environ.get("FAKE_GH_UNFILTERED_FAILS"):
        sys.exit("HTTP 503 Service Unavailable")
    if "--status" in args and os.environ.get("FAKE_GH_FILTERED_EMPTY"):  # CI finishes between the two lookups
        runs = []
    elif "--status" in args:
        runs = [r for r in runs if r["conclusion"] == args[args.index("--status") + 1]]
    print(json.dumps(runs[:20]))
""")

# The real git, except that tagging and pushing are refused: a dry run must never get that far.
FAKE_GIT = textwrap.dedent("""\
    #!/bin/sh
    case "$1" in tag|push) echo "fake git: refused $*" >&2; exit 98 ;; esac
    exec "$REAL_GIT" "$@"
""")


class ReleaseGateTest(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / "drover"
        bin_ = self.tmp / "bin"
        bin_.mkdir()
        for name, text in (("gh", FAKE_GH), ("git", FAKE_GIT)):
            (bin_ / name).write_text(text)
            (bin_ / name).chmod(0o755)
        self.script_env = {"PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "REAL_GIT": shutil.which("git"),
                           "DROVER_RELEASE_SKIP_TESTS": "1"}
        self.env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                    "GIT_COMMITTER_EMAIL": "t@t"}
        (self.repo / "scripts").mkdir(parents=True)
        (self.repo / "drover").mkdir()
        shutil.copy(RELEASE, self.repo / "scripts" / "release.sh")
        (self.repo / "drover" / "__init__.py").write_text('__version__ = "9.9.9"\n')
        (self.repo / "CHANGELOG.md").write_text("# Changelog\n\n## 9.9.9 — 2026-01-01\n\n- a change\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "release")
        self.origin = self.tmp / "origin.git"
        self.git("clone", "-q", "--bare", str(self.repo), str(self.origin))
        self.git("remote", "add", "origin", str(self.origin))
        self.git("fetch", "-q", "origin")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", str(cwd or self.repo), *args], check=True, capture_output=True,
                              text=True, env=self.env).stdout

    def release(self, runs, **env):
        r = subprocess.run(["sh", str(self.repo / "scripts" / "release.sh"), "--dry-run"], capture_output=True,
                           text=True, env={**self.env, **self.script_env, "FAKE_GH_RUNS": json.dumps(runs), **env})
        self.assertEqual(self.git("tag"), "")  # a dry run never tags, here or at origin
        self.assertEqual(self.git("tag", cwd=self.origin), "")
        return r

    def test_a_successful_run_on_the_commit_passes(self):
        r = self.release([{"status": "completed", "conclusion": "success"}])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        sha = self.git("rev-parse", "HEAD").strip()
        self.assertIn("ci passed on " + sha, r.stdout)
        self.assertIn("would release v9.9.9 at " + sha, r.stdout)

    def test_a_success_behind_twenty_newer_runs_passes(self):
        cancelled = [{"status": "completed", "conclusion": "cancelled"}] * 20
        r = self.release(cancelled + [{"status": "completed", "conclusion": "success"}])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_success_needs_no_other_lookup(self):
        r = self.release([{"status": "completed", "conclusion": "success"}], FAKE_GH_UNFILTERED_FAILS="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_success_seen_only_by_the_second_lookup_passes(self):
        r = self.release([{"status": "completed", "conclusion": "success"}], FAKE_GH_FILTERED_EMPTY="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("would release v9.9.9", r.stdout)

    def test_a_failed_run_stops_the_release(self):
        r = self.release([{"status": "completed", "conclusion": "failure"}])
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ci did not pass on this commit: failure", r.stderr)
        self.assertNotIn("would release", r.stdout)

    def test_a_run_in_progress_stops_the_release(self):
        r = self.release([{"status": "in_progress", "conclusion": ""}])
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ci is still in progress", r.stderr)
        self.assertNotIn("would release", r.stdout)

    def test_no_run_stops_the_release(self):
        r = self.release([])
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ci has no run on this commit", r.stderr)
        self.assertNotIn("would release", r.stdout)


if __name__ == "__main__":
    unittest.main()

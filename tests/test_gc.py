"""Task cleanup in throwaway Git repositories."""
import json
import shutil
from pathlib import Path

from test_drover import Base


class GcTest(Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def gc(self, *args, **kwargs):
        return self.run_cli("gc", *args, **kwargs)["tasks"]

    def commit_work(self, worktree):
        self.git("commit", "-q", "--allow-empty", "-m", "task work", cwd=worktree)

    def test_preview_then_remove_a_merged_task(self):
        worktree, _ = self.start()
        self.commit_work(worktree)
        self.git("merge", "-q", "--ff-only", "drover/t1")

        [task] = self.gc()

        self.assertEqual(task["id"], "t1")
        self.assertEqual(Path(task["repo"]).resolve(), self.repo)
        self.assertEqual(task["worktrees"], [str(worktree)])
        self.assertEqual(task["branches"], ["drover/t1"])
        self.assertTrue(task["can_remove"])
        self.assertFalse(task["removed"])
        self.assertTrue(worktree.is_dir())
        self.assertIn("drover/t1", self.git("branch", "--list", "drover/t1"))

        [task] = self.gc("--yes")

        self.assertTrue(task["removed"])
        self.assertFalse(worktree.exists())
        self.assertFalse(worktree.parent.exists())
        self.assertEqual(self.git("branch", "--list", "drover/t1"), "")
        self.assertNotIn(str(worktree), self.git("worktree", "list", "--porcelain"))

    def test_unmerged_part_keeps_the_whole_task(self):
        started = self.run_cli("start", "t1", "--goal", "g", "--lane", "api", "src/*")
        part = Path(started["parts"]["api"])
        self.commit_work(part)

        [task] = self.gc("--yes")

        self.assertFalse(task["can_remove"])
        self.assertIn("unmerged", task["reason"])
        self.assertIn("drover/t1--api", task["reason"])
        self.assertTrue(part.is_dir())
        self.assertTrue(Path(started["worktree"]).is_dir())

    def test_task_merged_elsewhere_is_kept_until_merged_into_main_checkout(self):
        worktree, _ = self.start()
        self.commit_work(worktree)
        self.git("branch", "other", "drover/t1")

        [task] = self.gc("--yes")

        self.assertFalse(task["can_remove"])
        self.assertIn("unmerged", task["reason"])
        self.assertTrue(worktree.is_dir())

    def test_dirty_worktree_is_kept(self):
        worktree, _ = self.start()
        (worktree / "src" / "a.py").write_text("x = 2\n")

        [task] = self.gc("--yes")

        self.assertFalse(task["can_remove"])
        self.assertIn("changes", task["reason"])
        self.assertTrue(worktree.is_dir())

    def test_live_terminal_is_kept_even_when_its_turn_is_done(self):
        worktree, _ = self.start()
        self.run_cli("build", "t1")

        [task] = self.gc("--yes", env={"FAKE_STATUS": "done"})

        self.assertFalse(task["can_remove"])
        self.assertIn("live terminal", task["reason"])
        self.assertTrue(worktree.is_dir())

    def test_hc_error_keeps_the_task(self):
        worktree, _ = self.start()
        self.run_cli("build", "t1")

        [task] = self.gc("--yes", env={"FAKE_GET_ERROR": "1"})

        self.assertFalse(task["can_remove"])
        self.assertIn("unknown", task["reason"])
        self.assertTrue(worktree.is_dir())

    def test_finished_terminal_does_not_keep_the_task(self):
        worktree, _ = self.start()
        self.run_cli("build", "t1")

        [task] = self.gc("--yes", env={"FAKE_TERMINAL_STATE": "finished"})

        self.assertTrue(task["removed"])
        self.assertFalse(worktree.exists())

    def test_terminal_removed_by_close_does_not_keep_the_task(self):
        worktree, _ = self.start()
        self.run_cli("build", "t1")
        self.run_cli("close", "t1")

        [task] = self.gc("--yes")

        self.assertTrue(task["removed"], task)
        self.assertFalse(worktree.exists())

    def test_live_terminal_recorded_only_in_pending_keeps_the_task(self):
        worktree, out = self.start()
        self.run_cli("build", "t1")
        state_file = out / "state.json"
        state = json.loads(state_file.read_text())
        state["parts"]["build"]["terminal"] = None
        state_file.write_text(json.dumps(state))

        [task] = self.gc("--yes")

        self.assertFalse(task["can_remove"])
        self.assertIn("live terminal", task["reason"])
        self.assertTrue(worktree.is_dir())

    def test_legacy_task_with_deleted_branch_is_found(self):
        worktree = self.repo.with_name("proj.drover") / "old"
        self.git("worktree", "add", "-q", "--detach", str(worktree))
        out = worktree / ".drover"
        out.mkdir()
        (out / ".gitignore").write_text("*\n")
        state = {"id": "old", "worktree": str(worktree), "branch": "drover/old"}
        (out / "state.json").write_text(json.dumps(state))

        [task] = self.gc("--yes")

        self.assertEqual(task["id"], "old")
        self.assertTrue(task["removed"])
        self.assertFalse(worktree.exists())
        self.assertTrue(worktree.parent.is_dir())

    def test_all_includes_a_second_repo_with_the_same_task_id(self):
        first, _ = self.start()
        first_repo = self.repo
        second_repo = self.tmp / "other" / first_repo.name
        self.git("clone", "-q", str(first_repo), str(second_repo))
        self.repo = second_repo
        second, _ = self.start()
        self.commit_work(second)
        self.git("merge", "-q", "--ff-only", "drover/t1")
        self.repo = first_repo
        self.assertEqual([task["worktrees"] for task in self.gc()], [[str(first)]])

        tasks = self.gc("--all", "--yes")

        self.assertEqual({task["repo"]: task["id"] for task in tasks},
                         {str(first_repo): "t1", str(second_repo): "t1"})
        self.assertTrue(all(task["removed"] for task in tasks))
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())

    def test_removal_failure_keeps_state_until_parts_are_removed_and_other_tasks_continue(self):
        started = self.run_cli("start", "t1", "--goal", "g", "--lane", "api", "src/*")
        worktree, part = Path(started["worktree"]), Path(started["parts"]["api"])
        other = Path(self.run_cli("start", "t2", "--goal", "g")["worktree"])
        self.git("worktree", "lock", str(worktree))

        tasks = {task["id"]: task for task in self.gc("--yes")}

        self.assertFalse(tasks["t1"]["removed"])
        self.assertIn(f"git worktree remove {worktree}:", tasks["t1"]["error"])
        self.assertTrue(worktree.is_dir())
        self.assertFalse(part.exists())
        self.assertIn("drover/t1--api", self.git("branch", "--list", "drover/t1--api"))
        self.assertTrue(tasks["t2"]["removed"])
        self.assertFalse(other.exists())

        self.git("worktree", "unlock", str(worktree))
        [task] = self.gc("--yes")
        self.assertTrue(task["removed"])
        self.assertFalse(worktree.parent.exists())
        self.assertEqual(self.git("branch", "--list", "drover/*"), "")

"""List task worktrees and clean up merged tasks after their terminals finish."""
from __future__ import annotations

import errno
import json
from pathlib import Path

from .core import (Fail, TerminalNotFound, git, git_result, legacy_worktree_of, load_config, main_repo, out, out_dir,
                   term_info, worktree_of)


def directories(path: Path) -> list[Path]:
    try:
        return sorted(p for p in path.iterdir() if not p.is_symlink() and p.is_dir())
    except FileNotFoundError:
        return []


def terminals(value):
    if isinstance(value, dict):
        if value.get("terminal"):
            yield value["terminal"]
        for item in value.values():
            yield from terminals(item)
    elif isinstance(value, list):
        for item in value:
            yield from terminals(item)


def check_terminals(state: dict) -> None:
    for terminal in dict.fromkeys(terminals(state)):
        try:
            status = term_info(terminal)["state"]
        except TerminalNotFound:
            continue
        except (Fail, OSError, AttributeError, TypeError, ValueError) as e:
            raise Fail(f"terminal {terminal}: unknown ({e})") from e
        if status == "live":
            raise Fail(f"live terminal: {terminal}")
        if status != "finished":
            raise Fail(f"terminal {terminal}: unknown state {status!r}")


def merged_branches(repo: Path, branches: list[str]) -> list[str]:
    refs = [f"refs/heads/{branch}" for branch in branches]
    listed = git_result(repo, "for-each-ref", "--format=%(refname)", "--", *refs)
    # Git skips broken refs with a warning, which must not count as a deleted branch.
    if listed.returncode or listed.stderr:
        raise Fail(f"could not list task branches: {listed.stderr.strip()}")
    existing = set(listed.stdout.splitlines())
    merged = []
    for branch, ref in zip(branches, refs):
        if ref not in existing:
            continue
        result = git_result(repo, "merge-base", "--is-ancestor", ref, "HEAD")
        if result.returncode == 1:
            raise Fail(f"unmerged branch: {branch}")
        if result.returncode != 0:
            raise Fail(f"could not check branch {branch}: {result.stderr.strip()}")
        merged.append(branch)
    return merged


def collect(worktree: Path, expected_repo: Path | None, *, remove: bool, modern: bool) -> dict:
    task = {"id": worktree.name, "repo": str(expected_repo) if expected_repo else None, "worktrees": [str(worktree)],
            "branches": [], "can_remove": False, "removed": False}
    try:
        state = json.loads((out_dir(worktree) / "state.json").read_text())
        if Path(state["worktree"]).resolve() != worktree:
            raise Fail(f"state worktree does not match {worktree}")
        branch = state.get("branch", f"drover/{worktree.name}")
        branches = [branch]
        parts = []
        for name, part in state.get("parts", {}).items():
            path = Path(part["worktree"]).resolve()
            if path == worktree:  # the single builder shares the task's worktree
                continue
            if path != worktree.with_name(f"{worktree.name}--{name}"):
                raise Fail(f"unexpected worktree for part {name}: {path}")
            parts.append(path)
            branches.append(f"drover/{worktree.name}--{name}")
        task.update(worktrees=[str(path) for path in [worktree, *parts]], branches=branches)

        # Git lists the main checkout first and uses NUL delimiters for paths containing newlines.
        registered = [Path(line[len("worktree "):]).resolve()
                      for line in git(worktree, "worktree", "list", "--porcelain", "-z").split("\0")
                      if line.startswith("worktree ")]
        repo, *linked = registered
        task["repo"] = str(repo)
        if expected_repo is not None and repo != expected_repo:
            raise Fail(f"worktree belongs to {repo}, expected {expected_repo}")
        if worktree not in linked:
            raise Fail(f"not a linked Git worktree: {worktree}")
        if not isinstance(branch, str):
            raise Fail("invalid task branch in state")
        git(repo, "check-ref-format", f"refs/heads/{branch}")

        # A retry may find parts that an earlier run already removed before hitting a Git error.
        paths = []
        for path in [*parts, worktree]:
            if path not in linked and not path.exists():
                continue
            if path not in linked or not path.is_dir():
                raise Fail(f"unavailable linked Git worktree: {path}")
            if git(path, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none").strip():
                raise Fail(f"uncommitted changes in {path}")
            paths.append(path)
        branches = merged_branches(repo, branches)
        check_terminals(state)
        task["can_remove"] = True
    except (Fail, OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        task["reason"] = str(e)
        return task

    if remove:
        try:
            for path in paths:
                git(repo, "worktree", "remove", str(path))
            for branch in branches:
                git(repo, "branch", "-d", "--", branch)
            if modern:
                try:
                    worktree.parent.rmdir()
                except OSError as e:
                    if e.errno not in (errno.ENOTEMPTY, errno.EEXIST, errno.ENOENT):
                        raise
            task["removed"] = True
        except (Fail, OSError) as e:
            task["error"] = str(e)
    return task


def cmd_gc(a) -> None:
    try:
        repo = main_repo().resolve()
    except Fail:
        if not a.all:
            raise
        repo = None
    cfg = load_config(repo, resolve_agents=False)
    root = ((repo or Path.cwd()) / Path(cfg["worktrees"]).expanduser()).resolve()
    try:
        if a.all:
            folders = [(folder, None, True) for folder in directories(root)]
        else:
            folders = [(worktree_of(repo, "", root=str(root)), repo, True)]
        if repo is not None:
            folders.append((legacy_worktree_of(repo, ""), repo, False))
        tasks = [collect(path, owner, remove=a.yes, modern=modern)
                 for folder, owner, modern in folders for path in directories(folder)
                 if (out_dir(path) / "state.json").is_file()]
    except OSError as e:
        raise Fail(str(e)) from e
    out({"dry_run": not a.yes, "tasks": tasks})

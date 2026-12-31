"""Plumbing shared by every command: config, task state, git, hc, prompts."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import string
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "prompts"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,15}$")  # terminal names add up to 13 more; hc allows 32
PART_RE = re.compile(r"^[a-z0-9]{1,8}$")
SETTLED = {"done", "idle", "blocked", "error"}
QUIET_LIMIT = float(os.environ.get("DROVER_QUIET_LIMIT", 180))
BOOT_LIMIT = 90  # seconds an agent may sit at turn 0 (a trust or login dialog) before we say so

# The agents drover knows (see agents.json). None is required: the config's agents are the
# installed ones of these, plus your own; "use" keeps only those you chose in `drover setup`.
CATALOG = {k: v for k, v in json.loads((Path(__file__).parent / "agents.json").read_text()).items()
           if not k.startswith("_")}
DEFAULTS = {
    "agents": {},
    "use": None,
    "builder": None,
    "reviewers": None,
    "roles": ["security", "edge_cases", "simplicity", "ux"],
    "large_lines": 300,
    "max_rounds": 3,
    "prepare": "",
    "verify": "",
    "allowed": [],
    "verify_timeout": 900,
    "worktrees": "~/.drover/worktrees",
}


class Fail(Exception):
    """A usage or setup error: printed as {"error": ...}, exit 2."""


class TerminalNotFound(Fail):
    """hc confirmed that the requested terminal does not exist."""


def out(obj: dict, code: int = 0) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1))
    sys.exit(code)


def git_result(cwd, *args: str, input: str | None = None) -> subprocess.CompletedProcess[str]:
    # quotepath off: paths come back as written (src/café.py), not quoted and escaped
    return subprocess.run(["git", "-c", "core.quotepath=false", "-C", str(cwd), *args],
                          capture_output=True, text=True, input=input)


def git(cwd, *args: str, check: bool = True, input: str | None = None) -> str:
    r = git_result(cwd, *args, input=input)
    if check and r.returncode != 0:
        raise Fail(f"git {' '.join(args)}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout


def hc(*args: str) -> dict:
    exe = os.environ.get("DROVER_HC", "hc")
    r = subprocess.run([exe, *args], capture_output=True, text=True)
    # hc prints results on stdout and errors, as {"error": ...}, on stderr
    text = (r.stdout if r.returncode == 0 or r.stdout.strip() else r.stderr).strip()
    try:
        data = json.loads(text) if text else {}
    except json.JSONDecodeError:
        data = {"raw": text}
    if r.returncode != 0 or "error" in data:
        error = data.get("error")
        detail = f"hc {args[0]}: {error or r.stderr.strip() or text}"
        if args[0] == "get" and r.returncode == 3 and isinstance(error, dict) and error.get("kind") == "not_found":
            raise TerminalNotFound(detail)
        raise Fail(detail)
    return data


def end_terminal(t: str) -> None:
    """Kill and remove a terminal; one that is already gone is fine."""
    for verb in ("kill", "rm"):
        try:
            hc(verb, t)
        except Fail:
            pass


def main_repo() -> Path:
    """The main checkout's top folder, from inside it or any of its worktrees."""
    common = git(Path.cwd(), "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return Path(common).parent


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "drover"


def installed(cmd: str) -> bool:
    return shutil.which(cmd, path=os.environ.get("DROVER_PATH")) is not None  # DROVER_PATH: tests


def catalog_entry(key: str, a: dict) -> dict:
    """What drover knows of an agent's CLI, by its command's name (else by the agent's name)."""
    cmd = Path((a.get("argv") or [key])[0]).name
    entry = CATALOG.get(cmd) or CATALOG.get(key) or {}
    return {k: v for k, v in entry.items() if k != "checked"}


def load_config(repo: Path | None, *, resolve_agents: bool = True) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    if resolve_agents:
        cfg["agents"] = {k: {} for k, e in CATALOG.items() if installed(e["argv"][0])}
    for path in (config_home() / "config.json", repo and repo / ".drover.json"):
        if path and path.exists():
            try:
                extra = json.loads(path.read_text())
            except json.JSONDecodeError as e:
                raise Fail(f"{path}: {e}")
            agents = dict(cfg["agents"])
            for key, a in extra.pop("agents", {}).items():  # field by field: keeps the default templates
                agents[key] = {**agents.get(key, {}), **a}
            cfg.update(extra)
            cfg["agents"] = agents
    if not resolve_agents:
        return cfg
    if cfg["use"] is not None:
        missing = [k for k in cfg["use"] if k not in cfg["agents"]]
        if missing:
            raise Fail(f"\"use\" names {', '.join(missing)}, not installed or configured; run `drover setup`")
        cfg["agents"] = {k: cfg["agents"][k] for k in cfg["use"]}
    for key, a in list(cfg["agents"].items()):
        a = {**catalog_entry(key, a), **a}
        if not isinstance(a.get("argv"), list) or not a["argv"]:
            raise Fail(f"agent {key!r} needs an argv list (the command that starts it)")
        a["vendor"] = a.get("vendor") or key  # many families: the model's name decides, else its own
        cfg["agents"][key] = a
    if not cfg["agents"]:
        raise Fail("no coding agent found: install one drover knows (" + ", ".join(CATALOG) +
                   ") or add yours under \"agents\" in ~/.config/drover/config.json")
    keys = list(cfg["agents"])
    cfg["builder"] = cfg["builder"] or keys[0]
    if cfg["reviewers"] is None:
        bv = cfg["agents"].get(cfg["builder"], {}).get("vendor")
        cfg["reviewers"] = [k for k in keys if cfg["agents"][k]["vendor"] != bv] or [k for k in keys if k != cfg["builder"]]
    return cfg


def worktree_of(repo: Path, tid: str, part: str | None = None, *, root: str) -> Path:
    digest = hashlib.sha1(str(repo.resolve()).encode("utf-8")).hexdigest()[:6]
    return repo / os.path.expanduser(root) / f"{repo.name}-{digest}" / (f"{tid}--{part}" if part else tid)


def legacy_worktree_of(repo: Path, tid: str) -> Path:
    return repo.parent / f"{repo.name}.drover" / tid


def out_dir(worktree) -> Path:
    # Inside the worktree, ignored by git (its own .gitignore says `*`): agents write their reports
    # there without folder grants or trust dialogs (Codex's sandbox, Claude's --add-dir), and it
    # never shows up in the change or the guard.
    return Path(worktree) / ".drover"


def new_worktree(repo: Path, path: Path, branch: str, base: str) -> None:
    git(repo, "worktree", "add", "-q", "-b", branch, str(path), base)
    out_dir(path).mkdir()
    (out_dir(path) / ".gitignore").write_text("*\n")


def prepare(worktrees: list[Path], cmd: str, timeout: int) -> None:
    """Run the project's prepare command (install dependencies) in each new worktree."""
    for w in worktrees:
        code, output = run_shell(cmd, str(w), timeout)
        if code != 0:
            raise Fail(f"prepare command failed (exit {code}) in {w}: {cmd}\n{output[-3000:]}")
        left = git(w, "status", "--porcelain").strip()
        if left:  # it would be committed as the builder's work
            raise Fail(f"the prepare command changed files git sees; ignore them in git or don't create them:\n{left}")


def discard_worktree(repo: Path, path: Path, branch: str) -> None:
    """Undo new_worktree(), before any agent has worked in it."""
    git(repo, "worktree", "remove", "--force", str(path))
    git(repo, "branch", "-D", "--", branch)


def check_id(tid: str) -> None:
    if not ID_RE.match(tid):
        raise Fail(f"bad id {tid!r}: lowercase letters, digits and -, at most 16")


def load(tid: str) -> tuple[dict, Path]:
    check_id(tid)
    repo = main_repo()
    root = load_config(repo, resolve_agents=False)["worktrees"]
    for w in (worktree_of(repo, tid, root=root), legacy_worktree_of(repo, tid)):
        d = out_dir(w)
        f = d / "state.json"
        if f.exists():
            return json.loads(f.read_text()), d
    raise Fail(f"no task {tid!r} here; start it with: drover start {tid} --goal ...")


def save(st: dict, d: Path) -> None:
    tmp = d / "state.json.tmp"
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1))
    tmp.replace(d / "state.json")


def render(name: str, **values) -> str:
    return string.Template((PROMPTS / name).read_text()).substitute(**values)


def term_info(t: str) -> dict:
    info = hc("get", t, "--json")
    status = info.get("status")
    return {"state": info.get("state"), "turn": info.get("turn", 0),
            "status": status.get("state") if isinstance(status, dict) else status}


def launch(st: dict, name: str, cwd: str, argv: list[str], prompt: str, task=None, result=None) -> str:
    """Start an agent and give it its task; wait() follows it from here.

    task: how the task reaches it: None, as its last argument; a list, after those arguments;
    "send", typed in once its screen has settled. result: the file it writes when done, which
    tells wait() it finished when the agent doesn't report its status to hc."""
    end_terminal(name)  # an earlier attempt at this same step still holds the name: replaced
    if st.get("auto"):
        st["auto"]["agents"] += 1  # counted against the budget
    tail = [] if task == "send" else [*(task or []), prompt]
    if Path(argv[0]).name == "codex":
        # Trust this folder for this session only, so no dialog; Codex matches the real path, not a symlink.
        folder = json.dumps(os.path.realpath(cwd), ensure_ascii=False)
        argv = [argv[0], "-c", f'projects={{{folder}={{trust_level="trusted"}}}}', *argv[1:]]
    r = hc("run", "--bg", "--json", "--name", name, "--cwd", cwd, "--", *argv, *tail)
    if task == "send":
        settle(r["address"])
        hc("send", r["address"], prompt)
    st["pending"].append({"terminal": r["address"], "name": name, "turn": 0, "since": time.time(),
                          "result": str(result) if result else None})
    return r["address"]


def screen(t: str) -> str:
    try:
        return hc("read", t, "--lines", "40").get("raw", "")
    except Fail:
        return ""


def settle(t: str, limit: float = 60) -> None:
    """Until the agent's screen has text and stops changing: it is ready to be typed to."""
    end, last, same = time.time() + limit, None, 0
    while time.time() < end:
        now = screen(t).strip()
        same = same + 1 if now and now == last else 0
        if same >= 3:
            return
        last = now
        time.sleep(1)


DIALOG = re.compile(r"trust|log ?in|sign ?in|authenticat|登录|登入", re.I)


def result_done(p: dict) -> bool:
    """The agent wrote its result file and has left it alone for a few seconds."""
    f = Path(p["result"]) if p.get("result") else None
    return bool(f and f.exists() and time.time() - f.stat().st_mtime > 3)


def settled(p: dict, info: dict) -> bool:
    if info["state"] == "finished" or (info["turn"] > p["turn"] and info["status"] in SETTLED):
        return True
    return info["status"] is None and result_done(p)  # an agent that doesn't report to hc


def wait_terminal(p: dict, began: float, deadline: float) -> dict:
    """Until terminal p (as launch() recorded it) has taken a turn and stopped working.

    `hc wait` alone can't be used: an agent started with its prompt as an argument reports idle at
    turn 0 before it reads it, and that counts as stopped."""
    stalled = False
    last, quiet = None, time.time()
    while True:
        info = term_info(p["terminal"])
        if settled(p, info):
            break
        left = deadline - time.time()
        if left <= 0 or info["status"] in ("blocked", "error"):
            break  # blocked: a question or a dialog on its screen, even before its first turn
        if info["status"] is None:
            # It doesn't report: a working agent's screen moves (a spinner, a timer); one that hit
            # an error (no API key, the service down) or froze shows the same screen.
            now = screen(p["terminal"])
            if now != last:
                last, quiet = now, time.time()
            elif time.time() - quiet > QUIET_LIMIT:
                stalled = True
                break
        if info["status"] in (None, "idle") and info["turn"] <= p["turn"]:
            # counted from this call too: after someone answered a dialog, it gets a fresh start
            if time.time() - max(p.get("since", 0), began) > BOOT_LIMIT:
                # A reporting agent that never took its task: a dialog, or the send was lost. One
                # that doesn't report may just be working: only a dialog on its screen says it's stuck.
                if info["status"] is not None or info["turn"] > 0 or DIALOG.search(screen(p["terminal"])):
                    stalled = True
                    break
            time.sleep(min(2, left))  # hc wait would return at once on this idle
        else:
            hc("wait", p["terminal"], "--timeout", str(int(max(1, min(left, 120)))), "--json")
    return {"name": p["name"], "terminal": p["terminal"], **info, "done": settled(p, info), "stalled": stalled}


def needs_look(r: dict) -> bool:
    return r["stalled"] or r["status"] in ("blocked", "error") or r["state"] == "finished"


def stage(w: str, byproducts: list[str]) -> str:
    """Stage everything except the verify command's leftovers; return the tree."""
    git(w, "add", "-A")
    if byproducts:
        git(w, "reset", "-q", "--", *byproducts, check=False)
    return git(w, "write-tree").strip()


def changed_files(w: str, base: str) -> list[str]:
    # --no-renames: a move lists both paths, so moving a file out of scope can't hide its removal
    return [f for f in git(w, "diff", "--cached", "--name-only", "--no-renames", base).splitlines() if f]


def changed_lines(w: str, base: str) -> int:
    n = 0
    for line in git(w, "diff", "--cached", "--numstat", "--no-renames", base).splitlines():
        a, b, _ = line.split("\t", 2)
        n += (int(a) if a.isdigit() else 0) + (int(b) if b.isdigit() else 0)
    return n


def matches(path: str, globs: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, g) for g in globs)


def run_shell(cmd: str, cwd: str, timeout: int) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        partial = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return 124, f"timed out after {timeout}s\n{partial}"


def run_verify(cmd: str, w: str, byproducts: list[str], timeout: int) -> dict:
    """Run the acceptance command in w, after staging. New files it leaves join byproducts (not
    committed); tracked files it changes are reported in `changed`: nobody checked those edits."""
    code, output = run_shell(cmd, w, timeout)
    (out_dir(w) / "verify.log").write_text(output)
    new = [f for f in git(w, "ls-files", "--others", "--exclude-standard").splitlines() if f]
    byproducts[:] = sorted(set(byproducts) | set(new))
    changed = [f for f in git(w, "diff", "--name-only", "--no-renames").splitlines() if f]
    return {"cmd": cmd, "code": code, "tail": output[-3000:], "log": str(out_dir(w) / "verify.log"),
            "changed": changed}


def verify_reasons(v: dict | None) -> list[str]:
    if not v:
        return []
    reasons = [f"verify command failed (exit {v['code']})"] if v["code"] != 0 else []
    if v["changed"]:
        reasons.append("the verify command changed files, which then went unchecked; make it leave them "
                       "alone: " + ", ".join(v["changed"]))
    return reasons


def apply_diff(w: str, base: str, tree: str) -> None:
    """Apply base..tree to w's index and files, as bytes: text files need not be UTF-8."""
    diff = subprocess.run(["git", "-C", w, "diff", "--binary", "--no-renames", base, tree],
                          capture_output=True, check=True).stdout
    if diff:
        r = subprocess.run(["git", "-C", w, "apply", "--index"], input=diff, capture_output=True)
        if r.returncode != 0:
            raise Fail(f"git apply: {r.stderr.decode(errors='replace').strip()}")

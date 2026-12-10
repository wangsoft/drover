"""drover setup: find the coding agents installed here, and choose which take part.

Nothing is tied to one agent: the choice goes to ~/.config/drover/config.json as "use" (who takes
part), "builder" and "reviewers", and can be changed by running this again or editing the file.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from .core import CATALOG, DIALOG, Fail, config_home, end_terminal, hc, out, screen, settle

LOGIN = re.compile(r"log ?in|sign ?in|authenticat|登录|登入|api key", re.I)


def version(path: str) -> str | None:
    try:
        r = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=15)
        return (r.stdout or r.stderr).strip().splitlines()[0][:60] if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return None


def probe(key: str, argv: list[str]) -> str:
    """Start it with no task (no model call) and read what it shows first."""
    name = f"drover-probe-{key}"
    try:
        r = hc("run", "--bg", "--json", "--name", name, "--cwd", tempfile.mkdtemp(prefix="drover-probe-"), "--", *argv)
    except Fail as e:
        return f"did not start: {e}"
    try:
        settle(r["address"], limit=30)
        text = screen(r["address"])
    finally:
        end_terminal(name)
    if LOGIN.search(text) and "trust" not in text.lower():
        return "needs a login: start it once yourself"
    if DIALOG.search(text):
        return "asks to trust a folder on first use (drover answers that)"
    return "ready" if text.strip() else "shows nothing readable (a full-screen app): fine if it writes its result"


def ask(question: str, default: str) -> str:
    print(f"{question} [{default}]: ", end="", file=sys.stderr, flush=True)
    line = sys.stdin.readline().strip()
    return line or default


def pick_reviewers(chosen: list[str], builder: str) -> list[str]:
    vendor = lambda k: CATALOG.get(k, {}).get("vendor") or k  # noqa: E731
    return [k for k in chosen if vendor(k) != vendor(builder)] or [k for k in chosen if k != builder]


def cmd_setup(a) -> None:
    found = []
    for key, e in CATALOG.items():
        path = shutil.which(e["argv"][0], path=os.environ.get("DROVER_PATH"))
        if path and a.probe and sys.stdin.isatty():
            print(f"  checking {key}…", file=sys.stderr, flush=True)
        row = {"agent": key, "installed": bool(path), "version": version(path) if path else None,
               "checked_with": e.get("checked")}
        if path and a.probe:
            row["first_start"] = probe(key, e["argv"])
        found.append(row)
    have = [r["agent"] for r in found if r["installed"]]
    if not have and not a.agents:
        raise Fail("no coding agent drover knows is installed: " + ", ".join(CATALOG))
    interactive = sys.stdin.isatty() and not a.yes and not a.agents
    if interactive:
        for r in found:
            mark = "✓" if r["installed"] else "-"
            print(f"  {mark} {r['agent']:<9} {r['version'] or 'not installed'}"
                  + (f"  ({r['first_start']})" if r.get("first_start") else ""), file=sys.stderr)
        chosen = ask("Agents that take part (space-separated)", " ".join(have)).split()
    else:
        chosen = a.agents or have
    unknown = [k for k in chosen if k not in have and k not in CATALOG]
    if unknown:
        raise Fail(f"unknown agent(s) {', '.join(unknown)}; drover knows {', '.join(CATALOG)} "
                   "(others: add them under \"agents\" in the config)")
    builder = a.builder or (ask("Default builder", chosen[0]) if interactive else chosen[0])
    reviewers = a.reviewers or (ask("Default reviewers", " ".join(pick_reviewers(chosen, builder))).split()
                                if interactive else pick_reviewers(chosen, builder))
    for k in [builder, *reviewers]:
        if k not in chosen:
            raise Fail(f"{k!r} is not one of the agents taking part: {', '.join(chosen)}")
    path = config_home() / "config.json"
    cfg = json.loads(path.read_text()) if path.exists() else {}
    cfg.update(use=chosen, builder=builder, reviewers=reviewers)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    multi = [k for k in chosen if not CATALOG.get(k, {}).get("vendor") and not cfg.get("agents", {}).get(k, {}).get("vendor")]
    out({"agents": found, "use": chosen, "builder": builder, "reviewers": reviewers, "config": str(path),
         "note": (f"{', '.join(multi)} run models of many vendors: give them a model (agent:model) so the "
                  "reviewer rule knows the maker, or set \"vendor\" for them in the config") if multi else None,
         "next": "drover models --refresh"})

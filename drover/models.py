"""Models: what each agent can run (asked of its own CLI), what each model is for (web research by
an agent, or your config), and turning a spec `agent[:model][@effort]` into a command line.

The catalog lives in ~/.config/drover/models.json, written only by drover:
  agents    per agent, what its CLI listed at the last --refresh
  research  per "agent:model", what a researching agent found, each fact with its sources
Your config.json wins over both: an agent's "models" there can add models or set "use"/"vendor".
"""
from __future__ import annotations

import datetime
import fnmatch
import json
import re
import subprocess
import time
from pathlib import Path

from .core import Fail, config_home, end_terminal, launch, out, render, wait_terminal

SPEC_RE = re.compile(r"^([^:@\s]+)(?::([^@\s]+))?(?:@([a-z]+))?$")
CLAUDE_ALIASES = ["fable", "opus", "sonnet", "haiku"]
RESEARCH_MAX_AGE_DAYS = 90
TIERS = {"strong", "balanced", "fast"}
COSTS = {"low", "medium", "high"}
# A model's maker from its name: the reviewer rule needs it when one CLI (pi) runs many families.
NAME_VENDORS = [("claude", "anthropic"), ("fable", "anthropic"), ("opus", "anthropic"), ("sonnet", "anthropic"),
                ("haiku", "anthropic"), ("gpt", "openai"), ("codex", "openai"), ("gemini", "google"),
                ("gemma", "google"), ("kimi", "moonshot"), ("glm", "zhipu"), ("deepseek", "deepseek"),
                ("qwen", "alibaba"), ("minimax", "minimax"), ("mimo", "xiaomi"), ("step-", "stepfun"),
                ("grok", "xai"), ("doubao", "bytedance"), ("llama", "meta"), ("mistral", "mistral")]


def today() -> str:
    return datetime.date.today().isoformat()


def catalog_path() -> Path:
    return config_home() / "models.json"


def load_catalog() -> dict:
    try:
        cat = json.loads(catalog_path().read_text())
    except FileNotFoundError:
        cat = {}
    except json.JSONDecodeError as e:
        raise Fail(f"{catalog_path()}: {e}; delete it and run `drover models --refresh`")
    cat.setdefault("agents", {})
    cat.setdefault("research", {})
    return cat


def save_catalog(cat: dict) -> None:
    p = catalog_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cat, ensure_ascii=False, indent=1))
    tmp.replace(p)


# ---- listing: each CLI's own word on what it can run ----

def run_cli(argv: list[str]) -> str:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fail(f"{' '.join(argv)}: {e}")
    if r.returncode != 0:
        raise Fail(f"{' '.join(argv)}: exit {r.returncode}: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def levels(help_text: str, flag: str) -> list[str]:
    """The levels a --help lists for a flag: `--effort <level> ... (low, medium, high)`."""
    m = re.search(re.escape(flag) + r"\s+<level>[^(:]*[(:]\s*([a-z]+(?:,\s*[a-z]+)+)", help_text)
    return [x.strip() for x in m.group(1).split(",")] if m else []


def list_claude(exe: str) -> dict:
    efforts = levels(run_cli([exe, "--help"]), "--effort")
    return {name: {"efforts": efforts} for name in CLAUDE_ALIASES}


def list_codex(exe: str) -> dict:
    data = json.loads(run_cli([exe, "debug", "models"]))
    models = {}
    for m in (data.get("models", []) if isinstance(data, dict) else data):
        if m.get("visibility") != "list" or not m.get("slug"):
            continue
        models[m["slug"]] = {
            "efforts": [e.get("effort") if isinstance(e, dict) else e for e in m.get("supported_reasoning_levels") or []],
            "default_effort": m.get("default_reasoning_level"), "about": m.get("description"),
            "rank": m.get("priority")}
    return models


def list_pi(exe: str) -> dict:
    thinking = levels(run_cli([exe, "--help"]), "--thinking")
    models = {}
    for line in run_cli([exe, "--list-models"]).splitlines()[1:]:
        cols = line.split()
        if len(cols) < 5:
            continue
        provider, model, context, _, can_think = cols[:5]
        models[f"{provider}/{model}"] = {"efforts": thinking if can_think == "yes" else ["off"], "context": context}
    return models


def list_omp(exe: str) -> dict:
    data = json.loads(run_cli([exe, "models", "ls", "--json"]))
    return {m["selector"]: {"efforts": m.get("thinking") or ["off"], "context": m.get("contextWindow")}
            for m in data.get("models", []) if m.get("selector") and m.get("kind", "chat") == "chat"}


def list_gemini(exe: str) -> dict:
    # "name (Display)" at the start of a line, its details indented below
    return {line.split()[0]: {} for line in run_cli([exe, "--list-models"]).splitlines()
            if line and not line[0].isspace() and not line.endswith(":")}


def list_opencode(exe: str) -> dict:
    return {line.strip(): {} for line in run_cli([exe, "models"]).splitlines() if "/" in line}


def list_letta(exe: str) -> dict:
    # reasoning levels are set inside letta (letta model set --reasoning), not per launch
    return {m["handle"]: {"context": m.get("context_window_limit")}
            for m in json.loads(run_cli([exe, "model", "list"])) if m.get("handle")}


LISTERS = {"claude": list_claude, "codex": list_codex, "pi": list_pi, "omp": list_omp, "gemini": list_gemini,
           "opencode": list_opencode, "letta": list_letta}


def cmd_refresh(cfg: dict, keys: list[str]) -> dict:
    cat = load_catalog()
    report = {}
    for key in keys:
        exe = cfg["agents"][key]["argv"][0]
        lister = LISTERS.get(cfg["agents"][key].get("list") or Path(exe).name)
        if not lister:
            report[key] = {"skipped": f"drover can't list {Path(exe).name}'s models; add them under \"models\""}
            continue
        try:
            models = lister(exe)
        except (Fail, ValueError) as e:  # keep what the last refresh found
            cat["agents"].setdefault(key, {})["error"] = str(e)
            report[key] = {"error": str(e)}
            continue
        cat["agents"][key] = {"refreshed": today(), "models": models}
        report[key] = {"models": len(models)}
    save_catalog(cat)
    return report


# ---- the menu: catalog + research + your config ----

def short_name(model: str) -> str:
    """The model's own name, without the provider path (which can name a private proxy)."""
    return model.rsplit("/", 1)[-1]


def name_vendor(model: str) -> str | None:
    low = short_name(model).lower()
    return next((v for k, v in NAME_VENDORS if k in low), None)


def agent_menu(cfg: dict, key: str, cat: dict) -> dict:
    a = cfg["agents"][key]
    listed = cat["agents"].get(key, {})
    mine = a.get("models") or {}
    names = list(listed.get("models", {})) + [m for m in mine if m not in listed.get("models", {})]
    if a.get("only"):
        names = [m for m in names if m in mine or any(fnmatch.fnmatch(m, g) for g in a["only"])]
    models = {}
    for m in names:
        cli, res, own = listed.get("models", {}).get(m, {}), cat["research"].get(f"{key}:{m}", {}), mine.get(m, {})
        entry = {"vendor": own.get("vendor") or name_vendor(m) or res.get("vendor") or a["vendor"],
                 "efforts": own.get("efforts") or cli.get("efforts") or a.get("efforts") or []}
        for field in ("default_effort", "context", "rank"):
            if cli.get(field) is not None:
                entry[field] = cli[field]
        use = own.get("use") or res.get("use") or cli.get("about")
        if use:
            entry["use"] = use
        for field in ("tier", "cost"):
            if own.get(field) or res.get(field):
                entry[field] = own.get(field) or res.get(field)
        if res:
            entry["researched"] = res.get("date")
        models[m] = entry
    return {"vendor": a["vendor"], "model_option": bool(a.get("model")), "effort_option": bool(a.get("effort")),
            "efforts": a.get("efforts") or [], "refreshed": listed.get("refreshed"), "error": listed.get("error"),
            "models": models}


def menu(cfg: dict, keys: list[str] | None = None) -> dict:
    cat = load_catalog()
    return {k: agent_menu(cfg, k, cat) for k in (keys or cfg["agents"])}


def fill(template: list[str], **values: str) -> list[str]:
    res = []
    for x in template:
        for k, v in values.items():
            x = x.replace("{" + k + "}", v)
        res.append(x)
    return res


def resolve(cfg: dict, spec: str) -> dict:
    """`agent[:model][@effort]` → the agent's argv, and the vendor the reviewer rule uses."""
    m = SPEC_RE.match(spec or "")
    if not m:
        raise Fail(f"bad agent {spec!r}: agent[:model][@effort], e.g. claude:opus@high")
    key, model, effort = m.groups()
    if key not in cfg["agents"]:
        raise Fail(f"unknown agent {key!r}; known: {', '.join(cfg['agents'])}")
    a = cfg["agents"][key]
    argv, vendor, efforts = list(a["argv"]), a["vendor"], []
    if model or effort:
        info = agent_menu(cfg, key, load_catalog())
        efforts = info["efforts"]
    if model:
        if not a.get("model"):
            raise Fail(f"agent {key!r} has no \"model\" template in the config, so it can't be given a model")
        if model not in info["models"]:
            some = ", ".join(list(info["models"])[:8]) or "none listed yet: run `drover models --refresh`"
            raise Fail(f"{key} has no model {model!r} ({some}); see `drover models {key}`")
        argv += fill(a["model"], model=model)
        vendor, efforts = info["models"][model]["vendor"], info["models"][model]["efforts"]
    if effort:
        if not a.get("effort"):
            raise Fail(f"agent {key!r} has no \"effort\" template in the config")
        if efforts and effort not in efforts:
            raise Fail(f"{spec}: effort must be one of {', '.join(efforts)}")
        argv += fill(a["effort"], effort=effort)
    return {"spec": spec, "agent": key, "model": model, "effort": effort, "vendor": vendor, "argv": argv,
            "task": a.get("task")}


def vendor_of(cfg: dict, spec: str) -> str | None:
    try:
        return resolve(cfg, spec)["vendor"]
    except Fail:
        return None


# ---- research: a web-searching agent says what each model is for, with sources ----

def stale(res: dict | None) -> bool:
    if not res or not res.get("date"):
        return True
    age = datetime.date.today() - datetime.date.fromisoformat(res["date"])
    return age.days > RESEARCH_MAX_AGE_DAYS


def validate_research(data, asked: dict, by: str) -> tuple[dict, list]:
    kept, dropped = {}, []
    entries = data.get("models") if isinstance(data, dict) else None
    for key, e in (entries or {}).items():
        why = None
        sources = [s for s in (e.get("sources") or []) if isinstance(s, str)
                   and s.startswith(("https://", "http://"))] if isinstance(e, dict) else []
        if key not in asked:
            why = "not one of the models asked about"
        elif not sources:
            why = "no source link"
        elif not isinstance(e.get("use"), str) or not e["use"].strip():
            why = "no use"
        if why:
            dropped.append({"model": key, "why": why})
            continue
        entry = {"use": e["use"].strip()[:300], "sources": sources[:5], "date": today(), "by": by}
        if isinstance(e.get("vendor"), str) and e["vendor"].strip():
            entry["vendor"] = e["vendor"].strip().lower()
        for field, allowed in (("tier", TIERS), ("cost", COSTS)):
            if e.get(field) in allowed:
                entry[field] = e[field]
        kept[key] = entry
    return kept, dropped


def default_researcher(cfg: dict) -> str:
    for key, a in cfg["agents"].items():
        if "search" in a:
            return key
    raise Fail("no agent has a \"search\" entry in the config: name one with --agent")


def cmd_research(cfg: dict, keys: list[str], spec: str | None, timeout: int) -> None:
    rdir = config_home() / "research"
    rdir.mkdir(parents=True, exist_ok=True)
    pending = rdir / "pending.json"
    if pending.exists():  # an earlier run is still out (a dialog, a timeout): carry on with it
        job = json.loads(pending.read_text())
    else:
        cat = load_catalog()
        asked = {f"{k}:{m}": info for k in keys for m, info in agent_menu(cfg, k, cat)["models"].items()
                 if stale(cat["research"].get(f"{k}:{m}"))}
        if not asked:
            out({"researched": 0, "note": f"every listed model has research younger than {RESEARCH_MAX_AGE_DAYS} "
                                          "days (or none is listed: run `drover models --refresh`)"})
        r = resolve(cfg, spec or default_researcher(cfg))
        result = rdir / "research.json"
        result.unlink(missing_ok=True)
        lines = "\n".join(f"- {k}: search for \"{short_name(k.split(':', 1)[1])}\""
                          + (f" (its CLI says: {i['use']})" if i.get("use") else "") for k, i in asked.items())
        prompt = render("research.md", models=lines, result=result, today=today(),
                        example=json.dumps({"models": {next(iter(asked)): {
                            "vendor": "...", "tier": "strong|balanced|fast", "cost": "low|medium|high",
                            "use": "...", "sources": ["https://..."]}}}, ensure_ascii=False))
        argv = r["argv"] + list(cfg["agents"][r["agent"]].get("search") or [])
        st = {"pending": []}
        launch(st, "drover-research", str(rdir), argv, prompt, r["task"], result)
        job = {**st["pending"][0], "result": str(result), "asked": sorted(asked), "by": r["spec"]}
        pending.write_text(json.dumps(job))
    began = time.time()
    w = wait_terminal(job, began, began + timeout)
    if not (w["state"] == "finished" or (w["done"] and w["status"] in ("done", "idle"))):
        out({"done": False, "terminal": w["terminal"], "status": w["status"], "stalled": w["stalled"],
             "next": "look with `hc read " + w["terminal"] + "`; run `drover models --research` again to carry on"}, 1)
    try:
        data = json.loads(Path(job["result"]).read_text())
    except (OSError, ValueError) as e:
        data, err = None, str(e)
    else:
        err = None
    kept, dropped = validate_research(data, set(job["asked"]), job["by"])
    cat = load_catalog()
    cat["research"].update(kept)
    save_catalog(cat)
    pending.unlink()
    end_terminal(job["terminal"])
    out({"researched": len(kept), "asked": len(job["asked"]), "dropped": dropped, "by": job["by"],
         **({"error": f"no readable result: {err}"} if err else {}), "catalog": str(catalog_path())},
        0 if kept else 1)


def cmd_models(a, cfg: dict) -> None:
    keys = a.agents or list(cfg["agents"])
    unknown = [k for k in keys if k not in cfg["agents"]]
    if unknown:
        raise Fail(f"unknown agent(s) {', '.join(unknown)}; known: {', '.join(cfg['agents'])}")
    if a.research:
        if a.refresh:
            cmd_refresh(cfg, keys)
        cmd_research(cfg, keys, a.agent, a.timeout)
    if a.refresh:
        out({"refreshed": cmd_refresh(cfg, keys), "catalog": str(catalog_path()),
             "next": "drover models --research  (what each model is for, from the web)"})
    out({"agents": compact(menu(cfg, keys)), "spec": "agent[:model][@effort], e.g. claude:opus@high"})


def compact(m: dict) -> dict:
    """The menu as the coordinator reads it: one short line of facts per model."""
    res = {}
    for key, a in m.items():
        models = {}
        for name, e in a["models"].items():
            models[name] = {k: ("|".join(v) if isinstance(v, list) else v) for k, v in e.items() if v not in (None, [])}
        res[key] = {k: v for k, v in {**a, "efforts": "|".join(a["efforts"]), "models": models}.items()
                    if v not in (None, "", False) or k == "models"}
    return res

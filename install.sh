#!/bin/sh
# Links drover onto PATH and the /drover skill into Claude Code. Re-run after moving the repo.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
bin="${HC_ROUTE_BIN_DIR:-$HOME/.local/bin}"
skills="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
mkdir -p "$bin" "$skills"
ln -sfn "$here/bin/drover" "$bin/drover"
ln -sfn "$here/skill/drover" "$skills/drover"
echo "drover -> $bin/drover"
echo "/drover skill -> $skills/drover"
command -v hc >/dev/null || echo "note: hc (herdr-core) is not on PATH"
case ":$PATH:" in *":$bin:"*) ;; *) echo "note: add $bin to PATH" ;; esac

# What each agent can run, from its own CLI (fast, offline). Research needs an agent and the web: ask.
if "$here/bin/drover" models --refresh >/dev/null 2>&1; then
  echo "models listed: drover models"
  if [ -t 0 ] && [ -t 1 ]; then
    printf "Look up what each model is for on the web now? It runs an agent for a few minutes. [y/N] "
    read -r answer || answer=""
    case "$answer" in
      [yY]*) "$here/bin/drover" models --research || echo "not finished: run drover models --research again" ;;
      *) echo "later: drover models --research" ;;
    esac
  fi
else
  echo "note: drover models --refresh failed; run it to see why"
fi

#!/bin/sh
# Links drover onto PATH and the /drover skill where agents look for skills:
#   ~/.agents/skills  the shared folder (Codex, pi, Cursor, Gemini CLI, ... read it)
#   ~/.claude/skills  Claude Code's own
# Re-run after moving the repo. DROVER_SKILL_DIRS (space-separated) replaces the list.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
bin="${DROVER_BIN_DIR:-$HOME/.local/bin}"
dirs="${DROVER_SKILL_DIRS:-$HOME/.agents/skills ${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills}"
mkdir -p "$bin"
ln -sfn "$here/bin/drover" "$bin/drover"
echo "drover -> $bin/drover"
for d in $dirs; do
  if [ -e "$d/drover" ] && [ ! -L "$d/drover" ]; then  # someone's own copy: leave it
    echo "skipped $d/drover: it is a folder, not drover's link; remove it to link this one"
    continue
  fi
  mkdir -p "$d"
  ln -sfn "$here/skills/drover" "$d/drover"
  echo "/drover skill -> $d/drover"
done
command -v hc >/dev/null || echo "note: hc (herdr-core) is not on PATH"
case ":$PATH:" in *":$bin:"*) ;; *) echo "note: add $bin to PATH" ;; esac

# Which coding agents take part: drover finds the installed ones and you choose (drover setup).
if [ -t 0 ] && [ -t 1 ]; then
  "$here/bin/drover" setup --probe >/dev/null || echo "note: run drover setup to choose the agents"
fi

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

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

#!/bin/sh
# Release the version in drover/__init__.py: check, tag v<version>, push the tag, publish a GitHub
# release whose notes are that version's CHANGELOG.md section. Needs gh, logged in.
#   1. bump __version__ and add its "## <version> — <date>" section to CHANGELOG.md; commit; push
#   2. scripts/release.sh            (scripts/release.sh --dry-run: the checks and the notes only)
set -eu
cd "$(dirname "$0")/.."

v=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' drover/__init__.py)
[ -n "$v" ] || { echo "no __version__ in drover/__init__.py" >&2; exit 1; }
tag="v$v"

notes=$(awk -v v="$v" '$0 ~ "^## " v " " {on=1; next} /^## / {on=0} on' CHANGELOG.md)
[ -n "$(printf %s "$notes" | tr -d '[:space:]')" ] || { echo "CHANGELOG.md has no section for $v" >&2; exit 1; }

[ "$(git branch --show-current)" = main ] || { echo "release from main" >&2; exit 1; }
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "uncommitted changes" >&2; exit 1; }
git fetch -q origin main
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || { echo "main is not the same as origin/main: push or pull first" >&2; exit 1; }
if git rev-parse -q --verify "refs/tags/$tag" >/dev/null || git ls-remote --exit-code --tags origin "$tag" >/dev/null; then
  echo "$tag exists already: bump __version__" >&2; exit 1
fi

(cd tests && python3 -m unittest -q)

if [ "${1:-}" = --dry-run ]; then
  printf 'would release %s at %s with notes:\n%s\n' "$tag" "$(git rev-parse --short HEAD)" "$notes"
  exit 0
fi
git tag -a "$tag" -m "drover $v"
git push origin "$tag"
printf %s "$notes" | gh release create "$tag" --title "drover $v" --notes-file - --verify-tag

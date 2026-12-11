#!/bin/sh
# Release the version in drover/__init__.py: check, tag v<version>, push the tag, publish a GitHub
# release whose notes are that version's CHANGELOG.md section. Needs gh, logged in.
#   1. bump __version__ and add its "## <version> — <date>" section to CHANGELOG.md; commit; push
#   2. wait for the ci workflow to pass on that commit
#   3. scripts/release.sh            (scripts/release.sh --dry-run: the checks and the notes only)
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
sha=$(git rev-parse HEAD)  # the commit checked, tested against CI and tagged: never HEAD again
[ "$sha" = "$(git rev-parse origin/main)" ] || { echo "main is not the same as origin/main: push or pull first" >&2; exit 1; }
if git rev-parse -q --verify "refs/tags/$tag" >/dev/null || git ls-remote --exit-code --tags origin "$tag" >/dev/null; then
  echo "$tag exists already: bump __version__" >&2; exit 1
fi

# DROVER_RELEASE_SKIP_TESTS=1 is for tests/test_release.py, and only in a dry run: a release always runs them.
if [ "${DROVER_RELEASE_SKIP_TESTS:-}" != 1 ] || [ "${1:-}" != --dry-run ]; then (cd tests && python3 -m unittest -q); fi

# The exact commit must have passed CI (.github/workflows/ci.yml), not just the tests on this machine.
# Ask for a success itself: gh lists only the newest 20 runs, which may all be other runs of this commit.
passed=$(gh run list --workflow ci.yml --commit "$sha" --status success --json status,conclusion)
if python3 -c 'import json, sys; sys.exit(not json.loads(sys.argv[1]))' "$passed"; then
  echo "ci passed on $sha"
else
  runs=$(gh run list --workflow ci.yml --commit "$sha" --json status,conclusion)  # to say why not
  python3 - "$sha" "$runs" <<'PY' || exit 1
import json, sys
sha, runs = sys.argv[1], json.loads(sys.argv[2])
if any(r["status"] == "completed" and r["conclusion"] == "success" for r in runs):  # it finished meanwhile
    print(f"ci passed on {sha}")
    sys.exit(0)
if not runs:
    why = "ci has no run on this commit: push it and wait for ci"
elif any(r["status"] != "completed" for r in runs):
    why = "ci is still in progress on this commit: wait for it"
else:
    why = "ci did not pass on this commit: " + ", ".join(sorted({r["conclusion"] or "none" for r in runs}))
print(f"{why} ({sha})", file=sys.stderr)
sys.exit(1)
PY
fi

if [ "${1:-}" = --dry-run ]; then
  printf 'would release %s at %s with notes:\n%s\n' "$tag" "$sha" "$notes"
  exit 0
fi
git tag -a "$tag" -m "drover $v" "$sha"
git push origin "$tag"
printf %s "$notes" | gh release create "$tag" --title "drover $v" --notes-file - --verify-tag

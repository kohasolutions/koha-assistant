#!/usr/bin/env bash
# Publishes a release: refuses unless the live test of exactly this source passed and CI is green. The tag starts
# .github/workflows/release.yml, which publishes to PyPI. A version on PyPI can never be replaced.
#   bash tools/release.sh 1.0.0 --check    only say whether it could be published
#   bash tools/release.sh 1.0.0            check everything, then publish
set -euo pipefail
cd "$(dirname "$0")/.."
V=${1:?usage: tools/release.sh <version> [--check]}
TAG="v$V"
stop() { echo "Not released: $*"; exit 1; }
[ -z "$(git status --porcelain)" ] || stop "commit everything first."
grep -q "^__version__ = \"$V\"\$" src/koha_assistant/__init__.py || stop "src/koha_assistant/__init__.py says a different version."
grep -q "^## \[$V\]" CHANGELOG.md || stop "CHANGELOG.md has no '## [$V]' entry."
[ -f test-run.txt ] || stop "no test-run.txt: run tests/live/run.py."
[[ $(tail -n 1 test-run.txt) == *" 0 failed" ]] || stop "test-run.txt does not show a passing run."
sha=$(find src -type f ! -name '*.pyc' | LC_ALL=C sort | xargs cat | sha256sum | cut -c1-64)
grep -q "source sha256 $sha\$" test-run.txt || stop "the source changed after the live test: run it again."
git fetch -q origin main
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || stop "push main first."
[ "$(gh run list -c "$(git rev-parse HEAD)" -w ci.yml -L 1 --json conclusion --jq '.[0].conclusion')" = success ] || stop "CI has not passed on this commit."
[ "${2:-}" != --check ] || { echo "Ready to release $TAG"; exit 0; }
cp test-run.txt "dist/test-run-$TAG.txt"
notes=$(awk -v v="## [$V]" 'index($0, v) == 1 { on = 1; next } /^## / && on { exit } on' CHANGELOG.md)
git tag -a "$TAG" -m "koha-assistant $V"
git push origin "$TAG"
gh release create "$TAG" "dist/test-run-$TAG.txt" --title "koha-assistant $V" --notes "$notes"
echo "Tagged $TAG. PyPI follows: gh run watch"

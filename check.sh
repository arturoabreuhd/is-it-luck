#!/usr/bin/env bash
# Everything a reviewer would check, in one command. Fails on the first problem.
#   bash check.sh
# 1. the test suite (claims on generated inputs included)
# 2. the generated parts of README.md and ATTACKS.md match tools/render_docs.py
# 3. the examples regenerate byte for byte
# 4. a clean clone of the last commit installs in a new virtual environment with the README's
#    commands, copied from the README itself, and its test suite passes there
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"

run_pytest() {
  if "$PY" -c "import pytest" 2>/dev/null; then "$PY" -m pytest -q tests "$@"
  else uv run --no-project --python "$PY" --with pytest python -m pytest -q tests "$@"; fi
}

echo "== 1. tests"; run_pytest
echo "== 2. generated docs"; "$PY" tools/render_docs.py --check
echo "== 3. examples"; "$PY" examples/make_examples.py
git diff --exit-code -- examples/ >/dev/null || { echo "examples changed when regenerated"; exit 1; }

echo "== 4. install from a clean clone, with the README's commands"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
git clone -q . "$TMP/clone"
cmds="$(awk '/<!-- install:start -->/{f=1;next} /<!-- install:end -->/{f=0} f && !/^```/' README.md)"
[ -n "$cmds" ] || { echo "no install block in README.md"; exit 1; }
( cd "$TMP/clone" && export PATH="$(dirname "$(command -v "$PY")"):$PATH" && eval "$cmds" > "$TMP/run.txt" \
  && grep -q "^VERDICT: " "$TMP/run.txt" && python3 -m pytest -q tests >/dev/null \
  && is-it-luck --version )
echo "check.sh: PASS"

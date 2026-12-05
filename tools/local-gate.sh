#!/usr/bin/env bash
# The local gate: lint and the tests a push's change can reach, before every
# push. It is how macOS is verified (Decision 18, 2026-10-15, amended by
# Decision 24): CI runs on Linux, and this runs the reached tests on the
# maintainer's Mac.
# Installed as the pre-push hook by tools/install-local-gate.sh.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
# A git hook exports the repository's git variables; the suite's throwaway
# repositories must not inherit them.
# shellcheck disable=SC2046
unset $(git rev-parse --local-env-vars)
# This tree's code, not an installed copy of the package.
export PYTHONPATH=src

# Through python3: a git hook's PATH need not include where ruff's script lives.
python3 -m ruff check src tests tools
# A push runs only the tests its change can reach; the full suite, and the
# coverage floor over it, run in CI and on its weekly schedule.
# tools/affected_tests.py says how a test is reached, from the commits since
# the branch left the base as well as uncommitted edits. A change to this gate
# or the selector reaches every test.
base=${MA_GATE_BASE:-origin/main}
affected=$(python3 tools/affected_tests.py --base "$base")
if [ -n "$affected" ]; then
  echo "local gate: $(echo "$affected" | wc -l | tr -d ' ') test file(s) reached by the change"
  # shellcheck disable=SC2046
  python3 -m pytest -n auto -q $(python3 tools/affected_tests.py --base "$base")
else
  echo "local gate: the change reaches no tests"
fi

#!/usr/bin/env bash
# The macOS pre-push gate runs lint and the nearest tests (Decision 25).
# CI runs the full suite and checks the coverage floor on every pull request.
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
base=${MA_GATE_BASE:-origin/main}
workers=${MA_GATE_WORKERS:-4}

run_affected() {
  local path
  local -a affected=()
  while IFS= read -r path; do
    affected+=("$path")
  done
  if [ "${#affected[@]}" -eq 0 ]; then
    echo "local gate: the change reaches no tests"
    return
  fi
  echo "local gate: ${#affected[@]} test file(s) reached by the change"
  "$@" "${affected[@]}"
}

python3 tools/affected_tests.py --base "$base" | \
  run_affected python3 -m pytest -n "$workers" -q

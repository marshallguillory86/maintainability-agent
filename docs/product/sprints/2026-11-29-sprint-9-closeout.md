# Sprint 9 closeout, maintainability-agent

Version 0.1.0 · 2026-11-29 · Owner: the product owner · Author: Claude (docs-only roll call, sent by Forge) · Status: closeout, acceptance owed

Sprint 9 ran Mon 2026-11-23 to Sun 2026-11-29.

## Did this repository have a Sprint 9 plan?

**No.** Nothing on `origin/main` (`090f29e`) names Sprint 9: a search of the whole tree for "Sprint 9" and "sprint-9" finds no match, and the repository has no sprint folder, no sprint goal and no key results for the week. The roadmap ([roadmap](../../roadmap.md)) says of what comes next: "Nothing is scheduled next; the maintainer chooses it." Because there was no plan, **no key result is scored and no objective average exists**. Reporting a score here would be inventing a measurement.

## What was finished to done, 2026-11-23 to 2026-11-29

Everything merged in the window, from `gh pr list --state merged --search "merged:>=2026-11-23"` and `git log origin/main --since=2026-11-23`. Both return one change.

| Change | Planned or added | Proof | Acceptance |
| --- | --- | --- | --- |
| **D238: Swift test files are read as tests** (`FooTests.swift`, and `.swift` files in an Xcode `FooTests/` target). An iOS app with 138 test files scored 0.0 on test presence and was held at grade C. | Added (no plan existed). Found by auditing an iOS app. | PR #328, merged 2026-11-25 as `090f29e`. Every check on the PR passed, including "Verify (lint, deps, tests, coverage)", "Falsifiers fail without their fix", the self-audit, and CodeQL. Closing test `tests/test_swift_test_conventions.py` (the register records seven of sixteen cases failing with the rule removed). Entry D238 in [the defect register](../../defect-register-chat-surface.md) is marked Closed. | **Done, acceptance owed.** No acceptance by the product owner is recorded in the repository. |

Count: **1 item done, 0 accepted, 1 acceptance owed.**

Two facts that bound the claim:

- D238 is **not released**. It sits under "Unreleased" in `CHANGELOG.md`; the last tag is still `v5.1.3` (2026-11-01), and no tag or GitHub release was cut in the window. The change says it is "meant to ship with the next recalibration (no version bump here)".
- It moves Swift readings, so some repositories in the calibration corpus will read differently until the corpus is re-measured.

## What missed, and why

No plan, so nothing missed against one. Two things stood still in the window and are recorded so Sprint 10 can pick them up:

1. **The weekly analyzer-pool drift check has been red since 2026-11-02** (issue #327, open 27 days at 2026-11-29). The pins in `constraints/analyzers.txt` no longer match what an unpinned install resolves (complexipy, flake8, fortitude-lint, mypy, platformdirs, pyflakes, ruff differ). The issue says to run the resolve-constraints job, review, and merge. Nobody did in the window. Reason: not recorded; the repository holds no plan that scheduled it.
2. **D238 is waiting on a recalibration** that is not scheduled.

The week also holds one merge in 29 days (the previous commit on `main` is 2026-10-31). That is a fact about the week, not a defect.

## Open defects at close

The defect register records "Every entry is closed" (last entry D238). The one open item is the drift issue #327 above, which is a maintenance issue raised by the weekly job, not a register entry.

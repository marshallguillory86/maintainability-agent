# Sprint 10 plan, maintainability-agent

Version 0.2.1 · 2026-11-29 · Owner: the product owner · Author: Claude (docs-only roll call, sent by Forge) · Status: **DORMANT for Sprint 10.** The product owner ruled on 2026-11-29: "MA, SCA, maker ERP repo will remain dormant for sprint 10." Nothing below is scheduled. It is kept as the proposal for whenever the repository is woken.

Changelog: 0.2.1 cites the measured basis of each estimate (2026-12-06). 0.2.0 marked dormant for Sprint 10, the product owner's ruling of 2026-11-29. 0.1.0 proposed.

Sprint 10 runs Mon 2026-11-30 to Sun 2026-12-06. Nothing here is started until the product owner approves it. Estimates are the author's, in focused working hours, and are guesses where marked; the measured basis was added on 2026-12-06 when the plan was committed. The closeout this follows is [Sprint 9 closeout](2026-11-29-sprint-9-closeout.md). Product intent is [product-intent.md](../../product-intent.md); the roadmap is [roadmap.md](../../roadmap.md) and is not edited by this plan.

## Sprint goal 1: the finished work is released and the pool is current

Why this goal: the roadmap schedules nothing, so the plan proposes the one thing the records already ask for. Merged work (D238) sits unreleased, and the weekly check has said for 27 days that the analyzer pool drifted. Both are maintenance of a finished tool, which the roadmap names as "the rest of next". This is a proposal; the product owner's intent for the goal is not recorded.

### Key results

| KR | Measure | Baseline (2026-11-29) | Target | Source |
| --- | --- | --- | --- | --- |
| KR1 | Open analyzer-pool drift issues | 1 open (#327, since 2026-11-02) | 0 open, pins refreshed on `main`, weekly job green | `gh issue list --state open`; the weekly drift run |
| KR2 | D238 released | 0 releases containing D238; `CHANGELOG.md` lists it under "Unreleased"; last tag `v5.1.3` | a tag whose changelog section names D238, published | `git tag`, `gh release list`, `CHANGELOG.md` |
| KR3 | Operator install matches the tag (the release plan's last step) | not measured | `python3 -m maintainability_audit --version` and `importlib.metadata.version("maintainability-agent")` both print the new tag | those two commands, output pasted |

Each is scored 0.0 to 1.0 by progress from baseline to target, with the basis stated; the objective is their average.

## Items

### Open defects first

| Item | Estimate | Measured basis | Note |
| --- | --- | --- | --- |
| #327 Re-pin the analyzer pool: run resolve-constraints, review the diff (seven pins moved), local gate, PR, merge. | 2 h | [no measured history: defect in maintainability-agent, n=0] | Roadmap order is re-pin, then recalibrate. A pin change can move readings, so the review includes the suite and the calibration drift checks. |

The register has no open entries.

### Carry-overs

| Item | Estimate | Measured basis | Note |
| --- | --- | --- | --- |
| D238 acceptance by the product owner. | 0.5 h of the product owner's time | [no measured history: acceptance in maintainability-agent, n=0] | Done in Sprint 9, acceptance owed. |
| Release D238, with the install check in KR3. | 2 h | [measured: release in maintainability-agent, n=8, median 306.5 min, p80 792 min, p95 7422 min] | Depends on the first question below: alone, or with a recalibration. |

### Roadmap next items

The roadmap says "Nothing is scheduled next; the maintainer chooses it." These are the only candidates it names, none proposed for this sprint without the product owner's choice:

- A recalibration that carries D238's Swift movement (the register says D238 "rides the next recalibration"). Estimate: unsized. The calibration run's duration is not recorded in the documents read; size it before committing.
- Decision 17's open decision: whether findings read from the developer's own pipeline should score.
- Scala and PowerShell parsing, paused by the maintainer on 2026-10-01 and not scheduled.

## Open questions for the product owner

1. Should D238 ship on its own now as a patch or minor release, or wait for a recalibration? The changelog says it "is meant to ship with the next recalibration", but nothing schedules one. The cost of waiting is that D238 stays unreleased and the pool drift stays unresolved; the cost of shipping alone is that Swift corpus readings go unrecomputed until the later recalibration.
2. Is a recalibration wanted in Sprint 10 (after the re-pin)? If yes it becomes its own goal and KR; it is left out here because it is large and unsized.
3. Is the sprint goal above the one you want? The documents do not record your intent for it.
4. Was a plan owed for this repository in Sprint 9? None existed; this plan assumes none was owed.

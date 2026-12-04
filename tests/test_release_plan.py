"""D62: the release plan's table is measured, not remembered.

Its own header warns that a previous version "survived fifty-five
commits past the point it stopped being true". It then did it again —
0.7.0 recorded as the last tag while v0.9.1 was shipped, 14,122 lines
against 20,071, 1,097 tests against 1,560.

Split out of `test_written_record` when that file crossed this
project's 500-line gate, which it did because of this test.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from maintainability_audit.config import VERSION

ROOT = Path(__file__).resolve().parents[1]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _assert_last_tag(plan: str) -> None:
    tags = subprocess.run(
        ["git", "-C", str(ROOT), "tag", "--sort=-v:refname"],
        capture_output=True, text=True, check=False,
    ).stdout.split()
    if not tags:
        return
    # Either the newest tag, or the version this tree is about to be
    # tagged as. Both are accepted because demanding only the first
    # made a clean release impossible: on the release PR the row must
    # already name the tag (the tag is cut from the commit that
    # carries it), and until that tag exists the newest one is the
    # previous release — so the PR fails; name the old tag instead
    # and the tag build fails, because by then the row is stale. The
    # v1.1.0 release deadlocked on exactly that, in both directions.
    #
    # The staleness this guards against is unaffected. `VERSION` is
    # bumped deliberately, in the same commit as the row, so a plan
    # that has drifted fifty-five commits behind matches neither the
    # newest tag nor the shipped version and still fails here.
    allowed = {tags[0], f"v{VERSION}"}
    assert any(f"| Last tagged version | {name} |" in plan for name in allowed), (
        f"the release plan names neither {tags[0]} (the newest tag) nor "
        f"v{VERSION} (the version this tree would ship) as the last tag"
    )


def _assert_measured_rows(plan: str) -> None:
    modules = sorted((ROOT / "src").rglob("*.py"))
    assert modules, "no source modules found; the counts below mean nothing"
    lines = sum(len(path.read_text(encoding="utf-8").splitlines()) for path in modules)
    test_files = list((ROOT / "tests").glob("test_*.py"))
    assert test_files, "no test files found; the counts below mean nothing"

    for label, actual in (
        ("Production code", lines),
        ("Production code modules", len(modules)),
        ("Tests", len(test_files)),
    ):
        row = next(
            (line for line in plan.splitlines()
             if line.startswith(f"| {label.split(' modules')[0]} |")),
            None,
        )
        assert row, f"the release plan has no {label!r} row"
        numbers = [int(n.replace(",", "")) for n in re.findall(r"[\d,]+\d|\d", row)]
        assert numbers, f"the {label!r} row states no number: {row}"
        closest = min(numbers, key=lambda value: abs(value - actual))
        assert abs(closest - actual) <= actual * 0.15, (
            f"the release plan says {closest} for {label} and the tree has "
            f"{actual}; re-measure the table rather than editing this number"
        )


def test_the_release_plan_table_is_measured_not_remembered() -> None:
    """D62: the plan's own warning, enforced instead of hoped for.

    Covers existing behaviour: split below the hotspot line by a refactor;
    the assertions are the ones it had.

    Its header says a previous version of this table "survived
    fifty-five commits past the point it stopped being true". It then
    did it again — last tag 0.7.0 recorded while v0.9.1 was shipped,
    14,122 lines against 20,071, 1,097 tests against 1,560.

    The tag is checked exactly, because it changes only when someone
    tags and there is no excuse for it being wrong. The counts are
    checked within a stated tolerance: they move with every commit, and
    a test demanding exactness would be edited to pass rather than read.
    Fifteen percent is wide enough to survive ordinary work and narrow
    enough that another fifty-five commits cannot hide inside it.
    """

    plan = _read(ROOT / "docs" / "release-plan.md")

    _assert_last_tag(plan)
    _assert_measured_rows(plan)

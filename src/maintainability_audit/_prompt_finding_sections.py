"""The prompt sections that list one finding class with its caveat.

Split from `_prompt_sections` when that module crossed this project's
600-line warn level. The seam is the shape these share: each is a
bulleted list of one finding class, filtered by what the bounded prompt
withheld, followed by the one caveat that class needs before an agent
acts on it. Adding such a class lands here; `_prompt_sections` keeps the
pieces that compose the prompt around them.

This module imports nothing from `_prompt_sections`, so that module
imports these back without a cycle, and `prompts` re-exports them so no
caller changes.
"""
from __future__ import annotations

from typing import Any

from ._display_caps import complete, showing
from ._handoff import is_withheld


def _refused(withheld: set[Any] | None, finding: dict[str, Any]) -> bool:
    """Whether the bounded prompt already refused this finding (D207).

    `None` rather than an empty set is the "nobody asked" case: these
    section builders are public and called directly by tests and by
    other skins, and a caller that passes nothing gets the list it always
    got. Only `prompt_focus_sections`, which renders beside the paragraph
    that says "Do not attempt them here", passes the set.
    """
    return bool(withheld) and is_withheld(withheld, finding)


def idiom_section(report: dict[str, Any], withheld: set[Any] | None = None) -> list[str]:
    """Two libraries doing one job, with the minority usage named.

    Consolidating on the majority library is usually right, and naming
    which one is in the minority is what makes the finding actionable.
    But this is the finding most likely to be a deliberate migration
    caught mid-flight, so the instruction is to check intent first.
    """
    findings = [f for f in report.get("divergent_idioms") or []
                if not _refused(withheld, f)]
    if not findings:
        return []
    items = []
    for item in findings:
        packages = ", ".join(f"`{p['package']}` in {p['files']} file(s)" for p in item["packages"])
        minority = item["packages"][-1]
        items.append(
            f"**{item['concern']}** is served by {packages}. The least-used is "
            f"`{minority['package']}` — for example `{minority['example']}`."
        )
    lines = bulleted_section("Competing libraries for one concern:", items)
    lines.extend(
        [
            "Consolidating on the majority library is usually right, but confirm this is not a "
            "migration in progress before moving anything. If it is deliberate — a deprecated path "
            "being retired, or a genuine capability difference — say so and leave it.",
            "",
        ]
    )
    return lines


def dead_code_section(report: dict[str, Any], withheld: set[Any] | None = None) -> list[str]:
    """Debris an agent can delete outright, with the caveat that matters.

    Every entry is private and unreferenced, so deletion is usually safe.
    "Usually" is doing real work there: a name reached only through
    dynamic dispatch looks identical to a dead one from the outside, so
    the instruction is to verify before removing rather than to trust the
    finding.
    """
    findings = [f for f in complete(report, "dead_code")
                if not _refused(withheld, f)]
    if not findings:
        return []
    items = [
        f"`{item['path']}:{item['start_line']}` `{item['name']}` ({item['lines']} lines) is private "
        "and referenced nowhere in the repository"
        for item in findings[:10]
    ]
    lines = bulleted_section("Unreferenced private declarations — candidates for deletion:", items)
    lines.extend(showing(len(items), len(findings), "The rest are in the full report."))
    lines.extend(
        [
            "Confirm each one before deleting. A name reached only through dynamic dispatch — "
            "`getattr`, a string-keyed lookup table, a framework that resolves by convention — "
            "is indistinguishable from a dead one here. If a finding is reachable that way, say so "
            "and leave it.",
            "",
        ]
    )
    return lines


def near_duplicate_section(report: dict[str, Any], withheld: set[Any] | None = None) -> list[str]:
    """Name the existing helper each near-copy should collapse into.

    This is the one finding that comes with its own fix. "There is
    duplication" is not actionable; "``toAtomicAmount`` at
    ``TradeTicket.tsx:862`` already does this" is. Cross-file pairs lead,
    because those are the ones where the second copy was written by
    someone — or something — that did not know the first existed.
    """
    findings = [f for f in complete(report, "near_duplicates")
                if not _refused(withheld, f)]
    if not findings:
        return []
    ordered = sorted(findings, key=lambda item: (not item.get("cross_file"), -item["similarity"]))
    items = [
        f"`{item['path']}:{item['start_line']}` `{item['name']}` is {item['similarity']:.0%} identical to "
        f"`{item['duplicate_of']['name']}` at `{item['duplicate_of']['path']}:{item['duplicate_of']['start_line']}`"
        + (" (different file — likely written without knowing the first existed)" if item.get("cross_file") else "")
        for item in ordered[:10]
    ]
    lines = bulleted_section(
        "Near-duplicate logic — prefer reusing the existing declaration over keeping both:", items
    )
    lines.extend(showing(len(items), len(findings), "The rest are in the full report."))
    lines.extend(
        [
            "Collapse a pair only when both copies genuinely represent the same responsibility. "
            "Two functions that merely look alike today, and would need to change for different reasons "
            "tomorrow, should stay separate — say so rather than merging them.",
            "",
        ]
    )
    return lines


def bulleted_section(title: str, items: list[str]) -> list[str]:
    if not items:
        return []
    return [title, "", *[f"- {item}" for item in items], ""]

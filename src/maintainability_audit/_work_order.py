"""What to fix first, what it is worth, and how to check — ADR 007 §3.

Risk x effort orders the work. Deltas are rubric recomputations. An
item without a location, a target and a verification command is omitted.
Weightings live in `standard.md`.
"""

from __future__ import annotations

from copy import deepcopy
from enum import StrEnum
from typing import Any

from ._display_caps import complete
from ._identity import (
    declaration_identities,
    file_fingerprint,
    risk_identities,
)
from ._work_order_weights import AUDIT_VERIFICATION, CLASS_RISK_EFFORT, ClassWeight
from .scoring import score_report


class Band(StrEnum):
    """Where a finding sits in the risk/effort matrix."""

    QUICK_WIN = "quick-win"
    MAJOR_PROJECT = "major-project"
    FILL_IN = "fill-in"
    RECONSIDER = "reconsider"


# The line between "bounded work" and "a project", and between "costly to
# leave" and "cosmetic". Both are judgments, stated here and published in
# standard.md so a team that disagrees has a number to point at.
HIGH_RISK = 3
HIGH_EFFORT = 3

#: ADR 007 §3's order of the four cells, taken from `Band`'s declaration
#: order. Both sorts read it — the band sort here and `reorder_by_exposure`
#: — so no ordering can place a Fill-In above a Quick Win (D170).
BAND_ORDER = {band.value: rank for rank, band in enumerate(Band)}


def band_of(risk: int, effort: int) -> Band:
    """Which of the four cells a finding falls in."""
    costly = risk >= HIGH_RISK
    expensive = effort >= HIGH_EFFORT
    if costly:
        return Band.MAJOR_PROJECT if expensive else Band.QUICK_WIN
    return Band.RECONSIDER if expensive else Band.FILL_IN


def _score_of(report: dict[str, Any]) -> float | None:
    scored = score_report(report)
    value = scored.get("maintainability_estimate")
    return float(value) if isinstance(value, (int, float)) else None


def _delta_for(report: dict[str, Any], counter: str, amount: int) -> float:
    """How far the score moves when `amount` findings of a class are cleared.

    A real recomputation through `score_report`, the same entry point
    every consumer uses. Returns 0.0 when the score is withheld — a
    repository below the population floor has no number to move, and
    inventing one would be the defect this project exists to remove.
    """
    before = _score_of(report)
    if before is None:
        return 0.0
    amended = deepcopy(report)
    summary = amended["summary"]
    summary[counter] = max(0, int(summary.get(counter, 0)) - amount)
    # A cleared production failure clears the matching production count
    # too, or the amended summary describes a repository where the
    # production breaches outnumber the total ones.
    production = f"production_{counter}"
    if production in summary:
        summary[production] = min(int(summary[production]), int(summary[counter]))
    after = _score_of(amended)
    return round(max(0.0, (after or before) - before), 3)


def _declaration_reading(hotspot: dict[str, Any], thresholds: dict[str, int] | None) -> str:
    """What this declaration measures, each figure against the limit it is graded on (D164).

    A class is graded on length alone (`declarations.class_status`), so it
    is given its length and the class budget and nothing else: its
    complexity is the sum of its methods' branches, already counted
    against those methods, and printing it beside a function limit
    described a 2876-line class as a function with complexity 25. A
    function is graded on lines, complexity and cognitive cost, so each
    appears with its own limit. Without thresholds — a caller holding only
    the report — the figures are stated bare rather than against a
    default the repository may not use.
    """
    lines = hotspot["lines"]
    if hotspot.get("kind") == "class":
        if thresholds is None:
            return f"currently {lines} lines; a class is graded on length alone"
        limit = thresholds.get("max_class_lines", thresholds["max_function_lines"])
        return f"currently {lines} lines against the {limit}-line class limit"
    if thresholds is None:
        return f"currently {lines} lines, complexity {hotspot['complexity']}"
    parts = [
        f"{lines} lines against {thresholds['max_function_lines']}",
        f"complexity {hotspot['complexity']} against {thresholds['max_complexity']}",
    ]
    max_cognitive = thresholds.get("max_cognitive_complexity")
    if max_cognitive is not None and hotspot.get("cognitive") is not None:
        parts.append(f"cognitive {hotspot['cognitive']} against {max_cognitive}")
    return "currently " + ", ".join(parts)


def _declaration_rationale(hotspot: dict[str, Any]) -> str:
    """Why this declaration matters, without sizing the change it needs (D164).

    The class weight's rationale ends "extracting one is bounded, local
    work" — a judgment about the class of finding, published in the
    standard beside its declared effort. Printed on one item it became a
    claim about that item, and it was false for a 2876-line class. The
    band stays declared per class; the item states what it is and its own
    reading states how far past the limit it sits.
    """
    if hotspot.get("kind") == "class":
        return ("an oversized class hides its own structure, and every change "
                "to it is read against all of it")
    if float(hotspot["complexity"]) <= 10:
        return "a long function is where every future change has to be understood first"
    return ("a long, branching function is where defects concentrate and where "
            "every future change has to be understood first")


def _items_from_hotspots(
    report: dict[str, Any], thresholds: dict[str, int] | None = None
) -> list[dict[str, Any]]:
    """Declarations past a threshold, worst first."""
    weight = CLASS_RISK_EFFORT["oversized-declaration"]
    # Computed once over the whole population, because an ordinal is a
    # property of the population. Rebuilding it per item is what made
    # two `huge` methods in one file into one finding.
    identities = declaration_identities(report)
    items = []
    for hotspot in complete(report, "function_hotspots"):
        if hotspot.get("status") != "fail":
            continue
        items.append({
            "finding_class": "oversized-declaration",
            "title": f"{hotspot['name']} in {hotspot['path']}",
            "path": hotspot["path"],
            # `start_line` is the only position a hotspot carries; there
            # is no `line` key, so this read None every time and both
            # renderers, which omit a falsy location, printed the
            # declaration with none. The item field stays `line` — that
            # is the shape every finding class publishes, and a file
            # item's None is a real answer rather than a missing one.
            "line": hotspot["start_line"],
            "target": (
                f"reduce below the configured limits "
                f"({_declaration_reading(hotspot, thresholds)})"
            ),
            "severity": float(hotspot["lines"]) + 4.0 * float(hotspot["complexity"]),
            "fingerprint": identities[
                (hotspot["path"], hotspot["name"], hotspot["start_line"])
            ],
            "rationale": _declaration_rationale(hotspot),
            "weight": weight,
        })
    return items


def _items_from_unpaired(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Fail-band production units with no paired test file."""
    weight = CLASS_RISK_EFFORT["unpaired-hotspot"]
    items = []
    for finding in (report.get("tdd_structure") or {}).get("unpaired_fail_band") or []:
        path = finding["path"]
        name = finding.get("name") or path
        items.append({
            "finding_class": "unpaired-hotspot",
            "title": f"unpaired {finding['kind']} in {path}",
            "path": path,
            "line": finding.get("line"),
            "target": f"add a paired test for `{name}`",
            # Not the class rationale: "adding a characterization test is
            # bounded, local work" sizes the item, and a 1907-line class
            # with no test is not bounded work (D164).
            "rationale": ("an oversized production unit with no paired test is "
                          "where changes land unguarded"),
            "severity": float(finding.get("lines") or 1),
            "weight": weight,
        })
    return items


def _items_from_files(report: dict[str, Any]) -> list[dict[str, Any]]:
    weight = CLASS_RISK_EFFORT["oversized-file"]
    return [
        {
            "finding_class": "oversized-file",
            "title": f"{metric['path']} is {metric['lines']} lines",
            "path": metric["path"],
            "line": None,
            "target": "split below the configured file-length limit",
            "severity": float(metric["lines"]),
            "fingerprint": file_fingerprint(metric["path"]),
            "weight": weight,
        }
        for metric in complete(report, "largest_files")
        if metric.get("status") == "fail"
    ]


def _items_from_idioms(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Concerns served by more than one library.

    Its own builder because the finding is shaped unlike every other
    counted class: no `path`, `first_path` or `line` — a concern and a
    list of packages, each with a file count and one example. That is
    the second reason this class never fired; the located loop dropped
    it for having no path. The first was the loop reading
    `idiom_concerns`, a key the report has never carried.

    Located at the least-used package's example, where the prompt and
    the Markdown table already send the reader: it is the library that
    has to move.
    """
    weight = CLASS_RISK_EFFORT["competing-libraries"]
    items: list[dict[str, Any]] = []
    for finding in report.get("divergent_idioms") or []:
        packages = finding.get("packages") or []
        if len(packages) < 2:
            continue
        # Sorted by descending file count upstream: the last row is the
        # minority usage, the first is what to converge on.
        majority, minority = packages[0], packages[-1]
        items.append({
            "finding_class": "competing-libraries",
            "title": (f"{finding['concern']} is served by "
                      f"{', '.join(row['package'] for row in packages)}"),
            "path": minority["example"],
            # About a package's presence across files, not about one
            # line, and the example carries no line number.
            "line": None,
            "target": (f"converge on {majority['package']}; {minority['package']} "
                       f"is used in {minority['files']} file(s)"),
            "severity": float(finding.get("count") or len(packages)),
            "weight": weight,
        })
    return items


def _locate(finding: dict[str, Any]) -> tuple[str | None, int | None]:
    """Where a raw finding is, in whichever shape its class carries.

    A duplicate block carries only `locations`, which the old path/line
    read dropped (audit of `e88b429`). A competing-libraries finding
    carries neither: its location is the minority package's example
    file, which `_items_from_counted`'s sibling builder reads directly —
    so a caller matching findings to work-order items by location found
    nothing for that class and listed one the prompt had withheld
    (D207). One locator, so both texts place a finding the same way.
    """
    path = finding.get("path") or finding.get("first_path")
    line = finding.get("line") or finding.get("first_line") or finding.get("start_line")
    if path is None and (locs := finding.get("locations")):
        path, _, tail = str(locs[0]).rpartition(":")
        line = int(tail) if line is None and tail.isdigit() else line
    if path is None and (packages := finding.get("packages")):
        # Sorted by descending file count upstream: the last row is the
        # minority usage, which is the one the work order points at.
        path = packages[-1].get("example")
    return path, line


#: (class, report key, label) for every finding class the report carries
#: as a located list. A module constant rather than a local, so a check
#: about "every counted class" can enumerate them from here instead of
#: from a list a test author remembered (D209).
COUNTED_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("duplicate-block", "duplicate_blocks", "duplicated block"),
    ("near-duplicate", "near_duplicates", "near-duplicate declaration"),
    ("dead-code", "dead_code", "unreferenced declaration"),
    ("risk-pattern", "risk_findings", "configured risk pattern"),
)


def _sites(name: str, finding: dict[str, Any], path: str, line: int | None) -> list[str]:
    """Every place this finding is about, when it is about more than one.

    Two classes are statements about a *relationship* between places, and
    a work-order item carries one path. `_locate` picks the first, which
    is the right place to send someone and not the whole finding: a
    cross-file clone read as "duplicated block in a.py" invites deleting
    a.py's copy, which is either wrong or half the job, and the other
    copy is the half that tells you to extract instead (D209).

    The near-duplicate section already names both sides —
    *"`near.py:5` `copy` is 95% identical to `orig` at `orig.py:1`"* —
    so this is the work order catching up to what one renderer already
    did rather than a new idea.

    Empty for a class that genuinely concerns one place. Dead code is
    one declaration; a risk pattern is one match.
    """
    if name == "duplicate-block":
        return [str(location) for location in finding.get("locations") or []]
    if name == "near-duplicate" and (other := finding.get("duplicate_of")):
        return [f"{path}:{line}", f"{other['path']}:{other['start_line']}"]
    return []


def _shared_target(name: str, sites: list[str]) -> str:
    """What to do about a finding that lives in several places.

    "Remove the duplicated block" is the instruction D165 already had to
    correct for risk patterns, where "remove" read as "delete the text"
    and cleared the finding without resolving it. The same word does the
    same thing here, one class over: deleting one copy of a clone clears
    nothing and breaks the file it was deleted from.
    """
    if name == "near-duplicate":
        return ("consolidate the two into one declaration, or say why they are "
                "deliberately separate; editing one alone leaves the other")
    return (f"extract the shared block so its {len(sites)} copies become one; "
            "editing one copy alone leaves the rest")


def _items_from_counted(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Classes the report carries as located lists."""
    sources = COUNTED_SOURCES
    # Risk findings are the one class here the report gives a stable
    # identity to, so they are the one class that can carry a
    # fingerprint. The rest are located but not yet identified.
    risks = risk_identities(report)
    items: list[dict[str, Any]] = []
    for name, key, label in sources:
        weight = CLASS_RISK_EFFORT[name]
        for finding in complete(report, key):
            path, line = _locate(finding)
            if not path:
                continue  # no location, nothing to act on (ADR 007 §3, 4.6)
            item = {
                "finding_class": name,
                "title": f"{label} in {path}",
                "path": path,
                "line": line,
                "target": f"remove the {label}",
                "severity": float(finding.get("lines") or finding.get("similarity")
                                   or finding.get("count") or 1),
                "weight": weight,
            }
            # A clone is a statement about two or more places, and the
            # item above describes one of them (D209).
            if len(sites := _sites(name, finding, path, line)) > 1:
                item["sites"] = sites
                item["target"] = _shared_target(name, sites)
            if name == "risk-pattern":
                item["fingerprint"] = risks[(path, finding["name"], finding["line"])]
                # "remove the configured risk pattern" read, for a TODO, as
                # "delete the comment" — which clears the finding and the
                # score while the debt it records stays (D165).
                item["target"] = (
                    f"act on what the `{finding['name']}` rule matched here, or "
                    "say why it stays; deleting the matched text alone hides "
                    "the finding without resolving it"
                )
            items.append(item)
    return items


def work_order(
    report: dict[str, Any], include_reconsider: bool = False,
    thresholds: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Every actionable finding, ordered by risk against effort.

    Quick Wins first, then Major Projects, then Fill-Ins; Reconsider is
    suppressed unless asked for. Within a band, the larger score movement
    leads — the delta is a recomputation, so this orders by measured
    value rather than by how many of something there are.
    """
    raw = (
        _items_from_hotspots(report, thresholds)
        + _items_from_files(report)
        + _items_from_counted(report)
        + _items_from_idioms(report)
        + _items_from_unpaired(report)
    )
    items = _priced_items(report, raw, include_reconsider)
    items.extend(_items_from_semantic(report))
    items.sort(key=_work_order_key)
    return items


def _work_order_key(item: dict[str, Any]) -> tuple[int, float, int, str]:
    """Band first, then what clearing the whole class is worth."""
    return (
        BAND_ORDER[item["band"]], -item["class_delta"],
        # Within a class every delta is identical, so severity is what
        # actually orders the work a reader will do first.
        -item["severity"], item["path"])


def _class_counts(raw: list[dict[str, Any]]) -> dict[str, int]:
    """How many raw items each finding class has."""
    counts: dict[str, int] = {}
    for entry in raw:
        counts[entry["finding_class"]] = counts.get(entry["finding_class"], 0) + 1
    return counts


def _priced_items(
    report: dict[str, Any], raw: list[dict[str, Any]], include_reconsider: bool,
) -> list[dict[str, Any]]:
    """Raw items banded and priced, Reconsider dropped unless asked for.

    Two recomputations per class, and the second is the one worth
    printing. The published estimate is the mean of the *rounded*
    categories — deliberately, so the overall is the mean of the
    numbers beside it — which makes it a step function. Clearing one
    oversized declaration out of four therefore moves it by exactly
    0.0, measured, on a repository where clearing all four moves it
    0.2. A work order quoting per-item deltas quotes zeros and cannot
    order anything, so each item also carries what clearing its whole
    class is worth, and that is what the ordering uses.
    """
    counts = _class_counts(raw)
    per_class: dict[str, float] = {}
    class_delta: dict[str, float] = {}
    items: list[dict[str, Any]] = []
    for entry in raw:
        weight: ClassWeight = entry.pop("weight")
        override = entry.pop("rationale", None)
        name = entry["finding_class"]
        if name not in per_class:
            per_class[name] = _delta_for(report, weight.counter, 1)
            class_delta[name] = _delta_for(report, weight.counter, counts[name])
        band = band_of(weight.risk, weight.effort)
        if band is Band.RECONSIDER and not include_reconsider:
            continue
        items.append({
            **entry,
            "band": band.value,
            "risk": weight.risk,
            "effort": weight.effort,
            "rationale": override or weight.rationale,
            # What clearing this one finding moves the published score,
            # which is honestly zero more often than not.
            "delta": per_class[name],
            # What clearing every finding of this class is worth, and how
            # many that is. The number a reader can plan against.
            "class_delta": class_delta[name],
            "class_count": counts[name],
            "verification": weight.verification,
        })
    return items


def _items_from_semantic(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Universal and policy semantic findings as work items (ADR 003).

    Candidates are deliberately absent: they are design-review material
    for the prompt, not work anyone was proven to owe. Deltas are an
    exact 0.0 rather than a recomputation, because the score never
    counted semantic findings and a nonzero delta would claim it had.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for finding in report.get("semantic_findings") or []:
        if finding.get("class") in ("universal", "policy"):
            grouped.setdefault(finding["class"], []).append(finding)
    items: list[dict[str, Any]] = []
    for classification, findings in grouped.items():
        for finding in findings:
            item = _semantic_item(finding, classification, len(findings))
            if item is not None:
                items.append(item)
    return items


def _semantic_item(
    finding: dict[str, Any], classification: str, class_count: int
) -> dict[str, Any] | None:
    """One semantic finding as a work item, or `None` if it names no place.

    A finding with no `source_evidence.path` is not work anyone can be
    asked to do: the prompt would name a fix with nowhere to make it.
    """
    evidence = finding.get("source_evidence") or {}
    if not evidence.get("path"):
        return None
    # Typed facts are precise and local; policy work touches a declared
    # boundary, which is more coordination than code.
    risk, effort = (4, 2) if classification == "universal" else (4, 3)
    return {
        "finding_class": f"semantic-{classification}",
        "title": f"{finding['rule_id']} in {evidence['path']}",
        "path": evidence["path"],
        "line": evidence.get("line"),
        "target": finding.get("message") or "",
        "severity": 1.0,
        "band": band_of(risk, effort).value,
        "risk": risk,
        "effort": effort,
        "rationale": (
            "a type checker proved this fact about the code"
            if classification == "universal"
            else "the repository's checked-in policy declares this boundary"
        ),
        "delta": 0.0,
        "class_delta": 0.0,
        "class_count": class_count,
        "verification": AUDIT_VERIFICATION,
    }


def work_order_rows(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Display rows, with each class's worth stated once.

    `class_delta` is what clearing the *whole class* moves the score, so
    printing it on every row invites a reader to add the column up: on
    click, thirty rows each read "+0.10" for work worth +0.10 in total.
    The first item of each class carries the figure and its scope; the
    rest carry a dash.
    """
    seen: set[str] = set()
    rows = []
    for item in items:
        name = item["finding_class"]
        stated = name in seen or not item["class_delta"]
        worth = "—" if stated else f"+{item['class_delta']:.2f} for all {item['class_count']}"
        seen.add(name)
        rows.append({**item, "worth": worth})
    return rows


def combined_delta(report: dict[str, Any], items: list[dict[str, Any]]) -> float:
    """What clearing *all* of these together is actually worth.

    Never the sum of the per-item deltas, and the difference is the
    point: findings of one class share a denominator, so the second
    clearance is worth less than the first. Quoting a sum would overstate
    the value of a work order by more the longer it gets.
    """
    before = _score_of(report)
    if before is None:
        return 0.0
    amended = deepcopy(report)
    summary = amended["summary"]
    counts: dict[str, int] = {}
    for item in items:
        weight = CLASS_RISK_EFFORT.get(item["finding_class"])
        if weight is None:
            # Semantic classes have no summary counter: the score never
            # counted them, so clearing them moves it by exactly nothing.
            continue
        counts[weight.counter] = counts.get(weight.counter, 0) + 1
    for counter, amount in counts.items():
        summary[counter] = max(0, int(summary.get(counter, 0)) - amount)
        production = f"production_{counter}"
        if production in summary:
            summary[production] = min(int(summary[production]), int(summary[counter]))
    after = _score_of(amended)
    return round(max(0.0, (after or before) - before), 3)

"""The published report document, shaped from evidence `report` gathered.

Split from `report.py` when that module crossed this repository's
600-line warning: gathering evidence and shaping the contract are two
jobs, and the contract's field order and comments live here.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ._display_caps import OVERFLOW_KEY, capped_lists
from ._metrics_types import FunctionMetric
from .evidence import REPORT_SCHEMA_VERSION, SCHEMA_VERSION_KEY
from .git_tools import probe_git
from .history import history_section


def _function_hotspots(function_metrics: list[FunctionMetric]) -> list[dict[str, Any]]:
    flagged = [metric for metric in function_metrics if metric.status in {"warn", "fail"}]
    flagged.sort(key=lambda metric: (metric.status != "fail", -metric.complexity, -metric.lines))
    return [asdict(metric) for metric in flagged]  # every one; `_display_caps` cuts, and says so


def _provenance(
    root: Path, git_status: str, only_paths: set[str] | None, changed_revspec: str | None
) -> dict[str, Any]:
    """Which tree this report describes, how much was examined, and when —
    grouped to keep `assemble` under the 80-line function limit, and
    because these fields answer one question the document assumes: *what
    was audited*.
    """
    return {
        # Probed: a non-repository is a supported audit target, so a failing
        # git command is an expected answer, not the D37 fault.
        "git_branch": probe_git(["branch", "--show-current"], root),
        # The commit this report describes — the anchor scan history and
        # recurrence ("cleared, then returned, in these commits") name.
        "git_commit": probe_git(["rev-parse", "HEAD"], root),
        "git_status_short": git_status,
        # When the audit ran — a run-describing field P1 discloses as a
        # determinism exception (like `git_status_short`); the header prints it.
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "mode": "changed-only" if only_paths is not None else "full",
        "changed_revspec": changed_revspec,
    }


def _published_pressures(pressures: object) -> dict[str, Any] | None:
    """The analyzer tier's reading of the scorer's dimensions, as scored.

    Completion from the built-in tier included, which is the point of
    publishing it. `tools/calibration/measure.py` was computing its own
    by calling `analyzer_pressures` without the built-in readings, so the
    corpus recorded a pipeline the product had stopped using — 6 rows of
    180 analyzer-driven where a live audit of the same trees gives 173.
    An anchor derived through a different pipeline than the one that
    ships is a defect this project has already had once, and it went
    unnoticed then for the same reason: no test runs that file.
    """
    if pressures is None:
        return None
    return {"all_code": pressures.all_code,          # type: ignore[attr-defined]
            "production": pressures.production}       # type: ignore[attr-defined]


def assemble(
    root: Path,
    analyzer: dict[str, Any],
    summary: dict[str, Any],
    gates: list[str],
    missing_files: list[str],
    largest_files: list[Any],
    file_metrics: list[Any],
    function_metrics: list[Any],
    risks: list[Any],
    dupes: list[Any],
    near_duplicates: list[Any],
    dead: list[Any],
    idioms: list[Any],
    external_findings: list[dict[str, Any]] | None,
    git_status: str,
    only_paths: set[str] | None,
    changed_revspec: str | None,
) -> dict[str, Any]:
    """The report document, assembled in one place: `report` gathers
    evidence, this shapes it into the published contract (split from
    `build_report` at 99 lines against this project's 80-line limit).
    """
    lists = _display_lists(largest_files, function_metrics, risks, dupes, near_duplicates, dead)
    return {
        # The report structure's own version, owned here and validated
        # by ``evidence.normalize_report_evidence``. Distinct from the
        # baseline file's ``version``, which numbers a different
        # artifact with a different lifecycle. See
        # docs/report-contract.md for the compatibility policy.
        SCHEMA_VERSION_KEY: REPORT_SCHEMA_VERSION,
        "root": str(root),
        **_provenance(root, git_status, only_paths, changed_revspec),
        **_analyzer_fields(analyzer),
        "summary": summary,
        "hard_gate_failures": gates,
        "missing_files": missing_files,
        "largest_files": lists["largest_files"],
        "function_hotspots": lists["function_hotspots"],
        "duplicate_blocks": lists["duplicate_blocks"],
        # Feeds the near_duplication rubric aspect (rate over production
        # declarations, banded). NOT authorship evidence: the 0.6.0 claim
        # this separates AI from human code is retracted (docs/studies.md).
        "near_duplicates": lists["near_duplicates"],
        # Feeds the dead_code rubric aspect. Also not evidence about
        # authorship (p = 0.266 against the matched control).
        "dead_code": lists["dead_code"],
        # Quiet by design: zero findings across the whole reference
        # corpus, one on a repo genuinely running two HTTP clients. High
        # precision, low recall — the right trade here.
        "divergent_idioms": idioms,
        "risk_findings": lists["risk_findings"],
        # Churn, hotspots and change coupling from the repo's own log,
        # feeding the churn_hotspots / change_coupling / knowledge_
        # concentration aspects. None (not empty) when the clone is shallow:
        # "no history" and "no changes" are opposite findings.
        "history": history_section(root, file_metrics, function_metrics),
        "external_findings": external_findings or [],
        OVERFLOW_KEY: lists[OVERFLOW_KEY],
    }


def _analyzer_fields(analyzer: dict[str, Any]) -> dict[str, Any]:
    """What the external analyzer pool covered, found and measured."""
    return {
        # Beside the score, never behind it: two reports with different
        # analyzer coverage are not comparable (P8).
        "analyzer_coverage": analyzer["coverage"],
        "analyzer_pressures": _published_pressures(analyzer["pressures"]),
        "environment_work_order": analyzer["environment"],
        # What the analyzers actually found. Coverage without findings
        # would report that nine tools examined the repository and then
        # tell the reader nothing they saw.
        "analyzer_findings": analyzer["findings"],
        "unidentified_source_paths": analyzer.get("unidentified_source_paths", []),
        # Measurements and their distributions, kept alongside the counts
        # the score consumes. Collapsing everything into counts would
        # discard the shape a reader needs.
        "analyzer_measurements": analyzer["measurements"],
    }


def _display_lists(largest_files: list[Any], function_metrics: list[Any], risks: list[Any],
                   dupes: list[Any], near_duplicates: list[Any], dead: list[Any]) -> dict[str, Any]:
    """Display length, with every row past a cap kept (D240)."""
    return capped_lists({
        "largest_files": [asdict(metric) for metric in largest_files],
        "function_hotspots": _function_hotspots(function_metrics), "duplicate_blocks": dupes,
        "near_duplicates": near_duplicates, "dead_code": dead,
        "risk_findings": [asdict(finding) for finding in risks]})

"""Assembling the audit report: summary counters, gates, and the JSON body.

Extracted from ``metrics.py`` (2026-08-06). This is the top of the
dependency graph — it pulls together the file scan (``metrics``), the
declaration scan (``declarations``), the corpus scans (``duplication``),
and the score (``scoring``) into the single dict every renderer consumes.
Nothing else in the package imports it, so it is the right place for the
orchestration to live.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from ._account_switch import account_switch
from ._analyzer_sections import analyzer_sections
from ._built_ins import record_built_in_counts
from ._changed_code_policy import changed_code_limits
from ._changed_code_policy import evaluate as evaluate_changed_code_policy
from ._delegated_pillar import read_delegated
from ._discovery import Provenance, discover
from ._display_caps import OVERFLOW_KEY, capped_lists
from ._economics import economic_context_from, economic_impact, reorder_by_exposure
from ._metrics_types import FileMetric, FunctionMetric
from ._pillars import pillar_report
from ._practice import practice_level
from ._security_delegate import run_security_delegate, security_timeout
from ._security_work_order import KEY as SECURITY_WORK_ORDER
from ._security_work_order import carried as carried_work_order
from ._semantic import semantic_findings
from ._semantic_policy import load_semantic_policy
from ._semantic_ts import discover_type_analysis
from ._spectables import spectables
from ._test_execution import run_test_suite
from ._test_honesty import test_honesty
from ._test_pairing import describe_tdd
from ._work_order import work_order
from .config import analyzers_run_default
from .deadcode import dead_declarations
from .declarations import DECLARATION_SUFFIXES
from .duplication import duplicate_blocks, risk_findings
from .evidence import REPORT_SCHEMA_VERSION, SCHEMA_VERSION_KEY
from .git_tools import added_lines, probe_git, worktree_status
from .history import history_section
from .idioms import divergent_idioms
from .metrics import (
    _in_asset_dir,
    collect_metrics,
    dangling_source_links,
    hard_gate_failures,
    is_test_path,
    undetected_declarations,
    unread_source,
)
from .scoring import score_report
from .similarity import near_duplicate_findings
from .source import SourceIndex


def _attach_test_suite(report: dict[str, Any], root: Path, config: dict[str, Any]) -> None:
    """Run the opted-in suite and record it; None and no spawn otherwise, so
    the default report is unchanged (Decision 9 amendment, Class 5)."""
    suite = run_test_suite(root, config)
    if suite is not None:
        report["test_suite"] = suite


def _count_status(metrics: list, status: str) -> int:
    return sum(1 for metric in metrics if metric.status == status)


def _split_by_test_path(metrics: list) -> tuple[list, list]:
    prod = [metric for metric in metrics if not is_test_path(metric.path)]
    test = [metric for metric in metrics if is_test_path(metric.path)]
    return prod, test


def _band_pressures(
    file_metrics: list[FileMetric],
    function_metrics: list[FunctionMetric],
    thresholds: dict[str, Any],
) -> dict[str, float | None]:
    """Per-unit measurements through the band matrix (ADR 008, 3.2).

    Computed here because this is the last point that still holds every
    declaration's actual numbers; the summary otherwise reduces them to
    counts, and counts cannot tell complexity 16 from 45. Classes are
    excluded from the declaration population: their complexity is the sum
    of branches already charged to their methods, and their line budget
    uses different threshold keys than `CONCEPTS` anchors on.
    """
    from ._bands import CONCEPTS, population_pressure, unit_pressure

    def declarations(metrics: list[FunctionMetric]) -> float | None:
        pressures = [
            unit_pressure({
                "cyclomatic_complexity": float(m.complexity),
                "declaration_lines": float(m.lines),
                "cognitive_complexity": float(m.cognitive),
            }, thresholds)
            for m in metrics if m.kind != "class"
        ]
        known = [value for value in pressures if value is not None]
        return sum(known) / len(known) if known else None

    def file_size(metrics: list[FileMetric]) -> float | None:
        return population_pressure(
            CONCEPTS["file_lines"], [float(m.lines) for m in metrics], thresholds
        )

    prod_files = [m for m in file_metrics if not is_test_path(m.path)]
    prod_funcs = [m for m in function_metrics if not is_test_path(m.path)]
    return {
        "declaration_band_pressure": declarations(function_metrics),
        "production_declaration_band_pressure": declarations(prod_funcs),
        "file_band_pressure": file_size(file_metrics),
        "production_file_band_pressure": file_size(prod_files),
    }


def report_summary(
    files: list[Path],
    file_metrics: list[FileMetric],
    function_metrics: list[FunctionMetric],
    duplicate_count: int,
    risk_count: int,
    gate_count: int,
    thresholds: dict[str, Any] | None = None,
) -> dict[str, int]:
    prod_files, test_files = _split_by_test_path(file_metrics)
    prod_funcs, test_funcs = _split_by_test_path(function_metrics)
    return {
        "files_scanned": len(files),
        # Denominators. Scoring works in rates, so it needs the size of
        # the population a finding count is drawn from — 20 oversized
        # functions mean something different in a 50-file repo than in
        # Django.
        "declarations_scanned": len(function_metrics),
        "production_files_scanned": len(prod_files),
        "production_declarations_scanned": len(prod_funcs),
        "file_warnings": _count_status(file_metrics, "warn"),
        "file_failures": _count_status(file_metrics, "fail"),
        "function_warnings": _count_status(function_metrics, "warn"),
        "function_failures": _count_status(function_metrics, "fail"),
        "production_file_warnings": _count_status(prod_files, "warn"),
        "production_file_failures": _count_status(prod_files, "fail"),
        "production_function_warnings": _count_status(prod_funcs, "warn"),
        "production_function_failures": _count_status(prod_funcs, "fail"),
        # Source files only. A Markdown file under tests/ is
        # documentation, and an audit found that any path-matching file —
        # including an empty one — bought testability points. Suffix
        # filtering closes the empty-artifact hole; the scorer separately
        # requires the files to contain declarations.
        "test_file_count": sum(
            1 for metric in test_files if PurePosixPath(metric.path).suffix in DECLARATION_SUFFIXES
        ),
        "test_function_warnings": _count_status(test_funcs, "warn"),
        "test_function_failures": _count_status(test_funcs, "fail"),
        "duplicate_blocks": duplicate_count,
        "risk_findings": risk_count,
        "hard_gate_failures": gate_count,
        # Banded pressures, beside the counts they refine rather than
        # replacing them: the counts still drive the binary gates, and a
        # consumer of an old report simply finds these absent.
        **(_band_pressures(file_metrics, function_metrics, thresholds)
           if thresholds is not None else {}),
    }


def _compute_gates_and_summary(
    root: Path,
    config: dict[str, Any],
    git_status: str,
    files: list[Path],
    file_metrics: list[FileMetric],
    function_metrics: list[FunctionMetric],
    duplicate_count: int,
    risk_count: int,
) -> tuple[list[str], dict[str, int]]:
    # The gate list shown to users still includes every failure
    # (prod + test). But scoring uses a production-only gate count so
    # a long test function never drags testability/analyzability down.
    failed_files = [metric for metric in file_metrics if metric.status == "fail"]
    failed_functions = [metric for metric in function_metrics if metric.status == "fail"]
    prod_failed_files = [metric for metric in failed_files if not is_test_path(metric.path)]
    prod_failed_functions = [metric for metric in failed_functions if not is_test_path(metric.path)]
    gates = hard_gate_failures(root, config, git_status, failed_files, failed_functions, duplicate_count)
    production_gates = hard_gate_failures(
        root, config, git_status, prod_failed_files, prod_failed_functions, duplicate_count
    )
    summary = report_summary(files, file_metrics, function_metrics, duplicate_count,
                             risk_count, len(gates), thresholds=config["thresholds"])
    summary["production_hard_gate_failures"] = len(production_gates)
    return gates, summary


def _function_hotspots(function_metrics: list[FunctionMetric]) -> list[dict[str, Any]]:
    flagged = [metric for metric in function_metrics if metric.status in {"warn", "fail"}]
    flagged.sort(key=lambda metric: (metric.status != "fail", -metric.complexity, -metric.lines))
    return [asdict(metric) for metric in flagged]  # every one; `_display_caps` cuts, and says so


def _add_full_counts(
    summary: dict[str, Any],
    root: Path,
    config: dict[str, Any],
    near_duplicates: list[Any],
    dead: list[Any],
    idioms: list[Any],
) -> None:
    """Counts the rubric reads, taken before display lists are truncated.

    One job: everything the scorer needs that the display lists would
    otherwise have capped (the rows themselves ride `beyond_display_cap`).

    Taken before truncation to 25 deliberately -- a rate computed from a
    capped list would flatten exactly the repositories the score exists
    to distinguish.
    """
    # What the scan could not read, before anything is scored on what it
    # could. A repository whose source is invisible to `include_extensions`
    # still produces files, declarations and a tidy-looking rate — drawn
    # from its Markdown and its scripts.
    breakdown, read = unread_source(root, config)
    summary["unread_source"] = breakdown
    summary["unread_source_files"] = sum(entry["files"] for entry in breakdown)
    summary["read_source_files"] = read
    # Skipped by the walk because there is nothing at the end of them;
    # named here so the skip is not silent.
    summary["dangling_source_links"] = dangling_source_links(root, config)
    # Opened, but not parseable for declarations. Between read and
    # unread, and the state that made a 40-file Java repository report
    # that it was smaller than the calibration set.
    blind = undetected_declarations(root, config)
    summary["undetected_declarations"] = blind
    summary["undetected_declaration_files"] = sum(entry["files"] for entry in blind)
    summary["near_duplicate_count"] = len(near_duplicates)
    summary["dead_code_count"] = len(dead)
    summary["idiom_concern_count"] = len(idioms)
    summary["has_readme"] = any(root.glob("README*"))
    summary["has_changelog"] = any(root.glob("CHANGELOG*"))
    summary["has_docs_dir"] = (root / "docs").is_dir()


def _add_inventory(summary: dict[str, Any], inventory: Any) -> None:
    """What the tree is made of, beside what was measured in it.

    Counted, not just excluded. "600 files were not yours" is a fact a
    reader needs in order to interpret every number beside it, and
    silently dropping them would replace one kind of dishonesty with
    another.
    """
    counts = inventory.counts()
    summary["languages"] = dict(sorted(inventory.languages.items(),
                                       key=lambda item: (-item[1], item[0])))
    summary["generated_files"] = counts[Provenance.GENERATED.value]
    summary["vendored_files"] = counts[Provenance.VENDORED.value]
    summary["classifications"] = inventory.classifications


def _provenance(
    root: Path, git_status: str, only_paths: set[str] | None, changed_revspec: str | None
) -> dict[str, Any]:
    """Which tree this report describes, how much was examined, and when —
    grouped to keep `_assemble` under the 80-line function limit, and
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


def _assemble(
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
    config: dict[str, Any],
) -> dict[str, Any]:
    """The report document, assembled in one place: everything above
    gathers evidence, this shapes it into the published contract (split
    from `build_report` at 99 lines against this project's 80-line limit).
    """
    lists = capped_lists({  # display length, with every row past a cap kept (D240)
        "largest_files": [asdict(metric) for metric in largest_files],
        "function_hotspots": _function_hotspots(function_metrics), "duplicate_blocks": dupes,
        "near_duplicates": near_duplicates, "dead_code": dead,
        "risk_findings": [asdict(finding) for finding in risks]})
    return {
        # The report structure's own version, owned here and validated
        # by ``evidence.normalize_report_evidence``. Distinct from the
        # baseline file's ``version``, which numbers a different
        # artifact with a different lifecycle. See
        # docs/report-contract.md for the compatibility policy.
        SCHEMA_VERSION_KEY: REPORT_SCHEMA_VERSION,
        "root": str(root),
        **_provenance(root, git_status, only_paths, changed_revspec),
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


def _attach_semantics(
    report: dict[str, Any], root: Path, config: dict[str, Any], audited: set[str],
) -> None:
    """ADR 003 option C, after the score is sealed and before the work
    order reads it: semantic results are findings and prompt material,
    never rubric input — nothing from here reaches `score_report`.

    **A semantic finding is kept only where this run read its file (D174,
    D181).** The semantic walk reads the whole tree. D174 held a
    changed-only run to its paths, after it nominated a TypeScript fixture
    neither commit touched; a full run still reported findings from paths
    the operator had excluded, so excluding `tests/fixtures/` left a design
    review candidate in the prompt. `audited` is the population every other
    finding comes from — exclusions, changed-only paths, and code the
    inventory classed as not the team's already applied — so one rule
    covers both modes. A finding with no located source path cannot be
    placed inside that population, and is not work anyone can act on either
    (`_items_from_semantic` drops it), so it is left out here too.
    """
    semantic = semantic_findings(
        root,
        policy=load_semantic_policy(config),
        type_analysis=discover_type_analysis(root),
    )
    findings = [
        finding for finding in semantic["findings"]
        if ((finding.get("source_evidence") or {}).get("path")) in audited
    ]
    coverage = semantic["coverage"]
    if isinstance(coverage.get("violations"), dict):
        # Counted from the findings the report carries, not the walk's.
        coverage = {**coverage, "violations": {
            name: sum(1 for finding in findings if finding["class"] == name)
            for name in coverage["violations"]}}
    report["semantic_findings"] = findings
    report["semantic_coverage"] = coverage


def _pillars_with_delegation(
    report: dict[str, Any], root: Path, pillar_path: str | None = None,
    changed_revspec: str | None = None, config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """The pillar block, with the delegated security pillar measured.

    ADR 007 §1 makes Security a delegated pillar naming `secure-code-agent`.
    Until D177 that was a handoff: the entry carried the other tool's
    measurement only when a `security-pillar.json` had been left in the tree,
    so every audit nobody had prepared — and every audit through the chat
    door — reported the pillar unmeasured.

    **The audit runs the delegate (D177).** An operator who names a document
    with `--security-pillar` — CI, which runs secure-code-agent as its own
    gated step — has that document used as given. Otherwise this audit runs
    secure-code-agent itself. A `security-pillar.json` sitting in the tree is
    no longer read on its own authority: it is repository content, and a
    repository may not report its own security posture in place of a
    measurement. When nothing trustworthy comes back, the entry says why.

    Its own function because `build_report` was at eighty lines against a
    limit of eighty, and adding this inline took it to eighty-eight —
    caught by this tool's gate on the commit that added it.
    """
    if pillar_path:
        handed_over = read_delegated(root, pillar_path)
        reason = None if handed_over else (
            f"the --security-pillar document {pillar_path} was absent or could not be trusted")
        work_order = None
        work_order_data = None
    else:
        run = run_security_delegate(root, changed_revspec=changed_revspec,
                                    timeout_seconds=security_timeout(config or {}))
        handed_over, reason, work_order = run.document, run.reason, run.work_order
        work_order_data = run.work_order_data
        if run.environment:
            report["environment_work_order"] = [
                *(report.get("environment_work_order") or []), *run.environment]
    pillars = pillar_report(
        report["score"], report["practice"],
        {"security": handed_over} if handed_over else None,
        {"security": reason} if reason else None,
    )
    security = next(entry for entry in pillars if entry["pillar"] == "security")
    # Only beside the document it came with: a work order from a run whose
    # pillar could not be trusted is not evidence either (D179).
    if handed_over and (carried_order := carried_work_order(work_order, security, work_order_data)):
        report[SECURITY_WORK_ORDER] = carried_order
    return pillars


def _attach_economics(report: dict[str, Any], config: dict[str, Any]) -> None:
    """ADR 004 v1, after scoring on purpose.

    Nothing money-shaped exists until the score document is final, so no
    path from these numbers into the estimate or the grade can exist to be
    misused.
    """
    context = economic_context_from(config)
    if context is not None:
        report["economic_impact"] = economic_impact(report, context)
        reorder_by_exposure(report)


def _attach_policy(report: dict[str, Any], root: Path, config: dict[str, Any],
                   function_metrics: list[FunctionMetric], changed_revspec: str | None) -> None:
    """The changed-code policy, beside the score and never inside it (Decision 15).

    Only a repository that set a policy pays for the diff; without one
    nothing new runs.
    """
    if not (changed_revspec and changed_code_limits(config)):
        return
    touched = {path: {n for n, _ in rows} for path, rows in added_lines(root, changed_revspec).items()}
    report["policy"] = evaluate_changed_code_policy(function_metrics, touched, config, changed_revspec)


def build_report(
    root: Path,
    config: dict[str, Any],
    only_paths: set[str] | None = None,
    changed_revspec: str | None = None,
    external_findings: list[dict[str, Any]] | None = None,
    run_analyzers: bool | None = None,
    security_pillar: str | None = None,
) -> dict[str, Any]:
    """Assemble one report.

    ``run_analyzers`` invokes the external analyzer pool (ADR 006) and is
    tri-state at this seam, the same as MCP's (D1): ``None`` — the
    default — obeys the config's ``analyzers.run``, so a direct caller
    holding a configured repository's config gets the configured pool,
    not a silent fallback. Explicit ``True``/``False`` wins for one call.
    A complete concept set moves the point estimate; a partial one stays
    on the built-in fallback and the range widens to contain both.
    """
    if run_analyzers is None:
        run_analyzers = analyzers_run_default(config)
    inventory, asset_dirs, source, (files, file_metrics, function_metrics) = _read_tree(
        root, config, only_paths)
    # After `collect_metrics`: the analyzer tier completes its criterion
    # set from these readings (see `_analyzer_sections`).
    analyzer = analyzer_sections(root, config, run_analyzers, function_metrics)
    source_files = [p for p in files  # assets keep file length, leave corpus scans (Class 4)
                    if not _in_asset_dir(p.relative_to(root).as_posix(), asset_dirs)]
    dupes, near_duplicates, dead, idioms, risks = _corpus_scans(root, source_files, config, source)
    # `None` when this is not a worktree, which the clean-worktree
    # gate must be able to tell apart from an empty status (D37).
    git_status = worktree_status(root)
    gates, summary = _compute_gates_and_summary(
        root, config, git_status, files, file_metrics, function_metrics, len(dupes), len(risks)
    )
    missing_files = [path for path in config.get("expected_files", []) if not (root / path).exists()]
    largest_files = sorted(file_metrics, key=lambda metric: metric.lines, reverse=True)

    _add_full_counts(summary, root, config, near_duplicates, dead, idioms)
    _add_inventory(summary, inventory)
    report = _assemble(
        root, analyzer, summary, gates, missing_files, largest_files,
        file_metrics, function_metrics, risks, dupes, near_duplicates, dead, idioms,
        external_findings, git_status, only_paths, changed_revspec, config,
    )
    if analyzer["coverage"]:
        record_built_in_counts(analyzer["coverage"], report)
    report["tdd_structure"] = describe_tdd(root, file_metrics, function_metrics, source)
    _attach_test_suite(report, root, config)
    report["score"] = score_report(report, analyzer["pressures"])
    _attach_after_the_score(report, root, config, function_metrics, source_files, source,
                            only_paths, changed_revspec, security_pillar)
    return report


def _read_tree(root: Path, config: dict[str, Any], only_paths: set[str] | None) -> tuple[Any, ...]:
    """The inventory, its asset directories, the shared source index, and the metrics."""
    # Before anything is measured: what languages are here, and whose
    # code is it. Everything downstream reads this rather than guessing
    # from directory names, which is what let a vendored tree and 10,759
    # generated files into a repository's score.
    inventory = discover(root, config)
    not_ours = inventory.not_ours()
    asset_dirs = inventory.asset_dirs()
    # One index for the whole audit: each file is read once and parsed
    # once, rather than once per scanner.
    source = SourceIndex()
    metrics = collect_metrics(
        root, config, only_paths, source, excluded=not_ours, asset_dirs=asset_dirs)
    return inventory, asset_dirs, source, metrics


def _corpus_scans(root: Path, source_files: list[Path], config: dict[str, Any],
                  source: SourceIndex) -> tuple[Any, ...]:
    """The cross-file scanners, in the order they have always run."""
    thresholds = config["thresholds"]
    dupes = duplicate_blocks(root, source_files, int(thresholds["duplicate_block_lines"]), source)
    near_duplicates = near_duplicate_findings(root, source_files, source)
    dead = dead_declarations(root, source_files, source)
    idioms = divergent_idioms(root, source_files, config, source)
    risks = risk_findings(root, source_files, config, source)
    return dupes, near_duplicates, dead, idioms, risks


def _attach_after_the_score(
    report: dict[str, Any], root: Path, config: dict[str, Any], function_metrics: Any,
    source_files: list[Path], source: SourceIndex, only_paths: set[str] | None,
    changed_revspec: str | None, security_pillar: str | None,
) -> None:
    """Everything that reads the sealed score, in the order each depends on the last."""
    _attach_policy(report, root, config, function_metrics, changed_revspec)
    # Condition rolls up aspects; practice stays a separate axis (ADR 007).
    report["practice"] = practice_level(root, config).as_dict()
    report["pillars"] = _pillars_with_delegation(report, root, security_pillar, changed_revspec, config)
    _attach_semantics(report, root, config, {p.relative_to(root).as_posix() for p in source_files})
    # After the score is sealed: reported, never rubric input (Decision 19).
    report["test_honesty"] = test_honesty(root, source_files, source)
    report["test_honesty"]["spectables"] = spectables(root, config, only_paths)
    report["test_honesty"]["account_switch"] = account_switch(root, source_files, source)
    # Last, because every item's delta is a rubric recomputation and the
    # rubric needs the scored report to recompute against.
    report["work_order"] = work_order(report, thresholds=config["thresholds"])
    _attach_economics(report, config)

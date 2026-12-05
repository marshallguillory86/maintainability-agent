"""The remediation loop an MCP audit runs: record the scan, read the series back.

Split out of ``_mcp_audit`` when that module crossed this project's own
file-length warn line. Everything here happens after the report exists
and before it is presented: the D5 tri-state that decides whether a scan
is recorded, the D7 baseline write-and-consult, and the one history
reader both entry points share, so the CLI and the MCP tool can never
disagree about what one history file says. ``_mcp_audit`` re-exports
the names other modules import from it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ._calibration import CALIBRATION_C
from ._effective_version import running_version
from ._handoff import prompt_targets
from ._recurrence import escalations
from ._scan_history import append_scan, read_history, record_of, segments
from ._trends import trend_report
from .baseline import finding_fingerprints
from .config import PathNotAllowed, read_operator_file, repository_path

DEFAULT_BASELINE_PATH = ".maintainability/baseline.json"


def _record_resolved(record_history: bool | None, history_path: Path,
                     config: dict[str, Any]) -> bool:
    """The D5 tri-state, resolved: explicit wins, then the standing answers.

    ``None`` records when a series already exists — an existing file
    appends regardless of any later change of heart in config — or when
    the persisted first-run consent (``history.record``, decision 4)
    said yes. Capability never records; only an answer does.
    """
    if record_history is not None:
        return bool(record_history)
    consent = (config.get("history") or {}).get("record")
    return history_path.exists() or consent is True


def _refuse_clobbering_non_baseline(target: Path) -> None:
    """A baseline may replace a baseline, and nothing else (D34).

    `baseline_path` arrives from a model on the primary surface, and
    being inside the granted root was the only check. An audit pointed
    it at `README.md` and the file became baseline JSON — in a tool
    whose MCP description and architecture both promise five artifacts
    and "never source".

    An absent file is fine, and so is one this tool already wrote. Any
    other existing file is someone's work.
    """
    if not target.exists():
        return
    try:
        existing = json.loads(read_operator_file(target))
    except (OSError, ValueError) as unreadable:
        raise PathNotAllowed(
            f"{target} exists and is not a readable baseline "
            f"({unreadable}); refusing to overwrite it."
        ) from unreadable
    if not (isinstance(existing, dict) and "identities" in existing):
        raise PathNotAllowed(
            f"{target} exists and is not a baseline; refusing to "
            "overwrite it. Choose a path that is absent or holds a "
            "baseline this tool wrote."
        )


def _baseline_workflow(report: dict[str, Any], root: Path,
                       baseline_path: str | None,
                       write: bool) -> list[str] | None:
    """D7: write and/or consult a baseline inside the repository boundary.

    The default location is a standing answer like the history file:
    once a baseline exists there, every later call reports what is new
    against it. ``None`` return means no baseline is in play, and the
    result omits ``new_findings`` rather than publishing an empty claim.
    Suppression never touches ``gate_passed`` — hard gates stay hard.
    """
    from .baseline import findings_not_in_baseline
    from .baseline import write_baseline as write_baseline_file

    # `repository_path`, not `_resolved`, so the baseline write is bounded
    # by exactly the guard the history write already had. `_resolved`
    # resolves and this then bounded the resolved path, so an inward
    # `.maintainability -> src` symlink kept the target inside the root and
    # the write landed in source -- the D34 escape history refused and
    # baseline did not (audit of `e88b429`). `repository_path` refuses a
    # symlink anywhere on the route and keeps the same boundary check.
    target = repository_path(root, baseline_path, str(DEFAULT_BASELINE_PATH))
    if write:
        _refuse_clobbering_non_baseline(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        write_baseline_file(str(target), report)
    if not target.is_file():
        return None
    return sorted(
        identity.fingerprint
        for identity in findings_not_in_baseline(report, str(target), root)
    )


def record_scan_and_attach(report: dict[str, Any], config: dict[str, Any],
                           history_path: Path, root: Path, *,
                           record: bool, want_targets: bool) -> None:
    """The loop's honest ordering, shared by both entry points (audit H1).

    The current scan closes recurrence *before* advice is derived: the
    in-memory record joins the stored series for the views, so a second
    return escalates on this very report; the prompt then withholds the
    candidate; and only what the prompt actually asks is recorded as
    targeted. Append-only holds — the record is appended once, complete.
    ``want_targets`` is False on the CLI path when no prompt artifact
    was requested: advice never delivered is never remembered as given.
    """
    from dataclasses import replace

    pending = record_of(
        report, config, running_version(), CALIBRATION_C,
        tuple(sorted(finding_fingerprints(report))))
    attach_history_views(report, history_path, root,
                         pending=pending if record else None)
    targeted = prompt_targets(report) if want_targets else ()
    if record:
        append_scan(history_path, replace(pending, targeted=targeted))


def attach_history_views(report: dict[str, Any], history_path: Path,
                         root: Path, pending: Any = None) -> None:
    """The durable series, read back into the report — one reader, two doors.

    The CLI and the MCP tool both call this, so the two entry points can
    never disagree about what one history file says. One report per
    segment, never one across them: the comparability gate ran first, so
    nothing here is computed over a change in the instrument. `root`
    carries git's rename evidence into the escalation matching (ADR 009).
    """
    records = read_history(history_path)
    if pending is not None:
        records = [*records, pending]
    series = segments(records)
    report["scan_history"] = [trend_report(segment) for segment in series]
    report["design_review_candidates"] = (
        escalations(series[-1], Path(root)) if series else []
    )

"""Shared helpers for the computed-expectation tests (Decision 19).

One copy for the Python and the JavaScript/TypeScript test files, so the two
cannot drift apart in how they build a report or read its findings.
"""
from __future__ import annotations

import copy
from pathlib import Path


def report_of(tmp_path: Path, files: dict[str, str]) -> dict:
    """Write `files` under a fresh tree and build its report without analyzers."""
    from maintainability_audit.config import load_config
    from maintainability_audit.report import build_report

    root = tmp_path / "tree"
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return build_report(root, copy.deepcopy(load_config(None)), run_analyzers=False)


def computed_of(report: dict) -> set[tuple[str, int]]:
    """The (path, line) of every computed-expectation finding."""
    return {(item["path"], item["line"]) for item in report["test_honesty"]["computed_expected"]}

"""This repository's self-audit does not grade tools/experiments.

Experiments are one-off measurement scripts kept for the record, not shipped
code: their findings held up a merge (#330) without saying anything about the
product. Decided 2026-12-05.
"""
from __future__ import annotations

import json
from pathlib import Path

from maintainability_audit.metrics import is_excluded

ROOT = Path(__file__).resolve().parents[1]


def _patterns() -> list[str]:
    config = json.loads((ROOT / "maintainability-agent.json").read_text(encoding="utf-8"))
    return config["paths"]["exclude_patterns"]


def test_every_experiment_file_is_excluded_from_the_self_audit() -> None:
    experiments = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "tools" / "experiments").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )
    assert experiments, "no experiment files found, so this asserts nothing"
    kept = [rel for rel in experiments if not is_excluded(rel, _patterns())]
    assert not kept, f"experiment files the self-audit still grades: {kept}"


def test_the_rest_of_tools_is_still_audited() -> None:
    assert not is_excluded("tools/affected_tests.py", _patterns())
    assert not is_excluded("tools/calibration/measure.py", _patterns())

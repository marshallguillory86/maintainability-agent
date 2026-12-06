"""Covers existing behaviour: the rest of tools/ was always audited.

This guards the tools/experiments exclusion from growing to cover it.
"""
from __future__ import annotations

import json
from pathlib import Path

from maintainability_audit.metrics import is_excluded

ROOT = Path(__file__).resolve().parents[1]


def _patterns() -> list[str]:
    config = json.loads((ROOT / "maintainability-agent.json").read_text(encoding="utf-8"))
    return config["paths"]["exclude_patterns"]


def test_the_rest_of_tools_is_still_audited() -> None:
    assert not is_excluded("tools/affected_tests.py", _patterns())
    assert not is_excluded("tools/calibration/measure.py", _patterns())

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
    """Every Python file under tools/, outside tools/experiments, is graded."""
    sources = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "tools").rglob("*.py")
        if "experiments" not in p.relative_to(ROOT / "tools").parts[:1]
        and "__pycache__" not in p.parts
    )
    assert "tools/affected_tests.py" in sources, "the population lost a known tool"
    excluded = [rel for rel in sources if is_excluded(rel, _patterns())]
    assert not excluded, f"tools the self-audit no longer grades: {excluded}"

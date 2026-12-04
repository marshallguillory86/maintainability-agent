"""Red tests for disclosing bounded display lists."""
from __future__ import annotations

import re
from pathlib import Path

from test_no_silent_truncation_machine import _fixture_repo, _report

from maintainability_audit._config_defaults import DEFAULT_CONFIG
from maintainability_audit.prompts import render_ai_prompt
from maintainability_audit.renderers import render_html, render_markdown, render_pr_comment


def test_display_surfaces_disclose_each_bound(tmp_path: Path) -> None:
    report = _report(_fixture_repo(tmp_path / "repo"))

    assert "Showing 50 of 60" in render_markdown(report)
    assert "Showing 100 of 110" in render_markdown(report)
    assert "Top 5 of 60" in render_pr_comment(report)
    assert "Showing 10 of 60" in render_ai_prompt(report)
    assert "Showing 50 of 60" in render_html(report, [])


def test_shipped_silent_truncation_pattern_only_flags_return_cuts() -> None:
    pattern = next(item["pattern"] for item in DEFAULT_CONFIG["risk_patterns"]
                   if item["name"] == "silent-truncation")

    assert re.search(pattern, "    return [asdict(metric) for metric in flagged[:50]]")
    assert re.search(pattern, "    return findings[:40]")
    assert not re.search(pattern, "    return findings[:limit]")
    assert not re.search(pattern, "    return x[:5]")
    assert not re.search(pattern, "    shown = flagged[:50]")


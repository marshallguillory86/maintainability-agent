"""Characterize the analyzer row emitted by the calibration script.

Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "calibration"))

import measure  # noqa: E402

from maintainability_audit._analysis import Analysis, ToolCoverage  # noqa: E402


def test_error_without_a_contributing_tool_is_reported(monkeypatch, tmp_path: Path) -> None:
    """The error branch preserves the analyzer failure for calibration."""
    analysis = Analysis(
        coverage=[ToolCoverage(slug="lizard", outcome="not-installed")],
        error="pool unavailable",
    )
    monkeypatch.setattr(measure, "analyze", lambda path, config: analysis)

    assert measure._analyzer_row(tmp_path, {"thresholds": {}}) == (
        None,
        None,
        {"error": "pool unavailable"},
    )


def test_success_row_contains_coverage_and_pressure_values(monkeypatch, tmp_path: Path) -> None:
    """The successful row records coverage and passes through both pressures."""
    analysis = Analysis(
        coverage=[
            ToolCoverage(slug="radon", outcome="ran", version=None),
            ToolCoverage(slug="lizard", outcome="ran", version="1.2.3"),
            ToolCoverage(slug="mypy", outcome="failed"),
            ToolCoverage(slug="pylint", outcome="not-applicable"),
        ]
    )
    analysis.gaps = lambda: ["go"]
    analysis.single_source_concerns = lambda: ["complexity"]
    monkeypatch.setattr(measure, "analyze", lambda path, config: analysis)
    monkeypatch.setattr(measure, "analyzer_pressures", lambda readings, thresholds: {"all": 0.25})
    monkeypatch.setattr(
        measure,
        "analyzer_production_pressures",
        lambda readings, thresholds: {"production": 0.5},
    )

    pressures, production, coverage = measure._analyzer_row(tmp_path, {"thresholds": {}})

    assert pressures == {"all": 0.25}
    assert production == {"production": 0.5}
    assert coverage == {
        "tools": ["lizard", "radon"],
        "versions": {"lizard": "1.2.3"},
        "unexamined": ["go"],
        "single_source": ["complexity"],
        "did_not_contribute": {"mypy": "failed"},
    }

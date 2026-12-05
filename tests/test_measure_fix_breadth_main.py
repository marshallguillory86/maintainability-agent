"""Characterize the fix-breadth command's refusal, reports, and JSON.

Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "calibration" / "measure_fix_breadth.py"
SPEC = importlib.util.spec_from_file_location("measure_fix_breadth_main", TOOL)
measure_fix_breadth = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(measure_fix_breadth)


def _cohort(path: Path, label: str, names: list[str]) -> None:
    path.write_text(
        json.dumps({"cohort": label, "repos": [{"name": name} for name in names]}),
        encoding="utf-8",
    )


def _entry(name: str, declarations: int, value: float) -> dict:
    return {
        "repo": name,
        "pinned_commit": "abc",
        "history_commits": 10,
        "declarations": declarations,
        "fix_commits": 5,
        "median_files_per_fix": value,
        "median_lines_per_fix": value + 1,
        "broad_fix_share": value / 10,
    }


def test_cache_refusal_exit_code_is_returned(monkeypatch, tmp_path: Path) -> None:
    """The main command preserves the cache gate's refusal code."""
    ai = tmp_path / "ai.json"
    human = tmp_path / "human.json"
    _cohort(ai, "ai", [])
    _cohort(human, "human", [])
    monkeypatch.setattr(measure_fix_breadth, "_cache_matches_the_pin", lambda *args: 7)
    monkeypatch.setattr(sys, "argv", [
        "measure_fix_breadth.py", str(ai), str(human), "--cache-dir", str(tmp_path),
    ])

    assert measure_fix_breadth.main() == 7


def test_success_prints_tables_and_writes_comparisons(monkeypatch, tmp_path: Path, capsys) -> None:
    """A successful run prints both streams and stores all result sections."""
    ai = tmp_path / "ai.json"
    human = tmp_path / "human.json"
    out = tmp_path / "breadth.json"
    _cohort(ai, "ai", ["a1", "a2", "a3"])
    _cohort(human, "human", ["h1", "h2", "h3"])
    values = {"a1": (10, 0.1), "a2": (20, 0.2), "a3": (30, 0.3),
              "h1": (15, 0.4), "h2": (25, 0.5), "h3": (35, 0.6)}
    monkeypatch.setattr(measure_fix_breadth, "_cache_matches_the_pin", lambda *args: 0)
    monkeypatch.setattr(
        measure_fix_breadth,
        "measure",
        lambda repo, cache: _entry(repo["name"], *values[repo["name"]]),
    )
    monkeypatch.setattr(sys, "argv", [
        "measure_fix_breadth.py", str(ai), str(human), "--cache-dir", str(tmp_path),
        "--out", str(out),
    ])

    assert measure_fix_breadth.main() == 0
    captured = capsys.readouterr()
    assert "metric" in captured.out
    assert "median_files_per_fix" in captured.out
    assert "ai: 3/3 repos with enough fix history" in captured.err
    assert "human: 3/3 repos with enough fix history" in captured.err
    written = json.loads(out.read_text(encoding="utf-8"))
    assert set(written["cohorts"]) == {"ai", "human"}
    assert set(written["comparisons"]) == set(measure_fix_breadth.METRICS)
    assert written["banded"]["declaration_range"] == [15, 30]

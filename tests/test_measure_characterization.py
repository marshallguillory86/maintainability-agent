"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`tools/calibration/measure.py:measure` builds the row every calibration
constant is derived from. These tests hold its exact keys, their order
(the order measurements.json is written in) and both branches, so splitting
it into helpers cannot move a field.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "calibration" / "measure.py"

BASE_KEYS = [
    "repo",
    "pinned_commit",
    "tool_version",
    "scanner_fingerprint",
    "files",
    "declarations",
    "dimensions",
    "evidence",
    "analyzer_dimensions",
    "analyzer_production_dimensions",
    "analyzer_coverage",
]


def _load():
    spec = importlib.util.spec_from_file_location("measure_characterization", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def module():
    return _load()


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    root = tmp_path / "tiny"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / "README.md").write_text("# tiny\n", encoding="utf-8")
    (root / "m.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    return root


def test_built_in_row_has_every_key_in_order(module, tree: Path) -> None:
    row = module.measure(tree, {"name": "tiny", "commit": "c" * 40})

    assert list(row) == BASE_KEYS
    assert row["repo"] == "tiny"
    assert row["pinned_commit"] == "c" * 40
    assert row["tool_version"] == module.running_version()
    assert row["scanner_fingerprint"] == module.scanner_fingerprint()
    assert row["files"] == 2  # m.py and README.md
    assert row["declarations"] >= 1
    assert isinstance(row["dimensions"], dict)
    assert row["dimensions"]
    assert list(row["evidence"]) == list(module.EVIDENCE_KEYS)
    assert row["evidence"]["has_readme"] is True
    assert row["analyzer_dimensions"] is None
    assert row["analyzer_production_dimensions"] is None
    assert row["analyzer_coverage"] is None


def test_missing_commit_is_recorded_as_none(module, tree: Path) -> None:
    row = module.measure(tree, {"name": "tiny"})

    assert row["pinned_commit"] is None


def test_analyzer_row_takes_published_pressures_and_coverage(
    module, tree: Path, monkeypatch
) -> None:
    real_build = module.build_report
    published = {"all_code": {"declarations": 0.5}, "production": {"declarations": 0.25}}
    coverage = {"tools": ["lizard"], "versions": {"lizard": "1"}}
    seen: dict = {}

    def build(path, config):
        report = real_build(path, config)
        report["analyzer_pressures"] = published
        return report

    def analyzer_row(path, config):
        seen["path"] = path
        seen["config"] = config
        return {"ignored": 1.0}, {"ignored": 2.0}, coverage

    monkeypatch.setattr(module, "build_report", build)
    monkeypatch.setattr(module, "_analyzer_row", analyzer_row)

    row = module.measure(tree, {"name": "tiny", "commit": "c"}, with_analyzers=True)

    assert list(row) == [*BASE_KEYS, "production_dimensions"]
    assert row["analyzer_dimensions"] == {"declarations": 0.5}
    assert row["analyzer_production_dimensions"] == {"declarations": 0.25}
    assert row["analyzer_coverage"] is coverage
    assert isinstance(row["production_dimensions"], dict)
    assert seen["path"] == tree
    assert "thresholds" in seen["config"]


def test_analyzer_row_without_published_pressures_is_none(
    module, tree: Path, monkeypatch
) -> None:
    real_build = module.build_report

    def build(path, config):
        report = real_build(path, config)
        report.pop("analyzer_pressures", None)
        return report

    monkeypatch.setattr(module, "build_report", build)
    monkeypatch.setattr(
        module, "_analyzer_row", lambda path, config: (None, None, {"error": "x"})
    )

    row = module.measure(tree, {"name": "tiny", "commit": "c"}, with_analyzers=True)

    assert row["analyzer_dimensions"] is None
    assert row["analyzer_production_dimensions"] is None
    assert row["analyzer_coverage"] == {"error": "x"}
    assert "production_dimensions" in row

"""Characterize the cohort calibration command's CLI and report outputs.

Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "calibration" / "measure_cohorts.py"
SPEC = importlib.util.spec_from_file_location("measure_cohorts_main", TOOL)
measure_cohorts = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(measure_cohorts)


def _cohort(path: Path, label: str, names: list[str]) -> None:
    path.write_text(
        json.dumps({"cohort": label, "repos": [{"name": name} for name in names]}),
        encoding="utf-8",
    )


def _entry(name: str, offset: float) -> dict:
    return {
        "repo": name,
        "score": 7.5,
        "near_duplicate_rate": offset,
        "dead_code_rate": offset + 0.01,
        "file_failure_rate": offset + 0.02,
        "function_failure_rate": offset + 0.03,
        "duplicate_block_rate": offset + 0.04,
    }


def test_baseline_must_be_one_of_the_cohort_labels(monkeypatch, tmp_path: Path, capsys) -> None:
    """An unknown baseline fails before any repository is measured."""
    source = tmp_path / "human.json"
    _cohort(source, "human", ["h1"])
    called = []
    monkeypatch.setattr(measure_cohorts, "clone", lambda *args: called.append(args))
    monkeypatch.setattr(sys, "argv", ["measure_cohorts.py", str(source), "--baseline", "ai"])

    assert measure_cohorts.main() == 1
    assert called == []
    assert "baseline 'ai' is not among the cohorts ['human']" in capsys.readouterr().out


def test_no_measured_repositories_exits_one(monkeypatch, tmp_path: Path, capsys) -> None:
    """A run with no usable repositories is an unsuccessful measurement."""
    source = tmp_path / "human.json"
    _cohort(source, "human", ["h1"])
    monkeypatch.setattr(measure_cohorts, "clone", lambda *args: None)
    monkeypatch.setattr(sys, "argv", ["measure_cohorts.py", str(source)])

    assert measure_cohorts.main() == 1
    assert "no repos could be measured (network unavailable?)" in capsys.readouterr().out


def test_success_includes_corpus_prints_comparison_and_writes_json(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    """A successful run reports cohorts, comparisons, and persisted summaries."""
    human = tmp_path / "human.json"
    ai = tmp_path / "ai.json"
    corpus = tmp_path / "corpus.json"
    out = tmp_path / "out.json"
    _cohort(human, "human", ["h1", "h2", "h3"])
    _cohort(ai, "ai", ["a1", "a2", "a3"])
    _cohort(corpus, "corpus", ["c1", "c2", "c3"])
    monkeypatch.setattr(measure_cohorts, "CORPUS", corpus)
    monkeypatch.setattr(measure_cohorts, "clone", lambda repo, cache: cache / repo["name"])
    monkeypatch.setattr(
        measure_cohorts,
        "measure",
        lambda path, name: _entry(name, {"h1": 0.1, "h2": 0.2, "h3": 0.3,
                                         "a1": 0.4, "a2": 0.5, "a3": 0.6,
                                         "c1": 0.7, "c2": 0.8, "c3": 0.9}[name]),
    )
    monkeypatch.setattr(sys, "argv", [
        "measure_cohorts.py", str(human), str(ai), "--include-corpus", "--baseline", "human",
        "--out", str(out), "--cache-dir", str(tmp_path / "cache"),
    ])

    assert measure_cohorts.main() == 0
    stdout = capsys.readouterr().out
    assert "near_duplicate_rate" in stdout
    assert "ai vs human (Mann-Whitney, normal approximation)" in stdout
    assert "wrote " + str(out) in stdout
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["baseline"] == "human"
    assert set(written["cohorts"]) == {"human", "ai", "corpus"}
    assert set(written["comparisons"]) == {"ai_vs_human", "corpus_vs_human"}
    assert written["cohorts"]["human"]["summary"]["near_duplicate_rate"]["n"] == 3

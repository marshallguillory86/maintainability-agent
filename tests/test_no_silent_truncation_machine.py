"""Red tests for preserving the complete machine-facing finding population."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from maintainability_audit.cli import build_report, load_config, report_to_sarif


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _config() -> dict:
    config = copy.deepcopy(load_config(None))
    config["thresholds"].update({
        "max_function_lines": 1,
        "warn_function_lines": 0,
        "max_file_lines": 10,
        "warn_file_lines": 9,
    })
    config["risk_patterns"] = [{
        "name": "fixture-risk",
        "pattern": r"TRUNCATION_RISK",
        "extensions": [".py"],
    }]
    return config


def _fixture_repo(root: Path) -> Path:
    root.mkdir()
    _write(root / "README.md", "# fixture\n")
    for index in range(60):
        _write(root / f"function_{index:02d}.py", f"def function_{index:02d}():\n    return {index}\n")
    for index in range(30):
        body = "\n".join(f"value_{index}_{line} = {line}" for line in range(11))
        _write(root / f"large_{index:02d}.py", body + "\n")
    for index in range(110):
        _write(root / f"risk_{index:03d}.py", f"TRUNCATION_RISK_{index}\nvalue = {index}\n")
    return root


def _report(root: Path) -> dict:
    return build_report(root, _config(), run_analyzers=False)


def test_machine_sarif_keeps_every_finding(tmp_path: Path) -> None:
    report = _report(_fixture_repo(tmp_path / "repo"))
    results = report_to_sarif(report)["runs"][0]["results"]

    assert sum(result["ruleId"] == "maintainability.function_hotspot" for result in results) == 60
    assert sum(result["ruleId"] == "maintainability.file_size" for result in results) == 30
    assert sum(result["ruleId"].startswith("maintainability.risk.fixture-risk") for result in results) == 110


def test_machine_baseline_and_fail_on_new_keep_the_tail(tmp_path: Path) -> None:
    root = _fixture_repo(tmp_path / "repo")
    baseline_path = tmp_path / "baseline.json"
    report = _report(root)

    from maintainability_audit._gates import audit_exit_code
    from maintainability_audit.baseline import findings_not_in_baseline, write_baseline

    write_baseline(str(baseline_path), report)
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    assert len([item for item in baseline["identities"] if item["kind"] == "declaration"]) == 60
    assert len([item for item in baseline["identities"] if item["kind"] == "file"]) == 30
    assert len([item for item in baseline["identities"] if item["kind"] == "risk"]) == 110

    _write(root / "zz_last.py", "def tail_function():\n    return 0\n")
    changed = _report(root)
    new = findings_not_in_baseline(changed, str(baseline_path), root)
    assert {identity.name for identity in new} == {"tail_function"}
    args = argparse.Namespace(
        fail_on_new=True, baseline=str(baseline_path), fail_on_gate=False,
        fail_on_out_of_scope=False, conformance=None, ask=None,
        fail_on_regression=False, transformation=None,
    )
    assert audit_exit_code(args, changed) == 1


def test_score_and_summary_match_current_golden(tmp_path: Path, real_population_floors) -> None:
    report = _report(_fixture_repo(tmp_path / "repo"))
    golden = json.loads((Path(__file__).parent / "fixtures" / "no_silent_truncation_score.json").read_text())

    assert json.dumps(report["score"], sort_keys=True) == golden["score"]
    assert report["summary"] == golden["summary"]

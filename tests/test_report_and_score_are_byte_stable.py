"""Characterize the current report and score serialization contracts.

Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from maintainability_audit.config import load_config
from maintainability_audit.report import build_report
from maintainability_audit.scoring import score_report

ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
GOLDEN = Path(__file__).parent / "fixtures" / "report_score_golden.json"


def _git(root: Path, *args: str, env: dict[str, str] | None = None) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, env=env)


def _tangled_source() -> str:
    """Build the intentionally tangled source without duplicating its branches."""
    lines = ["def tangled(value):"]
    for value in range(16):
        lines.extend((f"    if value == {value}:", f"        return {value}"))
    lines.append("    return -1")
    return "\n".join(lines) + "\n"


def _duplicate_source(function_name: str) -> str:
    """Build either duplicate function while preserving its historical bytes."""
    names = (
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
        "thirteen",
    )
    lines = [f"def {function_name}(value):"]
    previous = "value"
    for number, name in enumerate(names, 1):
        current = f"step_{name}"
        lines.append(f"    {current} = {previous} + {number}")
        previous = current
    lines.extend((f"    return {previous}", ""))
    return "\n".join(lines)


def _write_fixture_sources(root: Path) -> None:
    """Write the source files used by the characterization repository."""
    (root / "README.md").write_text("# Characterization repository\n", encoding="utf-8")
    (root / "package.py").write_text(_tangled_source(), encoding="utf-8")
    (root / "duplicate_a.py").write_text(_duplicate_source("first"), encoding="utf-8")
    (root / "duplicate_b.py").write_text(_duplicate_source("second"), encoding="utf-8")


def _write_fixture_test(root: Path) -> None:
    """Write the test source used by the characterization repository."""
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_package.py").write_text(
        """from package import tangled


def test_tangled_default():
    assert tangled(99) == -1
""",
        encoding="utf-8",
    )


def _fixed_repository(root: Path) -> Path:
    """Create the small committed repository used as the characterization input."""
    root.mkdir()
    _write_fixture_sources(root)
    _write_fixture_test(root)

    _git(root, "init", "-q", "-b", "main")
    commit_env = os.environ.copy()
    commit_env.update(
        {
            "GIT_AUTHOR_NAME": "Characterization Author",
            "GIT_AUTHOR_EMAIL": "characterization.author@example.test",
            "GIT_COMMITTER_NAME": "Characterization Committer",
            "GIT_COMMITTER_EMAIL": "characterization.committer@example.test",
            "GIT_AUTHOR_DATE": "2001-02-03T04:05:06Z",
            "GIT_COMMITTER_DATE": "2001-02-03T04:05:06Z",
        }
    )
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "fixed characterization input", env=commit_env)
    return root


_VOLATILE_KEYS = {"generated_at", "git_status_short", "seconds", "duration"}
_VOLATILE_SUFFIXES = ("_seconds", "_duration")


def _is_volatile_field(key: str) -> bool:
    """Identify report fields whose values belong to the current run."""
    return key in _VOLATILE_KEYS or key.endswith(_VOLATILE_SUFFIXES)


def _normalise_string(value: str, root: Path) -> str:
    """Remove presentation paint and host-specific paths from report text."""
    value = value.replace(sys.executable, "<python>")
    return ANSI_ESCAPE.sub("", value.replace(str(root), "<repository-root>"))


def _normalise_volatile(report: object, root: Path, field: str = "") -> object:
    """Keep stable structure while replacing values that belong to one run.

    The absolute root varies because pytest creates each repository under a
    different temporary directory. ``generated_at`` varies because it records
    the time of the audit. ``git_status_short`` is a process/worktree probe,
    so it is normalized even though this fixture starts clean. Analyzer and
    other per-run timing fields vary with machine load. ANSI escapes are
    presentation paint and do not change the report's semantic text.
    ``sys.executable`` varies because CI and local virtual environments use
    different absolute interpreter paths and usernames.
    """
    if isinstance(report, dict):
        return {
            key: "<volatile>" if _is_volatile_field(key) else _normalise_volatile(value, root, key)
            for key, value in report.items()
        }
    if isinstance(report, list):
        return [_normalise_volatile(value, root) for value in report]
    if isinstance(report, tuple):
        return tuple(_normalise_volatile(value, root) for value in report)
    if isinstance(report, str):
        return _normalise_string(report, root)
    return report


def _serialised_values(report: dict, root: Path) -> tuple[str, str]:
    normalised = _normalise_volatile(report, root)
    return (
        json.dumps(report["score"], indent=2, default=str),
        json.dumps(normalised, indent=2, default=str),
    )


def _golden_values(report: dict, root: Path) -> tuple[str, str]:
    if os.environ.get("MA_REGENERATE_GOLDEN") == "1":
        score_text, report_text = _serialised_values(report, root)
        GOLDEN.write_text(
            json.dumps({"score": score_text, "report": report_text}, indent=2) + "\n",
            encoding="utf-8",
        )
        return score_text, report_text
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    return golden["score"], golden["report"]


def test_report_and_score_match_current_golden(tmp_path: Path) -> None:
    """Pin both byte-level score output and the complete normalized report."""
    root = _fixed_repository(tmp_path / "input")
    report = build_report(root, load_config(None), run_analyzers=False)

    score_text, report_text = _serialised_values(report, root)
    golden_score, golden_report = _golden_values(report, root)

    assert score_text == golden_score
    assert report_text == golden_report


def test_score_report_reproduces_the_embedded_score_byte_for_byte(tmp_path: Path) -> None:
    """Pin the direct scorer against the score embedded by build_report."""
    root = _fixed_repository(tmp_path / "input")
    report = build_report(root, load_config(None), run_analyzers=False)

    assert json.dumps(score_report(report), indent=2, default=str) == json.dumps(
        report["score"], indent=2, default=str
    )

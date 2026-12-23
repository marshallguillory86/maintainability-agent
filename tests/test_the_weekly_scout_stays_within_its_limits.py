"""The weekly scout reads, and files at most one issue. Nothing else.

It is a language model run on a schedule in a public repository, so what it may
do is held by the compiled workflow, not by the wording of its prompt.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
SOURCE = WORKFLOWS / "weekly-improvement-scout.md"
COMPILED = WORKFLOWS / "weekly-improvement-scout.lock.yml"


def _jobs() -> dict:
    jobs = yaml.safe_load(COMPILED.read_text(encoding="utf-8"))["jobs"]
    assert "agent" in jobs, "the job that runs the model is gone; read this test again"
    return jobs


def test_the_model_has_no_write_access() -> None:
    assert "write" not in _jobs()["agent"]["permissions"].values()


def test_the_only_thing_any_job_may_change_is_an_issue() -> None:
    writes = {scope for job in _jobs().values() for scope, level in (job.get("permissions") or {}).items()
              if level == "write"}
    assert writes <= {"issues", "id-token"}


def test_it_files_one_issue_at_most_and_none_about_itself() -> None:
    text = COMPILED.read_text(encoding="utf-8")
    configs = [json.loads(json.loads(f'"{raw}"')) for raw in re.findall(
        r'GH_AW_SAFE_OUTPUTS_(?:HANDLER_)?CONFIG: "((?:[^"\\]|\\.)*)"', text)]
    assert configs, "no output limits were read"
    for config in configs:
        assert config["create_issue"]["max"] == 1
        assert "create_report_incomplete_issue" not in config
    for flag in ("FAILURE_REPORT_AS_ISSUE", "MISSING_TOOL_CREATE_ISSUE", "REPORT_INCOMPLETE_CREATE_ISSUE"):
        assert f'GH_AW_{flag}: "true"' not in text


def test_a_vulnerability_is_not_to_be_published() -> None:
    assert "SECURITY.md" in SOURCE.read_text(encoding="utf-8")

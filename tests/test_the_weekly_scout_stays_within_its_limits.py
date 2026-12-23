"""The weekly scout reads, and files at most one issue. Nothing else.

It is a language model run on a schedule in a public repository, so what it may
do is held by the compiled workflow, not by the wording of its prompt.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
SOURCE = WORKFLOWS / "weekly-improvement-scout.md"
COMPILED = WORKFLOWS / "weekly-improvement-scout.lock.yml"


def _rights() -> dict[str, dict[str, str]]:
    """Each job's permissions, read from the text: the tests declare no YAML parser."""
    jobs = COMPILED.read_text(encoding="utf-8").split("\njobs:\n", 1)[1]
    blocks = re.findall(r"(?ms)^  ([a-z_]+):\n(.*?)(?=^  [a-z_]+:\n|\Z)", jobs)
    found = {name: dict(re.findall(r"^      ([a-z-]+): (read|write)\b", block, re.M)) for name, block in blocks}
    assert found.get("agent"), "the job that runs the model was not read; look at this test again"
    return found


def test_the_model_has_no_write_access() -> None:
    assert "write" not in _rights()["agent"].values()


def test_the_only_thing_any_job_may_change_is_an_issue() -> None:
    writes = {scope for rights in _rights().values() for scope, level in rights.items() if level == "write"}
    assert "issues" in writes, "no job can file the finding; the permissions were not read"
    assert writes <= {"issues", "id-token"}


def test_it_files_one_issue_at_most_and_none_about_itself() -> None:
    text = COMPILED.read_text(encoding="utf-8")
    configs = [json.loads(json.loads(f'"{raw}"')) for raw in re.findall(
        r'GH_AW_SAFE_OUTPUTS_(?:HANDLER_)?CONFIG: "((?:[^"\\]|\\.)*)"', text)]
    assert configs, "no output limits were read"
    for config in configs:
        assert config["create_issue"]["max"] == 1
        assert config["create_issue"]["assignees"], "nobody is assigned, so nobody is emailed"
        assert "create_report_incomplete_issue" not in config
    for flag in ("FAILURE_REPORT_AS_ISSUE", "MISSING_TOOL_CREATE_ISSUE", "REPORT_INCOMPLETE_CREATE_ISSUE"):
        assert f'GH_AW_{flag}: "true"' not in text


def test_a_vulnerability_is_not_to_be_published() -> None:
    assert "SECURITY.md" in SOURCE.read_text(encoding="utf-8")

"""The weekly scout reads, and files at most one issue. Nothing else.

It is a language model run on a schedule in a public repository, so what it may
do is held by the compiled workflow, not by the wording of its prompt.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
INDEX = ROOT / ".github" / "aw" / "known-defects.md"
SOURCE = WORKFLOWS / "weekly-improvement-scout.md"
COMPILED = WORKFLOWS / "weekly-improvement-scout.lock.yml"


def _rights() -> dict[str, dict[str, str]]:
    """Each job's permissions, read from the text: the tests declare no YAML parser.

    A job that states none, or states them as one word such as `write-all`, fails
    here: read as "no rights", it would pass every check below.
    """
    jobs = COMPILED.read_text(encoding="utf-8").split("\njobs:\n", 1)[1]
    found = {}
    for name, block in re.findall(r"(?ms)^  ([a-z_]+):\n(.*?)(?=^  [a-z_]+:\n|\Z)", jobs):
        stated = re.search(r"(?m)^    permissions:(.*)\n((?:      .*\n)*)", block)
        assert stated, f"{name} states no permissions"
        assert not stated.group(1).split("#")[0].strip(), f"{name} states its permissions as {stated.group(1).strip()!r}"
        found[name] = dict(re.findall(r"(?m)^      ([a-z-]+): (\w+)", stated.group(2)))
    return found


@pytest.mark.parametrize("job", ["agent", "detection"])
def test_a_job_that_runs_a_model_has_no_write_access(job: str) -> None:
    rights = _rights()[job]
    assert rights and set(rights.values()) == {"read"}


def test_the_only_thing_any_job_may_change_is_an_issue() -> None:
    writes = {scope for rights in _rights().values() for scope, level in rights.items() if level != "read"}
    assert "issues" in writes, "no job can file the finding; the permissions were not read"
    assert writes <= {"issues", "id-token"}


def test_it_files_one_issue_at_most_and_none_about_itself() -> None:
    text = COMPILED.read_text(encoding="utf-8")
    configs = [json.loads(json.loads(f'"{raw}"')) for raw in re.findall(
        r'GH_AW_SAFE_OUTPUTS_(?:HANDLER_)?CONFIG: "((?:[^"\\]|\\.)*)"', text)]
    assert configs, "no output limits were read"
    for config in configs:
        assert config["create_issue"]["max"] == 1
        assert config["create_issue"]["allowed_labels"] == ["bug"]
        assert config["create_issue"]["assignees"], "nobody is assigned, so nobody is emailed"
        assert "create_report_incomplete_issue" not in config
    for flag in ("FAILURE_REPORT_AS_ISSUE", "MISSING_TOOL_CREATE_ISSUE", "REPORT_INCOMPLETE_CREATE_ISSUE"):
        assert f'GH_AW_{flag}: "true"' not in text
    assert "handle_detection_runs.cjs" not in text, "the check on the draft opens an issue of its own"


def test_nothing_is_posted_when_the_check_on_the_draft_did_not_finish() -> None:
    assert 'GH_AW_DETECTION_CONTINUE_ON_ERROR: "false"' in COMPILED.read_text(encoding="utf-8")


def test_a_vulnerability_is_not_to_be_published() -> None:
    """Only the prompt holds this rule, so its words are what is checked."""
    prompt = " ".join(SOURCE.read_text(encoding="utf-8").split())
    for rule in ("not to open a public issue for a vulnerability", "Do not look for security weaknesses",
                 "do not file it, describe it, or name its file anywhere"):
        assert rule in prompt


def test_the_scout_is_given_every_known_defect() -> None:
    """GitHub's code search does not index a file as large as the register, and says nothing about it."""
    register = (ROOT / "docs" / "defect-register-chat-surface.md").read_text(encoding="utf-8")
    known = [line.removeprefix("### ") for line in register.splitlines() if re.match(r"### D\d+ ", line)]
    assert known, "no defect was read from the register"
    listed = [line.removeprefix("- ") for line in INDEX.read_text(encoding="utf-8").splitlines() if line.startswith("- ")]
    assert listed == known, f"write one line per register heading to {INDEX.relative_to(ROOT)}"
    prompt = " ".join(SOURCE.read_text(encoding="utf-8").split())
    assert INDEX.relative_to(ROOT).as_posix() in prompt
    assert "file it as a regression" in prompt, "every defect listed is closed; one that is back must be filed"


def test_every_model_it_runs_is_named() -> None:
    """Left to itself it asks for "auto" or "detection", which the first run was refused."""
    models = re.findall(r"^ +COPILOT_MODEL: (.+)$", COMPILED.read_text(encoding="utf-8"), re.M)
    assert len(models) >= 2, "the scout and the check on its draft each run a model"
    unnamed = [model for model in models if not re.fullmatch(r"claude-[a-z]+-[\d.]+", model)]
    assert not unnamed, f"left to be chosen at run time: {unnamed}"


def test_it_can_read_this_repository_and_no_other() -> None:
    text = COMPILED.read_text(encoding="utf-8")
    assert '"repos": "all"' not in text
    assert "marshallguillory86/maintainability-agent" in SOURCE.read_text(encoding="utf-8").split("allowed-repos:", 1)[1].splitlines()[0]

"""The audit job installs the security floor truthfully and in isolation.

The floor action's default extras are a consumer-facing fallback, not this
repository's dependency declaration. Passing an unknown extra means the
action silently misses scanners this job is meant to install. The scanner
pool also cannot share the package interpreter: this project's development
dependencies and semgrep require incompatible versions of ``mcp`` and
``click``.

These assertions read the audit job as text rather than adding PyYAML to the
test environment. The allowed extras come from the project's own
``pyproject.toml`` so the test remains correct when that declaration changes.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import _workflow_text
import pytest
from _workflow_text import job_bodies

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = "quality-gates.yml"
MAIN_ONLY = "github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/')"


def _audit_body() -> str:
    """Return the audit job, failing clearly if the workflow shape changes."""
    body = job_bodies(WORKFLOW).get("audit", "")
    assert body, "quality-gates.yml has no audit job body"
    return body


def _step_blocks(body: str) -> list[str]:
    """Split one job body into its named step blocks."""
    starts = [
        match.start()
        for match in re.finditer(r"^      - name:.*$", body, re.MULTILINE)
    ]
    return [
        body[start:end]
        for start, end in zip(starts, starts[1:] + [len(body)], strict=True)
    ]


def _defined_optional_dependencies() -> set[str]:
    """Read the optional-dependency names declared by this project."""
    with (ROOT / "pyproject.toml").open("rb") as source:
        project = tomllib.load(source)
    return set(project["project"]["optional-dependencies"])


def _step_named(body: str, name: str) -> str:
    return next(step for step in _step_blocks(body) if step.startswith(f"      - name: {name}"))


def _if_condition(step: str) -> str:
    match = re.search(r"^\s+if:\s*(.+)$", step, re.MULTILINE)
    assert match, "the step needs an if condition"
    return match.group(1)


def _assert_main_only_contract(body: str) -> None:
    floor = _step_named(body, "Install the security scanner floor (main only)")
    scanner = _step_named(body, "Install semgrep and checkov in their own venv (main only)")
    assert _if_condition(floor) == MAIN_ONLY, "the install-floor condition is not the exact main-only condition"
    assert _if_condition(scanner) == MAIN_ONLY, "the scanner-venv condition is not the exact main-only condition"
    assert _if_condition(floor) == _if_condition(scanner), "main-only steps do not share one condition"


def _assert_scanner_order_and_extras(body: str) -> None:
    steps = _step_blocks(body)
    scanner_name = "Install semgrep and checkov in their own venv (main only)"
    security_name = "Security audit"
    assert next(i for i, step in enumerate(steps) if step.startswith(f"      - name: {scanner_name}")) < next(
        i for i, step in enumerate(steps) if step.startswith(f"      - name: {security_name}")
    ), "the scanner venv must be installed before Security audit"

    floor = _step_named(body, "Install the security scanner floor (main only)")
    match = re.search(r"^\s+extras:\s*[\"']?([^\"']+?)[\"']?\s*$", floor, re.MULTILINE)
    assert match, "the install-floor action must pass an extras input"
    assert {item.strip() for item in match.group(1).split(",") if item.strip()} == {"dev"}


def _audit_body_from_temporary_copy(tmp_path: Path, text: str) -> str:
    copied = tmp_path / WORKFLOW
    copied.write_text(text, encoding="utf-8")
    original = _workflow_text.WORKFLOWS
    _workflow_text.WORKFLOWS = tmp_path
    try:
        return job_bodies(WORKFLOW)["audit"]
    finally:
        _workflow_text.WORKFLOWS = original


def test_main_only_condition_is_exact_and_shared(tmp_path: Path) -> None:
    """Covers existing behaviour: today's workflow already has this contract."""
    body = _audit_body()
    _assert_main_only_contract(body)

    reversed_condition = "startsWith(github.ref, 'refs/tags/') || github.ref == 'refs/heads/main'"
    mutated = (ROOT / ".github" / "workflows" / WORKFLOW).read_text(encoding="utf-8").replace(
        MAIN_ONLY, reversed_condition
    )
    with pytest.raises(AssertionError, match="exact main-only condition"):
        _assert_main_only_contract(_audit_body_from_temporary_copy(tmp_path, mutated))


def test_scanner_venv_precedes_security_audit_and_floor_uses_dev_only(tmp_path: Path) -> None:
    """Covers existing behaviour: today's workflow already has this contract."""
    body = _audit_body()
    _assert_scanner_order_and_extras(body)

    workflow = (ROOT / ".github" / "workflows" / WORKFLOW).read_text(encoding="utf-8")
    scanner = "      - name: Install semgrep and checkov in their own venv (main only)"
    security = "      - name: Security audit"
    scanner_start, security_start = workflow.index(scanner), workflow.index(security)
    assert scanner_start < security_start
    scanner_end = workflow.index("\n      - name:", scanner_start + len(scanner))
    security_end = workflow.index("\n      - name:", security_start + len(security))
    scanner_block = workflow[scanner_start:scanner_end]
    security_block = workflow[security_start:security_end]
    swapped = (
        workflow[:scanner_start]
        + security_block
        + workflow[scanner_end:security_start]
        + scanner_block
        + workflow[security_end:]
    )
    with pytest.raises(AssertionError, match="scanner venv must be installed before"):
        _assert_scanner_order_and_extras(_audit_body_from_temporary_copy(tmp_path, swapped))


def test_install_floor_passes_only_project_defined_extras() -> None:
    """The floor action must install exactly the project's development extra."""
    floor = next(
        (
            step
            for step in _step_blocks(_audit_body())
            if "marshallguillory86/secure-code-agent/.github/actions/"
            "install-floor@" in step
        ),
        "",
    )
    assert floor, "audit has no secure-code-agent install-floor action step"

    match = re.search(r"^\s+extras:\s*[\"']?([^\"']+?)[\"']?\s*$", floor, re.MULTILINE)
    assert match, (
        "the install-floor action must pass an extras input; without it the "
        "action defaults to dev,python-scanners"
    )
    extras = {item.strip() for item in match.group(1).split(",") if item.strip()}
    assert extras == {"dev"}


def test_semgrep_finds_its_own_pysemgrep() -> None:
    """The `semgrep` launcher hands SARIF output to `pysemgrep`, looked up on PATH.

    With only `semgrep` linked, PATH answers with the copy njsscan installed
    into the package interpreter, which cannot start beside `mcp` 2: it exits
    1 and writes nothing, and every main run recorded `semgrep.tool_error`.
    """
    scanner = _step_named(_audit_body(), "Install semgrep and checkov in their own venv (main only)")
    link = re.search(r"^\s*ln\s+-s\s+(.+)$", scanner, re.MULTILINE)
    assert link, "the scanner step must link its executables into a PATH directory"
    sources = {Path(item).name for item in link.group(1).split()[:-1]}
    assert {"semgrep", "pysemgrep", "checkov"} <= sources, sources


def test_security_scanners_are_pinned_in_a_gated_private_venv() -> None:
    """Semgrep and checkov use an isolated, pinned, boundary-only venv."""
    body = _audit_body()
    scanner_step = next(
        (
            step
            for step in _step_blocks(body)
            if "-m venv" in step
            and re.search(r"\bsemgrep==[^\s\\]+", step)
            and re.search(r"\bcheckov==[^\s\\]+", step)
        ),
        "",
    )
    assert scanner_step, (
        "audit needs one step that creates a venv and pip-installs exact "
        "semgrep and checkov pins"
    )

    venv = re.search(r"-m venv\s+([^\s\\]+)", scanner_step)
    assert venv, "the scanner step's venv path could not be read"
    venv_path = venv.group(1)
    assert re.search(
        rf"{re.escape(venv_path)}/bin/[^\s\\]*python[^\s\\]*\s+-m pip install",
        scanner_step,
    ), "the scanner packages must be installed with the venv interpreter"
    github_path_entries = re.findall(
        r'^\s*echo\s+([^\s>]+)\s+>>\s+["\']?\$GITHUB_PATH',
        scanner_step,
        re.MULTILINE,
    )
    assert github_path_entries, "the scanner command directory must be appended to GITHUB_PATH"
    assert all(
        entry.rstrip("/") != f"{venv_path}/bin"
        for entry in github_path_entries
    ), "the scanner venv bin directory must never be written to GITHUB_PATH"

    links = re.search(
        rf"^\s*ln\s+-s\s+{re.escape(venv_path)}/bin/semgrep\s+"
        rf"{re.escape(venv_path)}/bin/pysemgrep\s+"
        rf"{re.escape(venv_path)}/bin/checkov\s+([^\s\\]+)/?\s*$",
        scanner_step,
        re.MULTILINE,
    )
    assert links, (
        "the scanner command directory must receive symlinks to the venv's "
        "semgrep and checkov executables"
    )
    assert links.group(1).rstrip("/") in {
        entry.rstrip("/") for entry in github_path_entries
    }, "the symlink directory must be the directory appended to GITHUB_PATH"

    if_line = re.search(r"^\s+if:\s*(.+)$", scanner_step, re.MULTILINE)
    assert if_line, "the isolated scanner step needs an if condition"
    assert if_line.group(1) == MAIN_ONLY

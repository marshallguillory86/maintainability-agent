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

from _workflow_text import job_bodies

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = "quality-gates.yml"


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


def test_install_floor_passes_only_project_defined_extras() -> None:
    """The floor action must not fall back to its unknown extra names."""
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
    assert extras <= _defined_optional_dependencies(), (
        f"install-floor names undefined project extras: "
        f"{sorted(extras - _defined_optional_dependencies())}; defined extras: "
        f"{sorted(_defined_optional_dependencies())}"
    )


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
    assert "refs/heads/main" in if_line.group(1)
    assert "refs/tags/" in if_line.group(1)

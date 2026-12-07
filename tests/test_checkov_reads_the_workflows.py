"""Checkov reads `.github/workflows`, so its reviewed acknowledgement stays live (D257).

secure-code-agent hands each directory in ``exclude_patterns`` to Checkov as
``--skip-path``, an unanchored regular expression. ``.git/`` became ``\\.git``,
which also matches ``.github/``: Checkov completed on every main run without
reading a workflow, and the CKV_GHA_7 acknowledgement looked unused.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_excluded_directory_hides_a_workflow_from_checkov() -> None:
    config = json.loads((ROOT / "secure-code-agent.json").read_text(encoding="utf-8"))
    directories = [p.rstrip("/") for p in config["paths"]["exclude_patterns"] if p.endswith("/")]
    workflows = [p.relative_to(ROOT).as_posix() for p in (ROOT / ".github/workflows").glob("*.yml")]
    assert workflows, "no workflow to protect"
    hidden = {
        (directory, workflow)
        for directory in directories
        for workflow in workflows
        if re.search(re.escape(directory), workflow)
    }
    assert not hidden, f"these exclusions hide workflows from Checkov: {sorted(hidden)}"


def test_the_manual_dispatch_acknowledgement_is_kept() -> None:
    entries = (ROOT / ".scignore.yaml").read_text(encoding="utf-8").split("\n- ")
    assert any(
        "rule_id: CKV_GHA_7" in entry and ".github/workflows/sonar-resolve.yml" in entry
        for entry in entries
    ), "Checkov reports the manual dispatch inputs; their reviewed reason is missing"

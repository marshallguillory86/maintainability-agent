"""No workflow takes typed input when it is started by hand (D258).

Checkov's CKV_GHA_7 (high) forbids ``workflow_dispatch`` inputs: text typed
into the run form reaches a job that holds repository secrets. The one
workflow that took any was removed, not acknowledged, and this keeps the
class closed: no workflow declares inputs, and no acknowledgement excuses one.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_workflow_declares_dispatch_inputs() -> None:
    directory = ROOT / ".github" / "workflows"
    workflows = [*directory.glob("*.yml"), *directory.glob("*.yaml")]
    assert workflows, "no workflow was read"
    offenders = sorted(
        path.name
        for path in workflows
        if re.search(
            r"^\s*[\"']?inputs[\"']?\s*:|workflow_dispatch[\"']?\s*:\s*\{\s*[^}\s]",
            path.read_text(encoding="utf-8"),
            re.M,
        )
    )
    assert not offenders, f"these workflows take typed input: {offenders}"


def test_the_dispatch_input_rule_is_not_acknowledged_away() -> None:
    acknowledged = (ROOT / ".scignore.yaml").read_text(encoding="utf-8")
    assert "CKV_GHA_7" not in acknowledged

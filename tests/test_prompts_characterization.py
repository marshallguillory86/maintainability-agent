"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`render_ai_prompt` stitches fixed text, an audit summary and a dozen
section builders in a fixed order, and drops the task line, focus
sections and deliverable when the run has no work. Every section builder
and evidence-view helper is replaced with a marker so the order, the
summary lines and the arguments each builder receives are pinned exactly.
"""

from __future__ import annotations

from typing import Any

import pytest

from maintainability_audit import prompts

SECTIONS = (
    "prompt_escalation_note", "prompt_work_order", "prompt_analyzer_caveat",
    "prompt_security_pillar", "prompt_tdd_section", "prompt_semantic_section",
    "prompt_account_switch_section", "prompt_focus_sections",
)

REPORT: dict[str, Any] = {
    "summary": {
        "files_scanned": 11, "file_failures": 2, "function_failures": 3,
        "duplicate_blocks": 4, "risk_findings": 5, "hard_gate_failures": 6,
        "languages": {"python": 9},
    },
    "score": {"evidence_status": {"status": "complete"}},
}


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    seen: list[tuple] = []
    for name in SECTIONS:
        def section(report, _name=name):  # noqa: ANN001, ANN202
            seen.append((_name, report is REPORT))
            return [f"<{_name}>"]
        monkeypatch.setattr(prompts, name, section)

    def pressure(score, languages):  # noqa: ANN001, ANN202
        seen.append(("pressure", score is REPORT["score"], languages))
        return ["<pressure>"]

    def remediation(score, has_coverage):  # noqa: ANN001, ANN202
        seen.append(("remediation", score is REPORT["score"], has_coverage))
        return ["<remediation>"]

    monkeypatch.setattr(prompts, "prompt_pressure_section", pressure)
    monkeypatch.setattr(prompts, "prompt_deliverable", lambda: ["<deliverable>"])
    monkeypatch.setattr(prompts.view, "remediation_note", remediation)
    monkeypatch.setattr(prompts.view, "estimate", lambda score: "4.1")
    monkeypatch.setattr(prompts.view, "score_range", lambda score: "3.9-4.3")
    monkeypatch.setattr(prompts.view, "verified_grade", lambda score: "B")
    monkeypatch.setattr(prompts.view, "profile", lambda score: "default")
    return seen


HEAD = [
    "# AI Remediation Prompt",
    "",
    "You are working in a git repository that has just produced a maintainability audit.",
    "",
]
TASK = [
    "Your task is to fix the highest-value maintainability issues in a small, reviewable change.",
    "",
]
RULES = [
    "Rules:",
    "",
    "- Do not rewrite the whole codebase.",
    "- Do not change public behavior unless a finding explicitly requires it.",
    "- Prefer existing architecture, naming, and local patterns.",
    "- Add or update tests for meaningful behavior before changing production code where practical.",
    "- Keep unrelated refactors out of scope.",
    "- If a finding is a false positive, explain why and leave the code unchanged.",
    "- After changes, run the repo's native tests/lints and this maintainability audit again.",
    "",
]
SUMMARY = [
    "Audit summary:",
    "",
    "- Maintainability estimate: 4.1 (range 3.9-4.3)",
    "- Verified grade: B",
    "- Evidence status: complete (profile `default`)",
    "- Files scanned: 11",
    "- File failures: 2",
    "- Function failures: 3",
    "- Duplicate blocks: 4",
    "- Risk findings: 5",
    "- Hard gate failures: 6",
    "",
]
MIDDLE = ["<prompt_analyzer_caveat>", "<prompt_security_pillar>", "<remediation>",
          "<prompt_tdd_section>", "<prompt_semantic_section>",
          "<prompt_account_switch_section>", "<pressure>"]


@pytest.mark.parametrize("has_work", [True, False])
def test_render_ai_prompt_is_pinned(
    calls: list, monkeypatch: pytest.MonkeyPatch, has_work: bool,
) -> None:
    monkeypatch.setattr(prompts, "prompt_has_work", lambda report: has_work)
    expected = [
        *HEAD, *(TASK if has_work else []), *RULES,
        "<prompt_escalation_note>", "<prompt_work_order>",
        *SUMMARY, *MIDDLE,
        *(["<prompt_focus_sections>", "<deliverable>"] if has_work else []),
    ]
    assert prompts.render_ai_prompt(REPORT) == "\n".join(expected)
    assert ("remediation", True, False) in calls
    assert ("pressure", True, {"python": 9}) in calls


def test_coverage_flag_and_missing_summary_languages(
    calls: list, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(prompts, "prompt_has_work", lambda report: False)
    report = {**REPORT, "analyzer_coverage": {}, "summary": dict(REPORT["summary"])}
    del report["summary"]["languages"]
    prompts.render_ai_prompt(report)
    assert ("remediation", True, True) in calls
    assert ("pressure", True, None) in calls

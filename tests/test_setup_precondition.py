"""D26/D27: nothing is audited until the user has been asked twice.

Split out of ``test_first_run_elicitation.py`` when that file crossed
this repository's own file-length gate. Elicitation is a mechanism —
how a question reaches a person. These are the contract: that an
unconfigured repository is asked rather than audited, that answering
configures without launching a scan, and that the way back into setup
stays open on every run.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from test_first_run_elicitation import _repo

from maintainability_audit._mcp_setup import setup_questions
from maintainability_audit._user_config import repo_first_run
from maintainability_audit.config import CONFIG_FILENAME, load_config
from maintainability_audit.mcp_server import audit_repository, create_server


def _assert_setup_needed(result: dict) -> None:
    """Questions, and deliberately nothing to mistake for an answer (D26).

    This used to assert the opposite shape: a full report, graded, with
    the questions filed beside it. That is what shipped, and what a
    first-time user got was a letter grade computed with the analyzer
    pool off while the question that turns the pool on rode along
    unasked. Setup is a precondition now, so a pending repository
    returns questions and no report at all.
    """
    expected = setup_questions(load_config(None))
    assert result["setup_needed"]["questions"] == expected
    assert result["audit_ran"] is False
    for absent in ("report", "report_markdown", "report_html", "score",
                   "gate_passed", "analyzers_run"):
        assert absent not in result, (
            f"a repository still awaiting setup returned {absent!r}; "
            "there is no audit result to report yet"
        )
    assert "setup_instruction" in result, (
        "the caller is handed questions with no instruction to ask them"
    )


def test_declined_or_unsupported_elicitation_returns_questions_not_an_audit(
    tmp_path: Path,
) -> None:
    from mcp import Client, types

    declined_root = _repo(tmp_path / "declined")
    unsupported_root = _repo(tmp_path / "unsupported")
    calls: list[Any] = []

    async def decline(_context: Any, params: Any) -> Any:
        calls.append(params)
        return types.ElicitResult(action="decline")

    async def exercise() -> tuple[dict, dict]:
        server = create_server(roots=(tmp_path.resolve(),))
        async with Client(server, elicitation_callback=decline) as client:
            declined = await client.call_tool(
                "audit_repository",
                {"repository_root": str(declined_root), "format": "json"},
            )
            assert not declined.is_error
        async with Client(server) as client:
            unsupported = await client.call_tool(
                "audit_repository",
                {"repository_root": str(unsupported_root), "format": "json"},
            )
            assert not unsupported.is_error
        return declined.structured_content, unsupported.structured_content

    declined, unsupported = asyncio.run(exercise())

    assert len(calls) == 1
    _assert_setup_needed(declined)
    _assert_setup_needed(unsupported)
    assert not (declined_root / CONFIG_FILENAME).exists()
    assert not (unsupported_root / CONFIG_FILENAME).exists()


@pytest.mark.parametrize("readme", [True, False])
def test_a_completed_mcp_audit_marks_seen_even_when_a_gate_fails(
    tmp_path: Path,
    readme: bool,
) -> None:
    root = _repo(tmp_path, readme=readme)
    # Configured, because this test is about a *completed* audit: an
    # unconfigured repository returns setup questions and never reaches
    # a gate to pass or fail (D26).
    (root / CONFIG_FILENAME).write_text(
        json.dumps({"version": 1, "analyzers": {"run": False}}), encoding="utf-8",
    )
    assert repo_first_run(root) is True

    result = audit_repository(str(root), roots=(tmp_path.resolve(),))

    assert result["gate_passed"] is readme
    assert repo_first_run(root) is False


_HTML_WITHOUT_THE_POOL = {
    "run_pool": "no",  # no pool: this test is about the gate, not tools
    "depth": "baseline",
    "license_policy": "permissive",
    "economics": "skip",
    "default_format": "html",
    "record_scan_history": "no",
}


def test_setup_is_a_precondition_and_answering_it_yields_the_real_report(
    tmp_path: Path,
) -> None:
    """D26: ask first, audit second — the operator's ruling, end to end.

    Before this, an unconfigured repository was audited on built-in
    defaults and its questions were filed beside a finished report. A
    first-time user therefore received a complete letter grade computed
    with the analyzer pool *off*, while the question that turns the pool
    on rode along unasked, disclosed by one table cell reading "fallback
    tier". A field run produced exactly that: a 3.9/C that was not the
    product's answer to anything.

    The loop is asserted whole, because either half alone can pass while
    the product is useless: refusing to audit is only correct if
    answering actually unblocks it, and the answers must reach the
    report — here the html presentation the user picked.
    """
    from maintainability_audit._mcp_setup import apply_answers

    root = _repo(tmp_path)
    roots = (tmp_path.resolve(),)

    pending = audit_repository(str(root), roots=roots)
    assert pending["audit_ran"] is False
    assert "report" not in pending
    names = [question["name"] for question in pending["setup_needed"]["questions"]]
    assert "default_format" in names and "run_pool" in names

    # Repeating the call must not wear the precondition down.
    assert audit_repository(str(root), roots=roots)["audit_ran"] is False

    apply_answers(root, _HTML_WITHOUT_THE_POOL)

    # Configured now — and still not audited. Running is its own
    # decision, offered alongside the way back into setup, on this run
    # and every later one (D27).
    choice = audit_repository(str(root), action=None, roots=roots)
    assert choice["audit_ran"] is False
    assert "report" not in choice
    assert choice["choice_needed"]["options"] == ["run", "reconfigure"]

    # And the way back in works without deleting a config file.
    again = audit_repository(str(root), action="reconfigure", roots=roots)
    assert again["audit_ran"] is False
    assert [q["name"] for q in again["setup_needed"]["questions"]] == names

    audited = audit_repository(str(root), action="run", roots=roots,
                               output_path=str(root / "reports") + "/")
    assert audited["audit_ran"] is True
    assert "setup_needed" not in audited, "answered setup still asks"
    assert audited["format"] == "html", "the chosen presentation was not honoured"
    assert Path(audited["report_path"]).read_text(encoding="utf-8").count("<html"), (
        "html was chosen and no html report was saved")


def test_the_test_suite_opt_in_is_surfaced_on_a_pre_class5_config(tmp_path: Path) -> None:
    """B: a repository configured before the test-suite opt-in existed was
    never offered it — its config carries the `history` consent a setup
    writes but no `test_execution` key. The run/reconfigure choice now names
    the option (a discovery hint, not a forced re-ask), while a config that
    already answered it, and a hand-maintained config, are left alone.
    """
    from maintainability_audit._mcp_gate import _choose_next
    from maintainability_audit._mcp_setup import run_tests_pending

    def write(cfg: dict) -> None:
        (tmp_path / CONFIG_FILENAME).write_text(json.dumps(cfg), encoding="utf-8")

    # A setup-written config predating the opt-in.
    write({"version": 1, "analyzers": {"run": True}, "history": {"record": True}})
    assert run_tests_pending(tmp_path) is True
    assert "opt-in to run its" in _choose_next(tmp_path)["choice_needed"]["prompt"]

    # Already answered — present key, even declined — is not re-surfaced.
    write({"version": 1, "history": {"record": True}, "test_execution": {"requested": False}})
    assert run_tests_pending(tmp_path) is False
    assert "opt-in to run its" not in _choose_next(tmp_path)["choice_needed"]["prompt"]

    # A hand-maintained config (no setup consent) is not a lapsed first run.
    write({"thresholds": {"max_file_lines": 500}, "paths": {}})
    assert run_tests_pending(tmp_path) is False


def test_reconfigure_preserves_hand_tuned_config_the_wizard_never_asks_about(
    tmp_path: Path,
) -> None:
    """A reconfigure merges the wizard's answers over the existing config; it
    does not rebuild it. The full apply path used to write a payload built
    only from the answers, overwriting the file wholesale — which erased
    every field the wizard never asks about (paths/scoping, thresholds,
    gates, the test command, risk patterns, the instruction pack) and
    flattened the analyzer block to three keys. This is the falsifier for
    that data loss: reconfigure, then assert the tuned fields survived and
    the wizard's own leaves changed.
    """
    from maintainability_audit._mcp_setup import apply_answers

    root = _repo(tmp_path)
    tuned = {
        "version": 1,
        "analyzers": {"run": True, "depth": "heavy",
                      "concerns": ["all"], "timeout_seconds": 120},
        "paths": {"exclude_patterns": ["vendor/", "generated/"]},
        "thresholds": {"max_file_lines": 400, "max_complexity": 12},
        "hard_gates": {"require_readme": True},
        "expected_commands": {"test": ["pytest", "-q"]},
        "risk_patterns": [{"name": "eval", "pattern": "eval\\("}],
        "instruction_pack": {"project_name": "Fixture"},
    }
    (root / CONFIG_FILENAME).write_text(json.dumps(tuned), encoding="utf-8")

    apply_answers(root, {
        "run_pool": "no", "depth": "baseline", "license_policy": "permissive",
        "economics": "skip", "default_format": "html", "record_scan_history": "no",
    })
    saved = json.loads((root / CONFIG_FILENAME).read_text(encoding="utf-8"))

    # Fields the wizard never asks about survive verbatim.
    assert saved["paths"] == {"exclude_patterns": ["vendor/", "generated/"]}
    assert saved["thresholds"] == {"max_file_lines": 400, "max_complexity": 12}
    assert saved["hard_gates"] == {"require_readme": True}
    assert saved["expected_commands"] == {"test": ["pytest", "-q"]}
    assert saved["risk_patterns"] == [{"name": "eval", "pattern": "eval\\("}]
    assert saved["instruction_pack"] == {"project_name": "Fixture"}
    # Analyzer sub-keys beyond the three the wizard sets are preserved.
    assert saved["analyzers"]["concerns"] == ["all"]
    assert saved["analyzers"]["timeout_seconds"] == 120
    # The wizard's own leaves reflect the new answers.
    assert saved["analyzers"]["run"] is False
    assert saved["analyzers"]["depth"] == "baseline"
    assert saved["presentation"]["format"] == "html"

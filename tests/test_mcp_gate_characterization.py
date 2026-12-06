"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`_setup_first` returns the envelope plus the staged questions and an
instruction whose opening depends on whether `run_pool` is being asked
and on `reconfigure`, and which recites the presentation options only
when `default_format` is asked. The envelope and the staged questions
are stubbed so the whole reply is pinned verbatim.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from maintainability_audit import _mcp_gate

NOT_SET_UP = "This repository has not been set up."
RECONFIGURE = "The user asked to change this repository's configuration."
PART = (
    "This repository's setup is part-answered. These are the questions the "
    "answers already given opened; the earlier ones are recorded and are not "
    "asked again."
)
FORMATS = " — default_format offers chat, markdown, html, json —"


def _instruction(opening: str, presentation: str) -> str:
    return (
        f"{opening} No audit ran and no score was produced. Ask the user every "
        "question in setup_needed, offering exactly the options each one lists"
        f"{presentation} and then call audit_repository again with "
        "`setup_answers`, a mapping of each question's `name` to the chosen "
        "option. Answering setup does not start an audit: the next call returns "
        "the run-or-reconfigure choice, or the next stage of questions, and the "
        "user decides when to run. Do not substitute questions of your own, do "
        "not answer on the user's behalf, and do not report a grade: there is "
        "none to report yet."
    )


CASES = [
    (["run_pool", "default_format"], False, NOT_SET_UP, FORMATS),
    (["run_pool", "default_format"], True, RECONFIGURE, FORMATS),
    (["run_pool"], False, NOT_SET_UP, ""),
    (["run_pool"], True, RECONFIGURE, ""),
    (["hourly_rate"], False, PART, ""),
    (["hourly_rate"], True, PART, ""),
    (["default_format"], False, PART, FORMATS),
    (["default_format"], True, PART, FORMATS),
    ([], False, PART, ""),
    ([], True, PART, ""),
]


@pytest.mark.parametrize(("names", "reconfigure", "opening", "presentation"), CASES)
def test_setup_first_reply_is_pinned(
    monkeypatch: pytest.MonkeyPatch, names: list[str], reconfigure: bool,
    opening: str, presentation: str,
) -> None:
    questions = [{"name": name, "options": ["a"]} for name in names]
    monkeypatch.setattr(_mcp_gate, "_envelope", lambda root: {"envelope": str(root)})
    monkeypatch.setattr(_mcp_gate, "staged_questions", lambda root: questions)

    reply = _mcp_gate._setup_first(Path("/repo"), reconfigure=reconfigure)

    assert reply == {
        "envelope": "/repo",
        "setup_needed": {"questions": questions},
        "setup_instruction": _instruction(opening, presentation),
    }
    assert list(reply) == ["envelope", "setup_needed", "setup_instruction"]


def test_reconfigure_defaults_to_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_mcp_gate, "_envelope", lambda root: {})
    monkeypatch.setattr(_mcp_gate, "staged_questions", lambda root: [{"name": "run_pool"}])
    assert _mcp_gate._setup_first(Path("/repo"))["setup_instruction"].startswith(NOT_SET_UP)

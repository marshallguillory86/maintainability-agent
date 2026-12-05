"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`instruction_body` renders the standing-instructions file from the
instruction pack. Its full text is pinned by digest for the default pack,
a filled pack, and a pack with architecture notes; the variable lines are
also pinned literally so a failure says which part moved.
"""

from __future__ import annotations

import hashlib

import pytest

from maintainability_audit.instructions import instruction_body

PACK = {"project_name": "Widget", "test_policy": "TDD always"}
CASES = {
    "default": ("AGENTS.md", {}, "f1e891a9683ad965"),
    "empty_pack": ("CLAUDE.md", {"instruction_pack": {}}, "8f2eabb2c731f2b6"),
    "filled_pack": ("AGENTS.md", {"instruction_pack": PACK}, "be80128198d93d6c"),
    "with_notes": (
        "GEMINI.md",
        {"instruction_pack": {**PACK, "architecture_notes": ["core has no IO", "cli is thin"]}},
        "9f0b7efccf907858",
    ),
}


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


@pytest.mark.parametrize("name", sorted(CASES))
def test_instruction_body_is_pinned(name: str) -> None:
    target, config, expected = CASES[name]
    assert _digest(instruction_body(target, config)) == expected


def test_variable_lines() -> None:
    body = instruction_body("GEMINI.md", CASES["with_notes"][1]).split("\n")
    assert body[:5] == [
        "# Maintainability Standards for AI-Assisted Code", "",
        "Project: Widget", "Target: GEMINI.md", "",
    ]
    assert "- Follow the repo test policy: TDD always." in body
    notes_at = body.index("## Project Architecture Notes")
    assert body[notes_at:notes_at + 6] == [
        "## Project Architecture Notes", "", "- core has no IO", "- cli is thin", "",
        "## Before Closeout",
    ]
    assert body[-1] == "- Keep follow-up recommendations separate from the completed patch."


def test_defaults_and_no_notes_section() -> None:
    body = instruction_body("AGENTS.md", {})
    assert "Project: this repository" in body
    assert "- Follow the repo test policy: tests for meaningful behavior changes." in body
    assert "## Project Architecture Notes" not in body
    assert "\n\n## Before Closeout" in body

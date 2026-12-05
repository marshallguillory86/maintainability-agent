"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`_tool_outcome` adjudicates one tool into one of four outcomes. Adapter
resolution is stubbed so each rule, its precedence and its exact wording
are pinned without a real pool.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from maintainability_audit import _selection
from maintainability_audit._selection import Deselected, Selected, _tool_outcome

TOOL = {"slug": "lint-x", "measures": ["complexity", "size"]}
READS = ("python", "go", "rust", "java", "ruby")


class _Inventory:
    def __init__(self, applicable: bool, languages: set[str]) -> None:
        self._applicable = applicable
        self.languages = languages
        self.asked: list[tuple[str, ...]] = []

    def applicable(self, reads: tuple[str, ...]) -> bool:
        self.asked.append(reads)
        return self._applicable


def _outcome(
    monkeypatch: pytest.MonkeyPatch, adapter: Any, has_artifacts: bool,
    inventory: _Inventory,
) -> Selected | Deselected:
    seen: list[tuple] = []

    def resolve(tool, root, excludes, class_dirs):  # noqa: ANN001
        seen.append((tool, root, tuple(excludes), class_dirs))
        return adapter, READS, has_artifacts

    monkeypatch.setattr(_selection, "_resolve_adapter", resolve)
    result = _tool_outcome(TOOL, Path("/r"), inventory, ["ex"], ("cd",))
    assert seen == [(TOOL, Path("/r"), ("ex",), ("cd",))]
    return result


def test_inapplicable_tree_names_its_languages(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _outcome(monkeypatch, object(), False, _Inventory(False, {"zig", "c"}))
    assert result == Deselected(
        slug="lint-x",
        detail="reads python, go, rust, java; this tree is c, zig, so it had nothing to examine",
        concepts=("complexity", "size"), languages=READS,
    )
    assert result.reason == "inventory"


def test_inapplicable_tree_with_no_languages(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _outcome(monkeypatch, None, False, _Inventory(False, set()))
    assert result.detail == (
        "reads python, go, rust, java; this tree is no recognised source, "
        "so it had nothing to examine")
    assert result.reason == "inventory"


def test_artifacts_override_an_inapplicable_tree(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = SimpleNamespace()
    result = _outcome(monkeypatch, adapter, True, _Inventory(False, set()))
    assert result == Selected(tool=TOOL, adapter=adapter, reads=READS)


def test_no_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _outcome(monkeypatch, None, False, _Inventory(True, {"python"}))
    assert result == Deselected(
        slug="lint-x", detail="selected by policy but no adapter is implemented",
        concepts=("complexity", "size"), languages=READS, reason="no-adapter",
    )


def test_adapter_that_executes_audited_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = SimpleNamespace(executes_audited_configuration=True)
    result = _outcome(monkeypatch, adapter, False, _Inventory(True, {"python"}))
    assert result == Deselected(
        slug="lint-x",
        detail=("cannot run without executing configuration from the "
                "audited tree, which this agent does not do"),
        concepts=("complexity", "size"), languages=READS,
        reason="executes-audited-config",
    )


def test_runnable_adapter_is_selected(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = SimpleNamespace(executes_audited_configuration=False)
    inventory = _Inventory(True, {"python"})
    result = _outcome(monkeypatch, adapter, False, inventory)
    assert result == Selected(tool=TOOL, adapter=adapter, reads=READS)
    assert inventory.asked == [READS]


def test_inventory_rule_precedes_the_adapter_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _outcome(monkeypatch, None, False, _Inventory(False, {"c"}))
    assert result.reason == "inventory"

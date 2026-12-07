"""A skip or suppression written inside a string is text, not a directive (D260).

The check looked only at the character before the marker, so a test about
skips, holding one as data, was reported as a skipped test and counted against
a conformance verdict. The test that claimed to cover strings put its string
in a file that is never read for skips.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from maintainability_audit._oracle import markers_in, oracle_weakening
from maintainability_audit._test_honesty import skipped_tests
from maintainability_audit.source import SourceIndex

IN_PYTHON = """\
LINES = [
    '    pytest.skip("later")',
    "  it.skip('pays', () => {",
    f"run {LINES} then @pytest.mark.skip",
]
TEXT = \"\"\"
@pytest.mark.skip(reason="an example")
pytest.skip("another")
\"\"\"


@pytest.mark.skip(reason="don't run")
def test_a():
    x = "a"; pytest.skip("real")
"""

IN_JAVASCRIPT = """\
const a = "call it.skip( to skip";
it.skip("it's real", () => {});
"""


def _skips(tmp_path: Path, rel: str, text: str) -> list[int]:
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return [item["line"] for item in skipped_tests(tmp_path, [path], SourceIndex())]


def test_only_the_real_skips_of_a_python_test_file_are_reported(tmp_path: Path) -> None:
    assert _skips(tmp_path, "tests/test_x.py", IN_PYTHON) == [12, 14]


def test_only_the_real_skips_of_a_javascript_test_file_are_reported(tmp_path: Path) -> None:
    assert _skips(tmp_path, "tests/x.test.js", IN_JAVASCRIPT) == [2]


def test_a_python_file_that_does_not_parse_is_still_read_line_by_line(tmp_path: Path) -> None:
    text = "def broken(:\n    '  pytest.skip(1)',\n    pytest.skip('real')\n"
    assert _skips(tmp_path, "tests/test_x.py", text) == [3]


@pytest.mark.parametrize("line", [
    """    '    pytest.skip("later")',""",
    """    "  it.skip('pays', () => {",""",
])
def test_a_quoted_skip_does_not_weaken_a_diff(line: str) -> None:
    assert oracle_weakening({"tests/test_x.py": [(1, line)]}) == []


@pytest.mark.parametrize("line", [
    'x = "see # ' + 'noqa for the rule"',
    "x = 'decorate with @pytest.mark" + ".skip to stop it'",
])
def test_a_quoted_marker_is_not_a_suppression(line: str) -> None:
    assert markers_in(line) is None


@pytest.mark.parametrize("line", [
    'x = "a"  # ' + "noqa",
    "x = 1  # don't touch  # " + "noqa: it's needed",
    "const r = /'/; // " + "eslint-disable",
    "x = 'it\\'s'  # " + "noqa",
])
def test_a_marker_after_a_string_is_still_a_suppression(line: str) -> None:
    """Covers existing behaviour: narrowing the rule must not open a way past it."""
    assert markers_in(line) is not None


@pytest.mark.parametrize("line", [
    "const r = /'/; it.skip('pays', () => {});",
    "const r = /['\"]/; it.skip('pays', () => {});",
])
def test_a_quote_in_a_regex_opens_no_string(line: str, tmp_path: Path) -> None:
    """Covers existing behaviour: narrowing the rule must not open a way past it."""
    assert _skips(tmp_path, "tests/x.test.js", line + "\n") == [1]


def test_a_real_skip_still_weakens_a_diff() -> None:
    """Covers existing behaviour: narrowing the rule must not open a way past it."""
    found = oracle_weakening({"tests/test_x.py": [(1, '    pytest.skip("later")')]})
    assert [item["kind"] for item in found] == ["skipped or suppressed test"]

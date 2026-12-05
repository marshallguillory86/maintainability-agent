"""Characterize the citation-resolution prototype's text and exclusion rules.

Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.
"""
from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

TOOL = (Path(__file__).resolve().parents[1] / "tools" / "experiments"
        / "citation_resolution" / "prototype.py")
SPEC = importlib.util.spec_from_file_location("citation_prototype", TOOL)
prototype = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(prototype)

SOURCE = '''"""Module doc names `pkg.thing`.

>>> skipped()
... skipped too
Last line."""
x = 1  # see helper_fn() here
y = 2  # x = 3


class Box:
    """Class doc."""

    def m(self):
        """Method doc."""
        # plain words
        return 1


async def a():
    """Async doc."""


def nodoc():
    return "not a docstring"
'''


def _texts(source: str) -> list[tuple[int, str]]:
    return list(prototype.texts(source, ast.parse(source)))


def test_texts_yields_docstring_and_comment_lines_in_walk_order() -> None:
    assert _texts(SOURCE) == [
        (1, "Module doc names `pkg.thing`."),
        (2, ""),
        (5, "Last line."),
        (11, "Class doc."),
        (20, "Async doc."),
        (14, "Method doc."),
        (6, "see helper_fn() here"),
        (15, "plain words"),
    ]


def test_texts_skips_a_body_whose_first_statement_is_not_a_string() -> None:
    source = "def f():\n    1\n\ndef g():\n    pass\n"
    assert _texts(source) == []


def test_texts_drops_every_comment_quietly_when_tokenizing_fails() -> None:
    tree = ast.parse('"""Doc."""\n')
    assert list(prototype.texts('"""Doc."""\n# ok\n(', tree)) == [(1, "Doc.")]


@pytest.mark.parametrize(("span", "expected"), [
    ("len", True),                  # a builtin
    ("len()", True),                # a builtin call
    ("print.x", False),             # builtin first, more than one segment, nothing else
    ("os.path.join", True),         # standard library
    ("requests.get", True),         # external distribution
    ("extname.attr", True),         # external import name
    ("config.json", True),          # file extension as last segment
    ("json", True),                 # stdlib (single segment)
    ("ABC_DEF", True),              # no lowercase letter
    ("_PRIVATE", False),            # no lowercase but private
    ("foo.thing", True),            # placeholder name
    ("my_func", True),              # placeholder prefix
    ("your_obj.attr", True),        # placeholder prefix
    ("pkg.thing", False),           # a real candidate
    ("helper_fn()", False),         # a real call candidate
    ("Widget.build", False),        # mixed case candidate
])
def test_excluded_pins_each_rule(span: str, expected: bool) -> None:
    assert prototype.excluded(span, {"requests"}, {"extname"}) is expected

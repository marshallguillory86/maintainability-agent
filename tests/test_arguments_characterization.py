"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`_add_gate_arguments` registers the gate flags. Their order, destinations,
metavars, defaults, action kinds and help text are pinned by digest, since
argparse prints `--help` in registration order and any drift is visible.
"""

from __future__ import annotations

import argparse
import hashlib

from maintainability_audit._arguments import _add_gate_arguments

OPTIONS = [
    "--fail-on-gate", "--check", "--staged", "--conformance",
    "--fail-on-regression", "--ask", "--fail-on-out-of-scope",
]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ma", add_help=False)
    _add_gate_arguments(parser)
    return parser


def _shape(parser: argparse.ArgumentParser) -> str:
    return "\n".join(
        repr((action.option_strings, action.dest, action.metavar, action.default,
              type(action).__name__, action.help))
        for action in parser._actions
    )


def test_registration_order() -> None:
    assert [action.option_strings[0] for action in _parser()._actions] == OPTIONS


def test_gate_argument_shape_is_pinned() -> None:
    digest = hashlib.sha256(_shape(_parser()).encode()).hexdigest()[:16]
    assert digest == "7bb678138f7fa9bf"


def test_parsing() -> None:
    parsed = _parser().parse_args([
        "--fail-on-gate", "--check", "a.py", "--conformance", "main...HEAD",
        "--ask", "ask.txt", "--fail-on-out-of-scope",
    ])
    assert vars(parsed) == {
        "fail_on_gate": True, "check": "a.py", "staged": False,
        "conformance": "main...HEAD", "fail_on_regression": False,
        "ask": "ask.txt", "fail_on_out_of_scope": True,
    }

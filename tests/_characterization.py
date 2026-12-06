"""Shared helper for the characterization digests (D256).

Python 3.12 sums floats with compensated summation, and one corpus row sits
on a rounding boundary that the change moves it across. Until D256 is fixed
in the scorer, a digest that row reaches is pinned once per summation rule.
"""
from __future__ import annotations

import sys


def pinned(expected: str, on_python_312: str | None) -> str:
    """The digest this interpreter should produce."""
    if on_python_312 is not None and sys.version_info >= (3, 12):
        return on_python_312
    return expected

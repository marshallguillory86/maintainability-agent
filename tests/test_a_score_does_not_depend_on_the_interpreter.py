"""D256: the same evidence scores the same on every supported Python.

Python 3.12 made the built-in ``sum()`` compensated for floats, so a
weighted mean on a rounding boundary rolled up one way on 3.11 and the
other on 3.12. The scorer sums exactly, so neither interpreter's
``sum()`` decides a score.
"""
from __future__ import annotations

from maintainability_audit._formula import rollup


def test_a_weighted_mean_is_summed_exactly() -> None:
    # Ten aspects of 0.1: a plain left-to-right float sum gives
    # 0.9999999999999999, a correctly rounded one gives 1.0.
    scores = {f"aspect_{index}": 0.1 for index in range(10)}
    weights = dict.fromkeys(scores, 1.0)
    assert rollup(scores, weights) == 0.1


def test_the_weights_are_totalled_exactly() -> None:
    scores = {f"aspect_{index}": 5.0 for index in range(10)}
    weights = dict.fromkeys(scores, 0.1)
    assert rollup(scores, weights) == 5.0

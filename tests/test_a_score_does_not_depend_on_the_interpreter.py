"""D256: the same evidence scores the same on every supported Python.

Python 3.12 made the built-in ``sum()`` compensated for floats, so a
weighted mean on a rounding boundary rolled up one way on 3.11 and the
other on 3.12. The scorer sums exactly, so neither interpreter's
``sum()`` decides a score.
"""
from __future__ import annotations

from maintainability_audit._formula import rollup


def test_a_weighted_mean_is_summed_exactly() -> None:
    # Four aspects, so the division by the weights is exact and only the
    # sum can be wrong. A plain float sum (3.11) and 3.12's compensated
    # sum both give 1.8014411394383856e+16 here; the correctly rounded
    # sum gives 1.801441139438386e+16.
    values = [-56.0, 51539607552.0, 7.205759403792794e16, 2.42861286636753e-17]
    scores = {f"aspect_{index}": value for index, value in enumerate(values)}
    weights = dict.fromkeys(scores, 1.0)
    assert rollup(scores, weights) == 1.801441139438386e16


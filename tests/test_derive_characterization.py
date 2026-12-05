"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`_corpus_overall` rolls one corpus row up into an overall. Every row of
the shipped corpus is derived under four variants — as stored, with its
evidence block removed, with no analyzer reading, and with a zero
declaration reference — and the full list of results is pinned by digest.
Any change in any branch of the rollup moves at least one digest.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from maintainability_audit._calibration import CALIBRATION_C, DIMENSION_REFERENCES
from maintainability_audit._derive import ANALYZER_COLUMN, _corpus_overall

CORPUS = Path(__file__).resolve().parents[1] / "tools" / "calibration" / "measurements.json"


def _rows() -> list[dict]:
    return json.loads(CORPUS.read_text(encoding="utf-8"))["measurements"]


def _as_stored(row: dict) -> tuple[dict, dict]:
    return row, DIMENSION_REFERENCES


def _without_evidence(row: dict) -> tuple[dict, dict]:
    row.pop("evidence", None)
    return row, DIMENSION_REFERENCES


def _without_analyzer_reading(row: dict) -> tuple[dict, dict]:
    row[ANALYZER_COLUMN] = None
    return row, DIMENSION_REFERENCES


def _zero_declaration_reference(row: dict) -> tuple[dict, dict]:
    return row, {**DIMENSION_REFERENCES, "declarations": 0.0}


VARIANTS = {
    "as_stored": (_as_stored, "2f06ae580b855f1e"),
    "without_evidence": (_without_evidence, "29e5825f6a255a5a"),
    "without_analyzer_reading": (_without_analyzer_reading, "446a58d96acfd7a3"),
    "zero_declaration_reference": (_zero_declaration_reference, "8e94742a65074c56"),
}


def _digest(variant) -> str:  # noqa: ANN001
    values = []
    for row in _rows():
        entry, references = variant(copy.deepcopy(row))
        values.append(repr(_corpus_overall(entry, references, CALIBRATION_C)))
    return hashlib.sha256("\n".join(values).encode()).hexdigest()[:16]


def test_the_corpus_has_rows_with_and_without_each_branch() -> None:
    rows = _rows()
    assert any("evidence" in row for row in rows)
    assert any((row.get(ANALYZER_COLUMN) or {}).get("declarations") is not None for row in rows)


@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_corpus_overall_is_pinned(name: str) -> None:
    variant, expected = VARIANTS[name]
    assert _digest(variant) == expected

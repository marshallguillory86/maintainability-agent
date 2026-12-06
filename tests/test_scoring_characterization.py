"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`score_evidence` is the one scorer. Every row of the shipped calibration
corpus is scored through `score_report` under four variants — as stored,
with an unpaired fail-band hotspot on a fully covered suite, with a measured coverage figure, and
with an analyzer reading supplied as external pressures — and the complete
score documents are pinned by digest. Any change to what the scorer
computes, or to which inputs reach which step, moves a digest.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from maintainability_audit import scoring
from maintainability_audit._derive import ANALYZER_COLUMN
from maintainability_audit._pressures import ExternalPressures
from maintainability_audit.evidence import REPORT_SCHEMA_VERSION, SCHEMA_VERSION_KEY
from maintainability_audit.scoring import score_report

CORPUS = Path(__file__).resolve().parents[1] / "tools" / "calibration" / "measurements.json"


def _rows() -> list[dict]:
    return json.loads(CORPUS.read_text(encoding="utf-8"))["measurements"]


def _report(row: dict, **extra: Any) -> dict:
    return {
        SCHEMA_VERSION_KEY: REPORT_SCHEMA_VERSION,
        "summary": {
            **row["evidence"],
            "files_scanned": row["files"],
            "declarations_scanned": row["declarations"],
        },
        **extra,
    }


def _external(row: dict) -> ExternalPressures | None:
    reading = (row.get(ANALYZER_COLUMN) or {}).get("declarations")
    if reading is None:
        return None
    return ExternalPressures(
        all_code={"declarations": float(reading) * 1.5, "files": None},
        production={"declarations": float(reading), "files": None},
    )


VARIANTS = {
    "as_stored": (lambda row: (_report(row), None), "5b6e96228c350c5a"),
    # Full coverage lifts testability past the unpaired cap; no stored row
    # reaches it on its own (D252).
    "unpaired_hotspot": (
        lambda row: (_report(
            row, test_suite={"coverage_percent": 100.0},
            tdd_structure={"unpaired_fail_band": True}), None),
        "86839ba3ed4259f0"),
    "measured_coverage": (
        lambda row: (_report(row, test_suite={"coverage_percent": 55.0}), None), "9353dc3c32244b53"),
    "analyzer_external": (lambda row: (_report(row), _external(row)), "48a4838f0ee7361a"),
}


def _digest(variant) -> str:  # noqa: ANN001
    documents = []
    for row in _rows():
        report, external = variant(row)
        documents.append(json.dumps(score_report(report, external), sort_keys=True, default=repr))
    return hashlib.sha256("\n".join(documents).encode()).hexdigest()[:16]


@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_score_evidence_is_pinned(name: str) -> None:
    variant, expected = VARIANTS[name]
    assert _digest(variant) == expected


def _without_hotspot(variant):  # noqa: ANN001, ANN202
    def twin(row: dict) -> tuple[dict, ExternalPressures | None]:
        report, external = variant(row)
        report.pop("tdd_structure", None)
        return report, external
    return twin


def test_the_unpaired_variant_reaches_the_cap() -> None:
    """Covers existing behaviour: the scorer already capped; only the variant was weak (D252).

    The variant pins the cap only if some row is held by it.

    Dropping the unpaired hotspot from the variant has to move its digest,
    or the cap could be deleted from the scorer and the pin would hold.
    """
    variant, _ = VARIANTS["unpaired_hotspot"]
    assert _digest(variant) != _digest(_without_hotspot(variant))


_REAL_VERIFICATION = scoring.verification


def _issue_every_grade(evidence: Any, grade: str) -> dict[str, Any]:
    return {**_REAL_VERIFICATION(evidence, grade), "verified_grade": grade}


@pytest.mark.parametrize(("unpaired", "expected"), [(False, "a42aa1612d3cdae7"), (True, "7f0e345ac92d5eb2")])
def test_blockers_reach_an_issued_grade(
    monkeypatch: pytest.MonkeyPatch, unpaired: bool, expected: str,
) -> None:
    """The corpus never verifies a grade, so blockers are invisible there.

    Verification is stubbed to issue whatever grade the floor gave, which
    makes the blocker list — the unpaired-hotspot line included — part of
    the pinned document.
    """
    monkeypatch.setattr(scoring, "verification", _issue_every_grade)
    extra = {"tdd_structure": {"unpaired_fail_band": True}} if unpaired else {}
    assert _digest(lambda row: (_report(row, **extra), None)) == expected

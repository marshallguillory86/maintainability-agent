"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`work_order` gathers raw items from five sources, prices each class twice
(one finding, the whole class), bands it, drops Reconsider unless asked,
appends semantic items and sorts. The sources and the rubric are replaced
here with fixed stand-ins so the orchestration itself is pinned exactly:
the fields on every item, the order, which deltas are computed and when.
"""

from __future__ import annotations

from typing import Any

import pytest

from maintainability_audit import _work_order
from maintainability_audit._work_order_weights import ClassWeight

QUICK = ClassWeight(4, 1, "quick reason", "verify quick", "quick_counter", "p")
MAJOR = ClassWeight(4, 4, "major reason", "verify major", "major_counter", "p")
FILL = ClassWeight(1, 1, "fill reason", "verify fill", "fill_counter", "p")
RECONSIDER = ClassWeight(1, 4, "reconsider reason", "verify re", "re_counter", "p")


def _entry(name: str, weight: ClassWeight, path: str, severity: int, **extra: Any) -> dict:
    return {"finding_class": name, "weight": weight, "path": path, "severity": severity, **extra}


SEMANTIC = {
    "finding_class": "semantic-x", "band": "fill-in", "class_delta": 0.0,
    "severity": 9, "path": "a/semantic.py",
}


@pytest.fixture
def stubbed(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    calls: list[tuple[str, int]] = []
    sources = {
        "_items_from_hotspots": [
            _entry("quick", QUICK, "b.py", 2),
            _entry("quick", QUICK, "a.py", 5, rationale="override reason"),
            _entry("quick", QUICK, "c.py", 5),
        ],
        "_items_from_files": [_entry("major", MAJOR, "m.py", 1)],
        "_items_from_counted": [
            _entry("fill", FILL, "f2.py", 1, extra_field="kept"),
            _entry("fill", FILL, "f1.py", 1),
        ],
        "_items_from_idioms": [_entry("reconsider", RECONSIDER, "r.py", 3)],
        "_items_from_unpaired": [],
    }
    seen_thresholds: list[Any] = []

    def hotspots(report: dict, thresholds: Any) -> list[dict]:
        seen_thresholds.append(thresholds)
        return [dict(item) for item in sources["_items_from_hotspots"]]

    monkeypatch.setattr(_work_order, "_items_from_hotspots", hotspots)
    for name in ("_items_from_files", "_items_from_counted", "_items_from_idioms",
                 "_items_from_unpaired"):
        monkeypatch.setattr(
            _work_order, name, lambda report, _n=name: [dict(i) for i in sources[_n]])
    monkeypatch.setattr(_work_order, "_items_from_semantic", lambda report: [dict(SEMANTIC)])

    def delta(report: dict, counter: str, amount: int) -> float:
        calls.append((counter, amount))
        return {"quick_counter": 0.125, "major_counter": 0.5, "fill_counter": 0.0,
                "re_counter": 0.2}[counter] * amount

    monkeypatch.setattr(_work_order, "_delta_for", delta)
    return {"calls": calls, "thresholds": seen_thresholds}


def _expected(include_reconsider: bool) -> list[dict]:
    def full(entry_path: str, name: str, w: ClassWeight, band: str, severity: int,
             delta: float, class_delta: float, count: int, rationale: str | None = None,
             **extra: Any) -> dict:
        return {"finding_class": name, "path": entry_path, "severity": severity, **extra,
                "band": band, "risk": w.risk, "effort": w.effort,
                "rationale": rationale or w.rationale, "delta": delta,
                "class_delta": class_delta, "class_count": count,
                "verification": w.verification}

    quick = [
        full("a.py", "quick", QUICK, "quick-win", 5, 0.125, 0.375, 3, "override reason"),
        full("c.py", "quick", QUICK, "quick-win", 5, 0.125, 0.375, 3),
        full("b.py", "quick", QUICK, "quick-win", 2, 0.125, 0.375, 3),
    ]
    major = [full("m.py", "major", MAJOR, "major-project", 1, 0.5, 0.5, 1)]
    fill = [
        full("f1.py", "fill", FILL, "fill-in", 1, 0.0, 0.0, 2),
        full("f2.py", "fill", FILL, "fill-in", 1, 0.0, 0.0, 2, extra_field="kept"),
    ]
    reconsider = [full("r.py", "reconsider", RECONSIDER, "reconsider", 3, 0.2, 0.2, 1)]
    return quick + major + [dict(SEMANTIC)] + fill + (reconsider if include_reconsider else [])


def test_band_values_are_what_the_expectation_assumes() -> None:
    assert [b.value for b in _work_order.Band] == [
        "quick-win", "major-project", "fill-in", "reconsider"]


@pytest.mark.parametrize("include_reconsider", [False, True])
def test_work_order_output_is_pinned(stubbed: dict, include_reconsider: bool) -> None:
    items = _work_order.work_order({"summary": {}}, include_reconsider, {"t": 1})
    assert items == _expected(include_reconsider)
    assert [list(item) for item in items] == [list(e) for e in _expected(include_reconsider)]


def test_each_class_is_priced_twice_on_first_sight_even_when_suppressed(stubbed: dict) -> None:
    _work_order.work_order({"summary": {}})
    assert stubbed["calls"] == [
        ("quick_counter", 1), ("quick_counter", 3),
        ("major_counter", 1), ("major_counter", 1),
        ("fill_counter", 1), ("fill_counter", 2),
        ("re_counter", 1), ("re_counter", 1),
    ]


def test_thresholds_reach_the_hotspot_source(stubbed: dict) -> None:
    _work_order.work_order({"summary": {}}, thresholds={"warn": 3})
    _work_order.work_order({"summary": {}})
    assert stubbed["thresholds"] == [{"warn": 3}, None]

"""Covers existing behaviour: scan history already compares tool_version exactly.

So a `+dev` version (D249) starts its own series with no history change;
this pins that choice so it stays stated.
"""

from __future__ import annotations


def test_a_dev_version_does_not_join_the_release_series() -> None:
    """The choice, stated: `+dev` code is not the release, so it starts its own series.

    `tool_version` is a comparability field and compares exactly, so a
    checkout's scores never trend against the published release's, and
    two different dev commits do not trend against each other either.
    """
    from maintainability_audit._scan_history import COMPARABILITY_FIELDS, _changed_fields
    from maintainability_audit._scan_record import ScanRecord

    def record(version: str) -> ScanRecord:
        return ScanRecord(
            recorded_at="2026-12-05T00:00:00Z", commit="a" * 40, branch="main",
            scope="full", tool_version=version, calibration=2.6, thresholds_digest="t",
            analyzers=("ruff",), scored_languages=("Python",), estimate=4.0,
            populations={}, fingerprints=())

    assert "tool_version" in COMPARABILITY_FIELDS
    assert _changed_fields(record("5.2.0"), record("5.2.0+dev.abc1234")) == ["tool_version"]
    assert _changed_fields(record("5.2.0+dev.abc1234"),
                           record("5.2.0+dev.def5678")) == ["tool_version"]

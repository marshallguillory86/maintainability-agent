"""One stored scan, and a run of scans from one instrument.

Split out of ``_scan_history`` when that module crossed this project's own
file-length warn line. These are the shapes a history line is written as
and read back into; the comparability gate, the append path and the
builder that fills a record from a report stay in ``_scan_history``, which
re-exports every name here so no importer needs to know the boundary.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

# Versioned separately from the report contract. The two change for
# different reasons — a report field is a consumer-facing break, a
# history field is a migration of stored data — and one number for both
# would force either break to break the other.
# 2 since ADR 011: a record now stores what the charts draw —
# categories, aspects, the pillar conditions and the practice level as
# two separate series (ADR 007 forbids averaging them), and the
# evidence status. Schema-1 lines still load; the new fields default
# to empty, and a chart treats empty as a gap, never as a zero.
# 3 since ADR 009 identity: a record also stores structured identity
# records (kind, path, name, ordinal, body digest, label) beside the
# label tuple, so recurrence can match findings across renames and
# reorders while charts keep their strings. Schema-1/2 lines still
# load with empty identities, and recurrence between two such records
# stays label equality.
# Schema 4 adds `transformation`, the operator's name for the class of work
# a scan followed. Older lines load with it empty and are simply not part of
# any series, which is the truth about them: nothing recorded what they
# followed. A schema-4 line read by an older build fails that one line's
# parse and costs that scan, which is the tolerance `read_history` was
# built with rather than a new risk.
HISTORY_SCHEMA_VERSION = 5


@dataclass(frozen=True)
class ScanRecord:
    """One scan, as it is stored.

    Holds populations and fingerprints, not only the score. A run that
    drops from 4.4 to 4.0 because the repository doubled in size is a
    different event from one that drops because the same code got worse,
    and the score alone cannot tell them apart.
    """

    recorded_at: str
    commit: str
    branch: str
    scope: str
    #: The version of *this tool* that produced the scan. Named
    #: `rubric_version` until 3.5.0, which is what it was never: a
    #: rubric version would move when the rubric moved, and this moves
    #: on every release. A reader of a stored line saw
    #: `"rubric_version": "3.4.0"` and concluded the rubric had changed
    #: when a patch release was all that happened — on 38 of this
    #: repository's 49 series breaks (D158).
    tool_version: str
    calibration: float
    # A digest of the thresholds in force. Stored rather than the
    # thresholds themselves: the comparison is equality, and a digest
    # cannot be partially compared by accident.
    thresholds_digest: str
    analyzers: tuple[str, ...]
    scored_languages: tuple[str, ...]
    estimate: float | None
    # The interval the estimate could occupy on evidence not gathered.
    # Stored so a later run can tell a real move from a move inside the
    # uncertainty — without it, trend direction would need a threshold
    # invented for the purpose when the report already publishes one.
    range_low: float | None = None
    range_high: float | None = None
    populations: dict[str, int] = field(default_factory=dict)
    # Stable finding identity labels, for charts and the targeted join.
    fingerprints: tuple[str, ...] = ()
    # Schema 3 (ADR 009): the same findings as structured records —
    # dicts shaped like `_finding_match.Identity` — so recurrence can
    # match through renames and same-name reorders. Empty on older
    # lines, which keeps their comparisons label-only.
    identities: tuple[dict[str, Any], ...] = ()
    # Whether this scan was reconstructed rather than observed. A commit
    # audited today carries today's tooling, config and analyzer
    # versions, which is not the scan that would have happened then. The
    # comparability gate already segments on those; this is the reader's
    # distinction between "we watched this" and "we went back and looked".
    backfilled: bool = False
    # Schema 2 (ADR 011): what the report *published* for this scan,
    # copied and never recomputed — a record that recomputes is a second
    # scorer. `pillars` maps pillar name to its condition score;
    # `practice_level` is the separate maturity series. Empty/None on
    # records written by schema 1.
    categories: dict[str, float] = field(default_factory=dict)
    aspects: dict[str, float | None] = field(default_factory=dict)
    pillars: dict[str, float | None] = field(default_factory=dict)
    practice_level: int | None = None
    #: Each delegated pillar's producer and version, as the document
    #: announced them -- `("security:secure-code-agent 0.9.0",)`. A
    #: comparability field: the producer's version is the only thing
    #: this tool can see that moves when their scoring does.
    delegated_producers: tuple[str, ...] = ()
    evidence_status: str = ""
    # Which of those a remediation prompt actually asked somebody to fix.
    # This is what makes recurrence a strong signal rather than a weak
    # one: "a rule fired again" says only that the file changed twice,
    # while "the thing we told you to fix came back" says the advice did
    # not hold. Only something that remembers what it advised can say it.
    targeted: tuple[str, ...] = ()
    # Schema 4: the operator's name for the class of work this scan
    # followed -- `--transformation react-18`. Nothing in a tree says which
    # transformation produced it, so this is a claim the operator makes and
    # this tool records without verifying. Deliberately absent from
    # `COMPARABILITY_FIELDS`: two runs of different transformations on one
    # instrument are still comparable measurements of code condition, and
    # segmenting on a label would break a series for saying its own name.
    transformation: str = ""

    def as_line(self) -> str:
        payload: dict[str, Any] = {
            "history_schema_version": HISTORY_SCHEMA_VERSION,
            **asdict(self),
        }
        return json.dumps(payload, sort_keys=True)


@dataclass(frozen=True)
class Segment:
    """A run of scans produced by one instrument.

    `break_reason` names what changed against the previous segment, and
    is empty for the first — which breaks from nothing rather than from
    something unstated.
    """

    records: list[ScanRecord]
    break_reason: str = ""
    # The same break without the explanatory tail, for places that list
    # many segments at once. A table repeating "so scans before this
    # point were produced by a different instrument" on all 48 rows
    # states the rule 48 times and the fact once each.
    break_summary: str = ""

    @property
    def comparable_trend(self) -> bool:
        """Whether this segment can carry a direction at all.

        One point is not a direction. Reporting a trend from a single
        scan would be the population-floor defect in the time dimension:
        a number computed over a sample too small to support one.
        """
        return len(self.records) >= 2

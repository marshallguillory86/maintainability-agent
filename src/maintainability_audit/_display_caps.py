"""How long each finding list a reader sees may be, and where the rest went.

The report carries its finding lists at display length so that a person
reading the JSON, the Markdown or the HTML meets a list they can read. Until
D240 the rows past each cap were simply dropped, and every machine consumer
read the cut list: SARIF, a written baseline, `--fail-on-new`, scan-history
recurrence and the work order. Past fifty failing declarations a new failure
was invisible to the gate built to catch it.

So a cut is never a deletion. The rows past a cap ride beside the display
list under `beyond_display_cap`, empty when nothing was cut, and every
machine consumer reads `complete(report, key)`: the display rows, then the
rest, in the same order. Every display surface that shows fewer rows than
exist says so, in the words `_scan_view` already used for analyzer findings:
"Showing N of M."

A foundation, with no internal imports, because the gate, recurrence and
presentation all read it and sit on different sides of the layer graph.
"""
from __future__ import annotations

from typing import Any

OVERFLOW_KEY = "beyond_display_cap"

#: Rows each report list keeps for display. The values are the caps the
#: report always had; only what happens past them changed.
DISPLAY_CAPS: dict[str, int] = {
    "largest_files": 25,
    "function_hotspots": 50,
    "duplicate_blocks": 25,
    "near_duplicates": 25,
    "dead_code": 25,
    "risk_findings": 100,
}

_FLAGGED = frozenset({"warn", "fail"})


def _beyond(key: str, rows: list[Any]) -> list[Any]:
    rest = rows[DISPLAY_CAPS[key]:]
    if key == "largest_files":
        # The file list is every file by size; past the cap only a file
        # that is itself a finding is worth carrying.
        return [row for row in rest if row.get("status") in _FLAGGED]
    return rest


def capped_lists(full: dict[str, list[Any]]) -> dict[str, Any]:
    """Each list at display length, plus every row past its cap."""
    shown = {key: rows[:DISPLAY_CAPS[key]] for key, rows in full.items()}
    return {**shown, OVERFLOW_KEY: {key: _beyond(key, rows) for key, rows in full.items()}}


def complete(report: dict[str, Any], key: str) -> list[Any]:
    """The whole list a machine consumer must read: shown rows, then the rest."""
    beyond = (report.get(OVERFLOW_KEY) or {}).get(key) or []
    return [*(report.get(key) or []), *beyond]


def showing(shown: int, total: int, note: str = "") -> list[str]:
    """The line a display adds when it shows fewer rows than exist; else none."""
    if total <= shown:
        return []
    return [f"Showing {shown} of {total}." + (f" {note}" if note else ""), ""]


def json_note(key: str) -> str:
    """Where a reader of a rendered report finds the rest of `key`."""
    return f"The complete list is in the JSON report: `{key}`, then `{OVERFLOW_KEY}.{key}`."


def window(report: dict[str, Any], key: str, cap: int | None = None,
           keep: Any = None) -> tuple[int, int]:
    """(rows a display shows, rows that exist) for a display reading the
    first `cap` rows of `key`, counting only rows `keep` accepts."""
    accept = keep or (lambda _row: True)
    shown = (report.get(key) or [])[:cap]
    return (sum(1 for row in shown if accept(row)),
            sum(1 for row in complete(report, key) if accept(row)))


def showing_of(report: dict[str, Any], key: str, cap: int | None = None,
               note: str | None = None, keep: Any = None) -> list[str]:
    """`showing` for a report list, counted against its complete length."""
    shown, total = window(report, key, cap, keep)
    return showing(shown, total, json_note(key) if note is None else note)


def more(items: list[str], cap: int) -> str:
    """`items` joined, at most `cap` of them, saying how many were left out."""
    rest = len(items) - cap
    return ", ".join(items[:cap]) + (f" and {rest} more" if rest > 0 else "")


def largest_files_note(report: dict[str, Any]) -> list[str]:
    """The largest-files table is every file by size, so its "of" is the
    files scanned; the rows past it worth keeping are the flagged ones."""
    shown = len(report.get("largest_files") or [])
    total = int((report.get("summary") or {}).get("files_scanned") or shown)
    flagged = len((report.get(OVERFLOW_KEY) or {}).get("largest_files") or [])
    note = (f"{flagged} more past the size limits are in the JSON report under "
            f"`{OVERFLOW_KEY}.largest_files`." if flagged else "")
    return showing(shown, total, note)

"""osv-scanner reads lockfiles, and this repository commits none.

It finds no ``requirements*.txt``, no ``*.lock``, no SBOM, so every run on
main reported ``osv_scanner.not_applicable``: a floor scanner that ran over
nothing. The pinned analyzer pool in ``constraints/analyzers.txt`` is the
closure CI installs, in requirements format, so the security config hands
it to osv-scanner by name.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_osv_scanner_is_given_the_pinned_analyzer_pool() -> None:
    config = json.loads((ROOT / "secure-code-agent.json").read_text(encoding="utf-8"))
    extra = config.get("scanners", {}).get("osv_scanner", {}).get("extra_args", [])
    assert extra[:1] == ["-L"], extra
    kind, _, path = extra[1].partition(":")
    assert kind == "requirements.txt", extra
    assert (ROOT / path).is_file(), path
    pins = [
        line
        for line in (ROOT / path).read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    assert pins and all("==" in line for line in pins), "the source must pin exact versions"

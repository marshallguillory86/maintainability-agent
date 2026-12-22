"""Which of an analyzer's readings are about the operator's own code.

Applied after a tool ran, whatever it made of the exclusions it was handed:
foreign trees and the operator's excluded paths are dropped here. Split from
`_adapters` when that module crossed this repository's 600-line warning.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from ._adapters import Extraction
from ._discovery import CATALOG_LANGUAGE
from ._metrics_types import KNOWN_SOURCE_SUFFIXES, Finding
from ._walk import normalize_source_path
from .config import read_operator_file, repository_path
from .git_tools import run_git
from .metrics import is_excluded


def scan_history_name(root: Path) -> str:
    """The one tracked file the security scan writes beside the analyzers, as git names it."""
    default = ".secure-code/history.jsonl"
    name = default
    try:
        settings = json.loads(read_operator_file(repository_path(root, None, "secure-code-agent.json")))
        outputs = settings.get("outputs") if isinstance(settings, dict) else None
        path = outputs.get("history_path") if isinstance(outputs, dict) else None
        if isinstance(path, str) and path:
            name = repository_path(root, path, default).relative_to(root.resolve()).as_posix()
    except (OSError, ValueError, RuntimeError):
        pass  # no settings, or unreadable ones: the scan falls back to its default too
    return run_git(["rev-parse", "--show-prefix"], root, strip=False).removesuffix("\n") + name


def changed_languages(paths: set[str]) -> dict[str, str]:
    names = {KNOWN_SOURCE_SUFFIXES.get(Path(path).suffix) for path in paths}
    return {name: slug for name, slug in CATALOG_LANGUAGE.items() if name in names}


def covered_languages(reads: tuple[str, ...], changed: set[str]) -> tuple[str, ...]:
    # An empty tuple means unrestricted, so a disjoint tool needs an explicit marker.
    if not reads:
        return ()
    return tuple(sorted(changed.intersection(reads))) or ("unstated",)


def _unknown_input(path: str) -> bool:
    suffix = Path(path).suffix
    return suffix.lower() not in {".md", ".rst", ".txt"} and KNOWN_SOURCE_SUFFIXES.get(suffix) not in CATALOG_LANGUAGE


def selection_inventory(inventory: Any, paths: set[str] | None) -> Any:
    if paths is None:
        return inventory
    # Deleted source is absent from the inventory, so its language comes from the change.
    touched = dict.fromkeys(changed_languages(paths), 0)
    # A settings file or an unknown kind can concern any language in the tree.
    if any(map(_unknown_input, paths)):
        touched |= inventory.languages
    return replace(inventory, languages=touched)


def changed_targets(
    root: Path, adapter: Any, reads: tuple[str, ...], excludes: Sequence[str],
    only_paths: set[str] | None,
) -> tuple[str, ...] | None:
    """None keeps the normal invocation. An empty tuple skips the tool."""
    if only_paths is None:
        return None
    languages = changed_languages(only_paths).values()
    if not any(map(_unknown_input, only_paths)) and not any(not reads or lang in reads for lang in languages):
        return ()
    base = root.resolve()
    files = adapter.target_files(base, excludes)
    if files is None:
        return None
    return tuple(path for path in files if Path(path).relative_to(base).as_posix() in only_paths)


def ours_only(
    items: list[Any], root: Path, inventory: Any, told_about_trees: bool = True
) -> list[Any]:
    """Drop measurements or findings about code the team did not write.

    Tools report paths however they like — absolute, relative, or
    relative to their own working directory — so each is reduced to a
    repository-relative posix path before it is looked up. A path that
    cannot be placed inside the tree is kept: an unrecognised location
    is not evidence of foreign code, and silently dropping it would be
    the same absence-as-value mistake in a new place.

    `told_about_trees` decides the fate of a tree-wide rate — jscpd's
    duplication percentage, interrogate's coverage — which carries an
    empty path and survives any path-exact filter. Told, the rate
    describes our code and stands. Untold, it counted somebody else's
    files and nothing after the fact can correct it, so it is dropped
    rather than adjusted: a corrected-looking number nobody computed is
    worse than no number.
    """
    not_ours = inventory.not_ours()
    if not not_ours:
        return list(items)
    return [
        item for item in items
        if _relative_path(item.path, root) not in not_ours
        and (told_about_trees or item.path != "")
    ]


def _relative_path(path: str, root: Path) -> str:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return path.replace("\\", "/")


def _reported_path(path: str, root: Path) -> str:
    """The reported path below the root as written, so a symlink is judged by its own name."""
    for base in (root, root.resolve()):
        if Path(path).is_relative_to(base):
            return Path(path).relative_to(base).as_posix()
    return _relative_path(path, root)


def _operator_keeps(path: str, root: Path, patterns: list[str]) -> bool:
    """Whether the operator's exclusions leave this reported path in (D259).

    A whole-tree rate names no path, and a path outside the tree cannot be
    matched against patterns about it, so both are kept.
    """
    relative = _reported_path(path, root) if path else ""
    if not relative or Path(relative).is_absolute():
        return True
    return not is_excluded(relative.removeprefix("./"), patterns)


def _without_excluded(extraction: Extraction, root: Path, excludes: Sequence[str]) -> Extraction:
    patterns = list(excludes)
    if not patterns:
        return extraction
    paths = {item.path for item in (*extraction.measurements, *extraction.findings)}
    kept = {path for path in paths if _operator_keeps(path, root, patterns)}
    return replace(
        extraction,
        measurements=tuple(item for item in extraction.measurements if item.path in kept),
        findings=tuple(item for item in extraction.findings if item.path in kept),
    )


def apply_staleness(adapter: Any, root: Path, excludes: Any,
                    extraction: Extraction) -> tuple[dict[str, Any] | None, Extraction]:
    """ADR 012's evidence, applied: the row gets the mtimes, stale findings say so.

    ``None`` evidence means the adapter does not measure staleness —
    the question does not apply to source-read tools. When bytecode is
    older than the newest surviving source, every finding is labeled,
    because advice derived from stale compilation must not read like
    advice about the tree as it stands (P8).
    """
    measures = getattr(adapter, "staleness", None)
    if measures is None:
        return None, extraction
    evidence = measures(root, excludes=excludes)
    if evidence["stale"]:
        extraction = replace(extraction, findings=tuple(
            replace(finding,
                    message=f"{finding.message} [measured against stale compilation]")
            for finding in extraction.findings
        ))
    return evidence, extraction


def _in_change(root: Path, path: str, only_paths: set[str]) -> bool:
    relative = _reported_path(path, root).removeprefix("./")
    if Path(relative).is_absolute():
        # Try the longest suffix first. Equal-length matches would be identical.
        while "/" in relative:
            relative = relative.partition("/")[2]
            if relative in only_paths:
                return True
        return False
    return relative in only_paths or normalize_source_path(root, relative) in only_paths


def _changed_side(finding: Finding, root: Path, only_paths: set[str]) -> Finding:
    if finding.other_location and not _in_change(root, finding.path, only_paths):
        path, line = finding.other_location
        if path and _in_change(root, path, only_paths):
            return replace(finding, path=path, line=line, other_location=None)
    return finding


def ours_only_extraction(
    extraction: Extraction, root: Path, adapter: Any,
    excludes: Sequence[str], inventory: Any, only_paths: set[str] | None = None,
) -> Extraction:
    """The backstop, applied per tool before its contribution is counted.

    A tool is not obliged to honour the exclusions it was handed —
    `test_adapters` already records that some ignore them. Naming the
    classified trees keeps a well-behaved tool from reading the files;
    this keeps a badly-behaved one from reporting them, and keeps the
    coverage record describing what survived rather than what was seen.
    The operator's exclusions are applied here too, by the built-in scan's
    matcher, whatever the tool made of the spelling it was handed (D259).
    """
    if only_paths is not None and any(f.other_location for f in extraction.findings):
        extraction = replace(extraction, findings=tuple(
            _changed_side(f, root, only_paths) for f in extraction.findings
        ))
    extraction = _without_excluded(extraction, root, excludes)
    if inventory is not None:
        told = (
            adapter.received_trees(excludes)
            if hasattr(adapter, "received_trees")
            else bool(getattr(excludes, "trees", ()))
        )
        extraction = replace(
            extraction,
            measurements=tuple(ours_only(list(extraction.measurements), root, inventory, told)),
            findings=tuple(ours_only(list(extraction.findings), root, inventory, told or only_paths is not None)),
        )
    if only_paths is None:
        return extraction
    return _changed_readings(extraction, root, only_paths)


def _changed_readings(extraction: Extraction, root: Path, only_paths: set[str]) -> Extraction:
    paths = {item.path for item in (*extraction.measurements, *extraction.findings) if item.path}
    kept = {path for path in paths if _in_change(root, path, only_paths)}
    findings = tuple(f for f in extraction.findings if not f.path or f.path in kept)
    return replace(
        extraction,
        measurements=tuple(m for m in extraction.measurements if m.path in kept),
        findings=findings,
        findings_outside_change=len(extraction.findings) - len(findings),
    )

"""Which of an analyzer's readings are about the operator's own code.

Applied after a tool ran, whatever it made of the exclusions it was handed:
foreign trees and the operator's excluded paths are dropped here. Split from
`_adapters` when that module crossed this repository's 600-line warning.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from ._adapters import Exclusions, Extraction
from ._discovery import CATALOG_LANGUAGE
from ._metric_adapters import expand_files
from ._metrics_types import KNOWN_SOURCE_SUFFIXES
from ._walk import normalize_source_path
from .metrics import is_excluded

# Inputs outside the built-in source inventory. Keep them local to each tool.
_EXTRA_INPUTS = {
    "ruff": {".ipynb": "python", ".pyw": "python", ".md": "markdown",
             "pyproject.toml": "toml", "ruff.toml": "toml", ".ruff.toml": "toml"},
    "fortitude": dict.fromkeys((".f18", ".F18", ".f23", ".F23"), "fortran"),
    "lizard": {".f70": "fortran", ".fpp": "fortran", ".es": "erlang",
               ".escript": "erlang", ".gd": "gdscript", ".sol": "solidity",
               ".ttcn": "ttcn", ".ttcnpp": "ttcn", ".st": "st",
               **dict.fromkeys((".pks", ".pkb", ".pls", ".plb", ".pck"), "sql")},
    "jscpd": {".md": "markdown", ".json": "json", ".css": "css", ".html": "html",
              ".xml": "xml", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml"},
}


def _input_language(path: Path, slug: str, reads: tuple[str, ...]) -> str | None:
    extras = _EXTRA_INPUTS.get(slug, {})
    suffix = path.suffix.lower() if slug == "lizard" else path.suffix
    extra = extras.get(path.name) or extras.get(suffix)
    if extra:
        return extra
    language = CATALOG_LANGUAGE.get(KNOWN_SOURCE_SUFFIXES.get(suffix, ""))
    return language if not reads or language in reads else None


def changed_languages(slug: str, reads: tuple[str, ...], paths: set[str]) -> tuple[str, ...]:
    return tuple(sorted({language for name in paths
                         if (language := _input_language(Path(name), slug, reads))}))


def selection_inventory(inventory: Any, paths: set[str] | None) -> Any:
    if paths is None:
        return inventory
    # Deleted files and tool-specific inputs can be absent from discovery.
    touched = set(changed_languages("", (), paths))
    for slug in _EXTRA_INPUTS:
        touched.update(changed_languages(slug, (), paths))
    names = {name: 0 for name, slug in CATALOG_LANGUAGE.items() if slug in touched}
    return replace(inventory, languages=names | inventory.languages)


def changed_targets(
    root: Path, adapter: Any, reads: tuple[str, ...], excludes: Sequence[str],
    only_paths: set[str] | None,
) -> tuple[str, ...] | None:
    """None keeps the normal invocation. An empty tuple skips the tool."""
    if only_paths is None:
        return None
    changed = {name for name in only_paths if _input_language(Path(name), adapter.slug, reads)}
    if adapter.reads_whole_tree:
        return None if _has_change(changed, excludes) else ()
    base = root.resolve()
    files = adapter.target_files(base, excludes)
    if files is None:
        if not changed:
            return ()
        suffixes = tuple({Path(name).suffix for name in changed})
        files = expand_files(base, excludes, suffixes)
    else:
        # The adapter already chose the files for a full run.
        changed = only_paths
    return tuple(path for path in files if Path(path).relative_to(base).as_posix() in changed)


def _has_change(changed: set[str], excludes: Sequence[str]) -> bool:
    # A deleted path cannot be found by walking the current tree.
    patterns = list(excludes)
    locations = excludes if isinstance(excludes, Exclusions) else Exclusions()
    return any(
        not is_excluded(name, patterns) and not locations.covers(name)
        for name in changed
    )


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
    return relative in only_paths or normalize_source_path(root, relative) in only_paths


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
            findings=tuple(ours_only(list(extraction.findings), root, inventory, told)),
        )
    if only_paths is None:
        return extraction
    return _changed_readings(extraction, root, only_paths)


def _changed_readings(extraction: Extraction, root: Path, only_paths: set[str]) -> Extraction:
    paths = {item.path for item in (*extraction.measurements, *extraction.findings) if item.path}
    kept = {path for path in paths if _in_change(root, path, only_paths)}
    return replace(
        extraction,
        measurements=tuple(m for m in extraction.measurements if m.path in kept),
        findings=tuple(f for f in extraction.findings if f.path in kept),
        findings_outside_change=sum(bool(f.path) and f.path not in kept for f in extraction.findings),
    )

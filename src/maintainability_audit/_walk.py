"""The one walk of an audited tree.

`Path.rglob` descends into `.git` and raises `FileNotFoundError` when a
directory it listed is gone by the time it opens it, so a worktree git added
and removed during an audit aborted the whole audit (2026-10-30). This walk
never enters `.git`, never follows a symlinked directory out of the tree, and
treats a directory it cannot open as empty: what vanished was not there to
audit. Every walk of the audited tree uses it; a structural test refuses
`rglob` anywhere else in the package.
"""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path


def walk(root: Path, pattern: str = "*") -> Iterator[Path]:
    """Every file and directory below `root` whose name matches `pattern`, as `rglob` gives them."""
    for directory, subdirectories, names in os.walk(root, followlinks=False):
        subdirectories[:] = sorted(name for name in subdirectories if name != ".git")
        base = Path(directory)
        for name in (*subdirectories, *sorted(names)):
            if fnmatch.fnmatchcase(name, pattern):
                yield base / name


def normalize_source_path(root: Path, path: str) -> str:
    """One file, two spellings, identified against the tree (D15).

    SpotBugs reports package-relative paths (``com/foo/Bar.java``)
    where source adapters report repo-relative ones
    (``src/main/java/com/foo/Bar.java``). When the spelling does not
    exist under ``root`` but exactly one file ends with it, they are
    the same file and the repo-relative spelling wins. Zero or several
    candidates refuses the identification and returns the original —
    an ambiguous guess would relocate a finding, which is worse than
    two spellings. Disclosed limitation (close-out audit): a refusal
    is not marked — the kept spelling looks the same as an identified
    one, so a reader cannot tell "one match" from "gave up".
    """
    if not path or (root / path).exists():
        return path
    suffix = f"/{path}"
    matches = [
        candidate for candidate in walk(root, Path(path).name)
        if candidate.as_posix().endswith(suffix)
    ]
    if len(matches) == 1:
        with suppress(ValueError):
            return matches[0].resolve().relative_to(root.resolve()).as_posix()
    return path

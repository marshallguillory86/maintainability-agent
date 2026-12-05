"""What the repository's own history says about cost of change.

Every metric elsewhere in this package is a photograph: it reads the
code as it stands today. But maintainability is defined as the effort to
*modify* a system, and effort is paid per change — so a 600-line file
nobody has touched in three years and a 600-line file edited weekly are
scored identically by a photograph, when only one of them is costing
anybody anything.

Churn is the missing multiplier. Three signals come out of ``git log``,
no LLM and no extra clone required:

- **churn** — commits touching a file, and lines added and removed.
- **hotspots** — churn multiplied by the complexity already measured.
  Complex code nobody edits is free; complex code edited constantly is
  where defects concentrate. This product is a better-replicated defect
  predictor than complexity alone.
- **change coupling** — files that keep changing in the same commit
  without being structurally related. That is the shape of a boundary
  drawn in the wrong place, and no static metric in this package can
  see it.

These feed the ``churn_hotspots``, ``change_coupling`` and
``knowledge_concentration`` aspects of the scoring rubric. The scored
counts are computed over the *full* result, before the display lists
are truncated — a rate built from a capped list falls as the repository
grows, which is the size-bias class the scoring rewrite exists to
remove.

A shallow clone has no history to read. That is reported as "unknown",
never as zero, because a file with no recorded commits and a file that
genuinely never changes are opposite findings.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path, PurePosixPath
from typing import Any

from .declarations import DECLARATION_SUFFIXES
from .git_tools import GitCommandFailed, probe_git, run_git

# Commits touching more than this are migrations, reformats, licence
# header sweeps and dependency bumps. They co-change hundreds of
# unrelated files and would swamp the coupling counts with noise.
MAX_FILES_PER_COMMIT = 30

# A pair needs to co-change this often before the pattern is worth
# reporting. Two files that changed together twice is a coincidence.
MIN_COUPLING_SUPPORT = 5

# ...and it has to be most of what one of them does. A file that changes
# with everything (a router, a barrel export) is not coupled to any one
# of them in particular.
MIN_COUPLING_CONFIDENCE = 0.5

# Default window. Long enough to see a pattern, short enough that a
# rewrite three years ago does not still dominate.
DEFAULT_SINCE = "12 months ago"


@dataclass
class FileChurn:
    """How much a single file has actually been worked on."""

    path: str
    commits: int = 0
    added: int = 0
    removed: int = 0
    authors: set[str] = field(default_factory=set)

    @property
    def churn(self) -> int:
        return self.added + self.removed


def has_history(root: Path) -> bool:
    """False for a shallow clone, an unborn branch, or a non-repository.

    Distinguishes "no history available" from "no changes", which are
    opposite findings that a zero would conflate.
    """
    # `probe_git`, not `run_git`: here a failing git command *is* the
    # answer — "not a repository" — which is the one shape D37 does
    # not consider a lie.
    if not probe_git(["rev-parse", "--git-dir"], root):
        return False
    # An initialized repository with no commits answers `--git-dir`
    # happily and then fails every `git log` against its unborn HEAD.
    # It has no history in the only sense this module means, and saying
    # so here is what lets `_commits` treat a log failure as a fault
    # rather than as an empty answer (D37).
    if not probe_git(["rev-parse", "HEAD"], root):
        return False
    # Fail closed, and note what the first version of this line did:
    # `probe_git(...) != "true"` reads a *failed* shallow check as "not
    # shallow", so any git that cannot answer the question — one that
    # does not know the option, or a repository it cannot read — was
    # reported as having complete history. That is the same
    # failure-becomes-evidence collapse D37 closed at `git log`, left
    # standing three lines above it.
    #
    # Only an explicit "false" establishes completeness. Anything else,
    # including an error, means this module cannot say history is
    # available, and P3 requires the unverifiable case to withhold
    # rather than to claim.
    try:
        return run_git(["rev-parse", "--is-shallow-repository"], root) == "false"
    except GitCommandFailed:
        return False


def _normalize(path: str) -> str:
    return path.strip().replace(os.sep, "/")


# One character class, no adjacent variable-length pieces: linear scan.
# The "old => new" split happens in plain string code, not the pattern.
_BRACED_SEGMENT = re.compile(r"\{([^{}]*)\}")


def _resolve_segment(match: re.Match[str]) -> str:
    inner = match.group(1)
    if "=>" not in inner:
        return match.group(0)  # literal braces in a filename; keep them
    _, _, new = inner.partition("=>")
    return new.strip()


def _rename_target(path: str) -> str:
    """The post-rename path, from git's numstat rename notations.

    Git writes ``old => new`` and the braced ``src/{old => new}/leaf`` —
    with possibly *several* braced segments in one path, and possibly an
    empty new side (``src/{old => }/leaf``, a directory flattening).
    Treating any of these as a literal filename would invent files that
    never existed. Every braced segment is resolved, and the doubled
    slash an empty segment leaves behind is collapsed.

    This maps the *notation* to the new path. It does not join a file's
    pre-rename history to its post-rename history — commits from before
    the rename still accrue to the old path (that would need
    ``--follow``, which is per-file and expensive). Churn for a
    recently-renamed file is therefore undercounted, not misattributed.
    """
    if "=>" not in path:
        return _normalize(path)
    if "{" in path:
        resolved = _BRACED_SEGMENT.sub(_resolve_segment, path)
        while "//" in resolved:
            resolved = resolved.replace("//", "/")
        return _normalize(resolved)
    _, _, new = path.partition("=>")
    return _normalize(new)


def _commits(root: Path, since: str) -> list[tuple[str, list[tuple[str, int, int]]]]:
    """Parse ``git log --numstat`` into (author, [(path, added, removed)]).

    One pass serves every signal here. Merges are excluded: their
    numstat re-reports changes already counted on the branch, which
    would double the churn of anything that landed through a merge.
    """
    output = run_git(
        ["log", "--no-merges", f"--since={since}", "--format=%x1ecommit%x1f%ae", "--numstat"],
        root,
    )
    if not output:
        return []
    parsed = []
    for block in output.split("\x1e"):
        if not block.strip():
            continue
        header, _, body = block.partition("\n")
        _, _, author = header.partition("\x1f")
        parsed.append((author.strip(), _numstat_files(body)))
    return parsed


def _numstat_files(body: str) -> list[tuple[str, int, int]]:
    """One commit's numstat body as (path, added, removed).

    A line that is not three tab-separated fields is not a numstat row —
    git writes other things into this stream — and is skipped rather than
    guessed at.
    """
    files = []
    for line in body.splitlines():
        fields = line.split("\t")
        if len(fields) != 3:
            continue
        added, removed, path = fields
        # "-" marks a binary file: no line counts to attribute, but
        # the commit still counts as a touch.
        files.append((
            _rename_target(path),
            int(added) if added.isdigit() else 0,
            int(removed) if removed.isdigit() else 0,
        ))
    return files


def window_commits(root: Path, since: str = DEFAULT_SINCE) -> tuple[int, int]:
    """`(commits in the window, commits this audit will read)`.

    Three different repositories produce `files_changed: 0`, and the
    first version of the empty-window handling told all three the same
    thing -- "no commit falls inside the history window" -- which is
    plainly false for two of them:

    * nothing was committed in the window at all;
    * every commit in it is a merge, dropped by `--no-merges` because a
      merge's numstat re-reports churn already counted on the branch;
    * commits landed, but touched only files this audit does not scan --
      a lockfile, a vendored tree, an excluded directory.

    Only the first is a quiet window. The other two are windows this
    agent *filtered to* empty, and saying so is P8: the report states
    what examined each value. Two `rev-list --count` calls, which read
    no file contents and parse nothing (D66).
    """
    total = run_git(["rev-list", "--count", f"--since={since}", "HEAD"], root)
    considered = run_git(
        ["rev-list", "--count", "--no-merges", f"--since={since}", "HEAD"], root)
    return (
        int(total.strip()) if total.strip().isdigit() else 0,
        int(considered.strip()) if considered.strip().isdigit() else 0,
    )


def file_churn(root: Path, since: str = DEFAULT_SINCE, tracked: set[str] | None = None) -> dict[str, FileChurn]:
    """Commits, line churn and author count per file over the window.

    ``tracked`` restricts the result to files the audit actually scans,
    so deleted files and excluded directories do not appear.
    """
    churn: dict[str, FileChurn] = {}
    for author, files in _commits(root, since):
        for path, added, removed in files:
            if tracked is not None and path not in tracked:
                continue
            entry = churn.setdefault(path, FileChurn(path))
            entry.commits += 1
            entry.added += added
            entry.removed += removed
            entry.authors.add(author)
    return churn


def hotspots(
    churn: dict[str, FileChurn], complexity: dict[str, int], limit: int | None = 25
) -> list[dict[str, Any]]:
    """Files ranked by churn x complexity, worst first.

    The product is the point. Ranking by complexity alone nominates code
    that may be perfectly stable, and ranking by churn alone nominates
    the changelog. A file scores here only by being both hard to read
    and constantly read.
    """
    ranked = []
    for path, measure in churn.items():
        weight = complexity.get(path, 0)
        if weight <= 0 or measure.commits <= 1:
            continue
        ranked.append({
            "file": path,
            "commits": measure.commits,
            "lines_changed": measure.churn,
            "complexity": weight,
            "authors": len(measure.authors),
            "score": measure.commits * weight,
        })
    # Sorted on the values that built the rows rather than on values read
    # back out of a `dict[str, object]`, where neither a checker nor a
    # reader can see that `score` is a number. Casting at the sort was the
    # first attempt and is worse: it silences the question rather than
    # answering it, and `float(object)` is itself untypeable.
    ranked.sort(key=lambda item: (-_as_number(item["score"]), str(item["file"])))
    return ranked if limit is None else ranked[:limit]


def _as_number(value: object) -> float:
    """A numeric field read back out of a report row.

    These rows are `dict[str, object]` by the time they are sorted, so the
    numbers in them are invisible to a type checker and to anyone reading
    the sort key. One place states the expectation, and a row that ever
    carried something else fails here loudly rather than ordering wrongly.
    """
    if isinstance(value, (int, float)):
        return float(value)
    raise TypeError(f"expected a number in a report row, got {type(value).__name__}")


def history_section(
    root: Path, file_metrics: list, function_metrics: list, since: str = DEFAULT_SINCE
) -> dict[str, Any] | None:
    """The report's history block, or None when there is no history.

    None rather than empty lists: a shallow CI checkout and a genuinely
    quiet repository must not be indistinguishable in the report.

    Hotspots weight churn by the file's summed cognitive complexity, not
    its line count — a much-edited Markdown file is a changelog, not a
    hotspot. Cost of change is a comprehension cost, and cognitive
    complexity is the closest thing this package measures to one.
    """
    if not has_history(root):
        return None
    tracked = {metric.path for metric in file_metrics}
    churn = file_churn(root, since, tracked)
    # Scored counts come from the FULL results; only the display lists
    # are truncated. Counting the capped list made hotspot pressure fall
    # as repositories grew — 100 real hotspots in 1,000 changed files
    # scored as 25/1000 — which is the size bias this scale forbids.
    ranked = hotspots(churn, _cognitive_by_file(function_metrics), limit=None)
    pairs = change_coupling(root, since, tracked, limit=None)
    multi_commit, single_author = _ownership_counts(churn)
    in_window, considered = window_commits(root, since)
    return {
        "window": since,
        "commits_in_window": in_window,
        "commits_considered": considered,
        "files_changed": len(churn),
        "hotspots": ranked[:25],
        "change_coupling": pairs[:25],
        "qualifying_hotspots": _qualifying_hotspots(ranked),
        "code_coupling_pairs": _code_coupling_pairs(pairs),
        "multi_commit_files": multi_commit,
        "single_author_files": single_author,
    }


def _cognitive_by_file(function_metrics: list) -> dict[str, int]:
    """Each file's summed cognitive complexity, the weight churn is multiplied by."""
    weight: dict[str, int] = {}
    for metric in function_metrics:
        weight[metric.path] = weight.get(metric.path, 0) + metric.cognitive
    return weight


def _ownership_counts(churn: dict[str, FileChurn]) -> tuple[int, int]:
    """``(multi_commit_files, single_author_files)`` over the settled files.

    Ownership concentration, over files with enough commits to have an
    opinion. A file touched once has one author by arithmetic, not by
    concentration; three commits is the floor for the distinction.
    """
    settled = [entry for entry in churn.values() if entry.commits >= 3]
    return len(settled), sum(1 for entry in settled if len(entry.authors) == 1)


def _qualifying_hotspots(ranked: list[dict[str, Any]]) -> int:
    """Hotspots with both the churn and the complexity to count as pressure."""
    return sum(1 for item in ranked if item["commits"] >= 5 and item["complexity"] >= 50)


def _code_coupling_pairs(pairs: list[dict[str, Any]]) -> int:
    """Coupled pairs in which every file is source code rather than prose or config."""
    return sum(
        1
        for pair in pairs
        if all(PurePosixPath(path).suffix in DECLARATION_SUFFIXES for path in pair["files"])
    )


def _co_change_tallies(
    root: Path, since: str, tracked: set[str] | None
) -> tuple[dict[str, int], dict[tuple[str, str], int]]:
    """How often each file was touched, and each pair touched together."""
    touches: dict[str, int] = {}
    together: dict[tuple[str, str], int] = {}
    for _, files in _commits(root, since):
        # Judge the sweep filter on the commit's *raw* size, before the
        # tracked filter. A 500-file dependency bump that happens to
        # touch 25 tracked files is still a sweep, and letting it through
        # would couple those 25 files to each other by pure coincidence.
        if len({path for path, _, _ in files}) > MAX_FILES_PER_COMMIT:
            continue
        paths = {path for path, _, _ in files if tracked is None or path in tracked}
        for path in paths:
            touches[path] = touches.get(path, 0) + 1
        for pair in combinations(sorted(paths), 2):
            together[pair] = together.get(pair, 0) + 1
    return touches, together


def _confident_pairs(
    touches: dict[str, int], together: dict[tuple[str, str], int]
) -> list[dict[str, Any]]:
    """Pairs that clear both bars, unsorted.

    Support alone ranks the busiest files. Confidence — the share of the
    rarer file's commits that also touched the other — is what makes the
    pair a relationship rather than a coincidence of traffic.
    """
    coupled = []
    for (left, right), support in together.items():
        if support < MIN_COUPLING_SUPPORT:
            continue
        confidence = support / min(touches[left], touches[right])
        if confidence < MIN_COUPLING_CONFIDENCE:
            continue
        coupled.append({
            "files": [left, right],
            "co_changes": support,
            "confidence": round(confidence, 3),
        })
    return coupled


def change_coupling(
    root: Path,
    since: str = DEFAULT_SINCE,
    tracked: set[str] | None = None,
    limit: int | None = 25,
) -> list[dict[str, Any]]:
    """Pairs of files that keep changing together.

    Reported with *confidence* as well as support, because raw
    co-change counts just rank the busiest files. Confidence is the
    share of one file's commits that also touched the other, so a pair
    only surfaces when the relationship is most of what one of them
    does.
    """
    touches, together = _co_change_tallies(root, since, tracked)
    coupled = _confident_pairs(touches, together)
    coupled.sort(
        key=lambda item: (-_as_number(item["co_changes"]),
                          -_as_number(item["confidence"]),
                          str(item["files"])),
    )
    return coupled if limit is None else coupled[:limit]

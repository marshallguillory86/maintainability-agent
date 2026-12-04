"""Characterize the report block produced by ``history_section``.

Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from _git_path import GIT_PATH

from maintainability_audit._metrics_types import FileMetric, FunctionMetric
from maintainability_audit.history import history_section


def _git(path: Path, *args: str, author: str = "alice") -> None:
    subprocess.run(
        ["git", *args],
        cwd=path,
        check=True,
        capture_output=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": author,
            "GIT_AUTHOR_EMAIL": f"{author}@example.test",
            "GIT_COMMITTER_NAME": author,
            "GIT_COMMITTER_EMAIL": f"{author}@example.test",
            "PATH": GIT_PATH,
            "HOME": str(path),
        },
    )


def _repo(path: Path) -> Path:
    path.mkdir()
    _git(path, "init", "--quiet")
    return path


def _commit(path: Path, message: str, *, author: str = "alice", **files: str) -> None:
    for name, content in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(path, "add", "-A", author=author)
    _git(path, "commit", "--quiet", "-m", message, author=author)


def _file_metrics() -> list[FileMetric]:
    return [
        FileMetric(path=path, lines=10, status="ok")
        for path in ("solo.py", "mixed.py", "left.py", "right.py")
    ]


def _function_metrics() -> list[FunctionMetric]:
    weights = {"solo.py": 60, "mixed.py": 80, "left.py": 40, "right.py": 50}
    return [
        FunctionMetric(
            path=path,
            name="run",
            start_line=1,
            lines=2,
            complexity=1,
            status="ok",
            cognitive=cognitive,
        )
        for path, cognitive in weights.items()
    ]


EXPECTED_HISTORY = {
    "window": "10 years ago",
    "commits_in_window": 15,
    "commits_considered": 15,
    "files_changed": 4,
    "hotspots": [
        {
            "file": "mixed.py",
            "commits": 6,
            "lines_changed": 11,
            "complexity": 80,
            "authors": 2,
            "score": 480,
        },
        {
            "file": "right.py",
            "commits": 5,
            "lines_changed": 9,
            "complexity": 50,
            "authors": 2,
            "score": 250,
        },
        {
            "file": "left.py",
            "commits": 5,
            "lines_changed": 9,
            "complexity": 40,
            "authors": 2,
            "score": 200,
        },
        {
            "file": "solo.py",
            "commits": 3,
            "lines_changed": 5,
            "complexity": 60,
            "authors": 1,
            "score": 180,
        },
    ],
    "change_coupling": [
        {
            "files": ["left.py", "right.py"],
            "co_changes": 5,
            "confidence": 1.0,
        },
    ],
    "qualifying_hotspots": 2,
    "code_coupling_pairs": 1,
    "multi_commit_files": 4,
    "single_author_files": 1,
}


def test_history_section_characterizes_current_git_history_shape(tmp_path: Path) -> None:
    root = _repo(tmp_path / "repo")

    for index in range(3):
        _commit(root, f"solo {index}", **{"solo.py": f"value = {index}\n"})
    for index in range(3):
        _commit(root, f"mixed alice {index}", **{"mixed.py": f"value = {index}\n"})
    for index in range(3, 6):
        _commit(
            root,
            f"mixed bob {index}",
            author="bob",
            **{"mixed.py": f"value = {index}\n"},
        )
    for index in range(5):
        _commit(
            root,
            f"pair {index}",
            author="alice" if index % 2 == 0 else "bob",
            **{
                "left.py": f"left = {index}\n",
                "right.py": f"right = {index}\n",
            },
        )
    _commit(root, "documentation", **{"README.md": "# notes\n"})

    result = history_section(
        root,
        _file_metrics(),
        _function_metrics(),
        since="10 years ago",
    )

    assert result == EXPECTED_HISTORY


def test_history_section_returns_none_without_git_history(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    assert history_section(empty, _file_metrics(), _function_metrics(), since="10 years ago") is None

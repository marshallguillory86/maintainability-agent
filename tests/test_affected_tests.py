"""Contract tests for selecting the tests affected by a change."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "tools" / "affected_tests.py"


def _affected_tests():
    if not MODULE_PATH.is_file():
        pytest.fail(f"missing module under test: {MODULE_PATH}")
    spec = importlib.util.spec_from_file_location("affected_tests_under_test", MODULE_PATH)
    if spec is None or spec.loader is None:
        pytest.fail(f"could not load module under test: {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def _select(tmp_path: Path, files: dict[str, str], changed: list[str]) -> list[str]:
    root = _repo(tmp_path, files)
    return _affected_tests().select(changed, root)


def test_changed_test_selects_itself(tmp_path: Path) -> None:
    assert _select(tmp_path, {"tests/test_x.py": "def test_x(): pass\n"}, ["tests/test_x.py"]) == [
        "tests/test_x.py"
    ]


def test_changed_python_module_selects_direct_importers(tmp_path: Path) -> None:
    files = {
        "src/pkg/mod.py": "VALUE = 1\n",
        "tests/test_direct.py": "from pkg import mod\n",
        "tests/test_other.py": "def test_other(): pass\n",
    }
    assert _select(tmp_path, files, ["src/pkg/mod.py"]) == ["tests/test_direct.py"]


def test_changed_python_module_selects_transitive_importers_with_absolute_imports(
    tmp_path: Path,
) -> None:
    files = {
        "src/pkg/leaf.py": "VALUE = 1\n",
        "src/pkg/middle.py": "from pkg import leaf\n",
        "tests/test_transitive.py": "from pkg import middle\n",
        "tests/test_other.py": "def test_other(): pass\n",
    }
    assert _select(tmp_path, files, ["src/pkg/leaf.py"]) == ["tests/test_transitive.py"]


def test_changed_python_module_selects_transitive_importers_with_relative_imports(
    tmp_path: Path,
) -> None:
    files = {
        "src/pkg/leaf.py": "VALUE = 1\n",
        "src/pkg/middle.py": "from . import leaf\n",
        "tests/test_transitive.py": "from pkg import middle\n",
        "tests/test_other.py": "def test_other(): pass\n",
    }
    assert _select(tmp_path, files, ["src/pkg/leaf.py"]) == ["tests/test_transitive.py"]


def test_unrelated_test_is_not_selected(tmp_path: Path) -> None:
    files = {
        "src/pkg/mod.py": "VALUE = 1\n",
        "tests/test_related.py": "from pkg import mod\n",
        "tests/test_unrelated.py": "def test_unrelated(): pass\n",
    }
    assert _select(tmp_path, files, ["src/pkg/mod.py"]) == ["tests/test_related.py"]


def test_changed_non_python_file_selects_tests_that_mention_its_repo_path(
    tmp_path: Path,
) -> None:
    files = {
        "config/schema.json": "{}\n",
        "tests/test_config.py": 'SCHEMA = "config/schema.json"\n',
        "tests/test_other.py": "def test_other(): pass\n",
    }
    assert _select(tmp_path, files, ["config/schema.json"]) == ["tests/test_config.py"]


def test_changed_non_python_file_reaches_only_code_string_references(
    tmp_path: Path,
) -> None:
    files = {
        "src/pkg/a.py": '"""See docs/notes.md for details."""\n',
        "src/pkg/b.py": 'PATH = "docs/notes.md"\n',
        "tests/test_a.py": "from pkg import a\n",
        "tests/test_b.py": "from pkg import b\n",
    }
    assert _select(tmp_path, files, ["docs/notes.md"]) == ["tests/test_b.py"]


def test_changed_tool_selects_importers_and_path_mentions(tmp_path: Path) -> None:
    files = {
        "tools/x.py": "VALUE = 1\n",
        "tests/test_imports_tool.py": "from tools import x\n",
        "tests/test_mentions_tool.py": 'TOOL = "tools/x.py"\n',
        "tests/test_other.py": "def test_other(): pass\n",
    }
    assert _select(tmp_path, files, ["tools/x.py"]) == [
        "tests/test_imports_tool.py",
        "tests/test_mentions_tool.py",
    ]


def _global_change_files() -> dict[str, str]:
    return {
        "tests/test_b.py": "def test_b(): pass\n",
        "tests/test_a.py": "def test_a(): pass\n",
    }


def test_conftest_change_selects_every_test(tmp_path: Path) -> None:
    assert _select(tmp_path, _global_change_files(), ["tests/conftest.py"]) == [
        "tests/test_a.py",
        "tests/test_b.py",
    ]


def test_pyproject_change_selects_every_test(tmp_path: Path) -> None:
    assert _select(tmp_path, _global_change_files(), ["pyproject.toml"]) == [
        "tests/test_a.py",
        "tests/test_b.py",
    ]


def test_local_gate_change_selects_every_test(tmp_path: Path) -> None:
    assert _select(tmp_path, _global_change_files(), ["tools/local-gate.sh"]) == [
        "tests/test_a.py",
        "tests/test_b.py",
    ]


def test_affected_tests_change_selects_every_test(tmp_path: Path) -> None:
    assert _select(tmp_path, _global_change_files(), ["tools/affected_tests.py"]) == [
        "tests/test_a.py",
        "tests/test_b.py",
    ]


def test_no_changes_selects_nothing(tmp_path: Path) -> None:
    assert _select(tmp_path, {"tests/test_x.py": "def test_x(): pass\n"}, []) == []


def test_cli_prints_selected_paths_one_per_line_for_git_diff(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        {
            "src/pkg/mod.py": "VALUE = 1\n",
            "tests/test_mod.py": "from pkg import mod\n",
        },
    )
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=root, check=True)
    (root / "src/pkg/mod.py").write_text("VALUE = 2\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(MODULE_PATH), "--base", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["tests/test_mod.py"]


def test_changed_since_includes_committed_change_when_worktree_matches_fork(
    tmp_path: Path,
) -> None:
    """The selector must see committed changes, not only the worktree diff."""
    root = _repo(tmp_path, {"src/pkg/mod.py": "VALUE = 1\n"})
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=root, check=True)
    subprocess.run(["git", "branch", "fork"], cwd=root, check=True)
    (root / "src/pkg/mod.py").write_text("VALUE = 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "change"], cwd=root, check=True)
    (root / "src/pkg/mod.py").write_text("VALUE = 1\n", encoding="utf-8")

    module = _affected_tests()
    assert module._changed_since("fork", root) == ["src/pkg/mod.py"]


def test_module_imported_by_nested_conftest_selects_tests_below_that_conftest(
    tmp_path: Path,
) -> None:
    files = {
        "src/pkg/mod.py": "VALUE = 1\n",
        "tests/sub/conftest.py": "from pkg import mod\n",
        "tests/sub/test_one.py": "def test_one(): pass\n",
        "tests/sub/test_two.py": "def test_two(): pass\n",
        "tests/test_other.py": "def test_other(): pass\n",
    }
    assert _select(tmp_path, files, ["src/pkg/mod.py"]) == [
        "tests/sub/test_one.py",
        "tests/sub/test_two.py",
    ]


def test_changed_document_selects_tests_that_list_the_docs_directory(tmp_path: Path) -> None:
    files = {
        "docs/changed.md": "# Changed\n",
        "tests/test_rendered_docs.py": 'for path in (root / "docs").glob("*.md"):\n    pass\n',
        "tests/test_docs_links.py": 'for path in root.glob("docs/*.md"):\n    pass\n',
        "tests/test_other.py": "def test_other(): pass\n",
    }
    assert _select(tmp_path, files, ["docs/changed.md"]) == [
        "tests/test_docs_links.py",
        "tests/test_rendered_docs.py",
    ]

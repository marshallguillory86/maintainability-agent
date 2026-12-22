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


def test_the_nearest_tests_are_selected_and_the_distant_ones_are_left_to_ci(tmp_path: Path) -> None:
    """A push runs the tests nearest the change; the pull request runs them all."""
    files = {
        "src/pkg/leaf.py": "VALUE = 1\n",
        "src/pkg/middle.py": "from pkg import leaf\n",
        "tests/test_leaf.py": "from pkg import leaf\n",
        "tests/test_middle.py": "from pkg import middle\n",
    }
    assert _select(tmp_path, files, ["src/pkg/leaf.py"]) == ["tests/test_leaf.py"]


@pytest.mark.parametrize("statement", ["from pkg import leaf", "from . import leaf"])
def test_a_module_no_test_imports_selects_the_nearest_tests_through_its_importers(
    tmp_path: Path, statement: str,
) -> None:
    """No change goes untested here because nobody wrote it a test of its own."""
    files = {
        "src/pkg/leaf.py": "VALUE = 1\n",
        "src/pkg/middle.py": f"{statement}\n",
        "src/pkg/outer.py": "from pkg import middle\n",
        "tests/test_middle.py": "from pkg import middle\n",
        "tests/test_outer.py": "from pkg import outer\n",
    }
    assert _select(tmp_path, files, ["src/pkg/leaf.py"]) == ["tests/test_middle.py"]


def test_each_changed_module_finds_its_own_nearest_tests(tmp_path: Path) -> None:
    """Covers existing behaviour: narrowing must not lose it.

    One well-tested file must not hide that another in the same change has none nearby.
    """
    files = {
        "src/pkg/tested.py": "VALUE = 1\n",
        "src/pkg/untested.py": "VALUE = 1\n",
        "src/pkg/user.py": "from pkg import untested\n",
        "tests/test_tested.py": "from pkg import tested\n",
        "tests/test_user.py": "from pkg import user\n",
    }
    assert _select(tmp_path, files, ["src/pkg/tested.py", "src/pkg/untested.py"]) == [
        "tests/test_tested.py", "tests/test_user.py"]


def test_a_test_helper_passes_the_change_on_to_the_tests_that_use_it(tmp_path: Path) -> None:
    """Covers existing behaviour: a helper must not count as distance now that distance matters."""
    files = {
        "src/pkg/leaf.py": "VALUE = 1\n",
        "tests/_helper.py": "from pkg import leaf\n",
        "tests/test_direct.py": "from pkg import leaf\n",
        "tests/test_through_helper.py": "from _helper import leaf\n",
    }
    assert _select(tmp_path, files, ["src/pkg/leaf.py"]) == [
        "tests/test_direct.py", "tests/test_through_helper.py"]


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


@pytest.mark.parametrize("changed", [
    "tests/conftest.py", "pyproject.toml", "tools/local-gate.sh", "tools/affected_tests.py", "src/pkg/shared.py",
])
def test_no_single_change_runs_the_whole_suite_at_a_push(tmp_path: Path, changed: str) -> None:
    """The full run has one home, the pull request. What every test shares is
    checked here by the tests that name it, and there by all of them."""
    files = {
        "src/pkg/shared.py": "VALUE = 1\n",
        "tests/conftest.py": "from pkg import shared\n",
        "tests/test_a.py": "def test_a(): pass\n",
        "tests/test_names_it.py": f'SUBJECT = Path(__file__).parents[1] / "{changed}"\n',
    }
    assert _select(tmp_path, files, [changed]) == ["tests/test_names_it.py"]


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


def test_a_helper_between_the_change_and_a_nested_conftest_is_no_distance(tmp_path: Path) -> None:
    """Covers existing behaviour: the selector on main reached it at any distance; narrowing must not lose it."""
    files = {
        "src/pkg/mod.py": "VALUE = 1\n",
        "tests/_helper.py": "from pkg import mod\n",
        "tests/sub/conftest.py": "from _helper import mod\n",
        "tests/sub/test_one.py": "def test_one(): pass\n",
        "tests/test_other.py": "def test_other(): pass\n",
    }
    assert _select(tmp_path, files, ["src/pkg/mod.py"]) == ["tests/sub/test_one.py"]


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


def test_a_changed_document_does_not_select_tests_that_read_another_one(tmp_path: Path) -> None:
    """`ROOT / "docs" / "other.md"` names the folder and reads one other file."""
    files = {
        "docs/changed.md": "# Changed\n",
        "docs/other.md": "# Other\n",
        "tests/test_reads_other.py": 'TEXT = (ROOT / "docs" / "other.md").read_text()\n',
        "tests/test_reads_changed.py": 'TEXT = (ROOT / "docs" / "changed.md").read_text()\n',
        "tests/test_sweeps_a_constant.py": 'DOCS = ROOT / "docs"\nALL = sorted(DOCS.rglob("*.md"))\n',
    }
    assert _select(tmp_path, files, ["docs/changed.md"]) == [
        "tests/test_reads_changed.py", "tests/test_sweeps_a_constant.py"]


def test_a_changed_readme_does_not_select_tests_that_write_their_own(tmp_path: Path) -> None:
    files = {
        "README.md": "# Ours\n",
        "tests/test_fixture.py": 'def test_x(tmp_path): (tmp_path / "README.md").write_text("# r")\n',
        "tests/test_reads_ours.py": 'ROOT = Path(__file__).parents[1]\nTEXT = (ROOT / "README.md").read_text()\n',
    }
    assert _select(tmp_path, files, ["README.md"]) == ["tests/test_reads_ours.py"]


def _sources() -> list[str]:
    found = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "src").rglob("*.py"))
    assert found, "no source modules; this check would prove nothing"
    return found


def test_a_change_to_one_file_of_this_repository_stays_small_and_is_still_tested() -> None:
    """The gate runs what a change needs, measured on every module there is.

    It once ran all 376 test files for the median module, because one automatic
    fixture in conftest.py imported the report builder and, through it, most of
    the package. A shared import like that fails here, at the first module past
    the limit: a selector that slow and that wide should not be swept to the end.
    """
    module, sources = _affected_tests(), _sources()
    total = len(list((ROOT / "tests").rglob("test_*.py")))
    untested_here = {"src/maintainability_audit/__main__.py"}  # run as a child process, by package name
    counts, wide = [], []
    for rel in sources:
        selected = len(module.select([rel], ROOT))
        assert selected or rel in untested_here, f"no test, however distant, reaches {rel}"
        assert selected < total / 2, f"{rel} runs {selected} of {total} test files"
        counts.append(selected)
        # Shared code such as config.py really is imported by many tests; most is not.
        wide += [rel] if selected > total * 0.10 else []
        assert len(wide) <= len(sources) * 0.12, f"these select more than a tenth of the suite: {wide}"
    median = sorted(counts)[len(counts) // 2]
    assert median <= total * 0.05, f"the median module selects {median} of {total} test files"


@pytest.mark.parametrize("path", [
    "docs/roadmap.md", "docs/html/roadmap.html",
    "tests/conftest.py", "pyproject.toml", "tools/local-gate.sh", "tools/affected_tests.py", "tools/affected_tests.json",
])
def test_a_change_outside_the_package_stays_small_and_is_still_tested(path: str) -> None:
    assert (ROOT / path).is_file()
    total = len(list((ROOT / "tests").rglob("test_*.py")))
    assert 0 < len(_affected_tests().select([path], ROOT)) <= total * 0.10


def test_the_shared_fixtures_do_not_load_the_report_builder() -> None:
    """conftest runs for every test, so what it imports, every test depends on."""
    module = _affected_tests()
    imported = module._imports_of(ROOT, "tests/conftest.py")
    assert "maintainability_audit._security_delegate" in imported, "the delegate stub is gone; read this test again"
    assert not imported & {f"maintainability_audit.{name}" for name in ("report", "cli", "mcp_server", "_mcp_gate")}


@pytest.mark.parametrize("read", ['Path("README.md").read_text()', 'open("README.md").read()'])
def test_a_test_that_reads_our_readme_from_the_working_directory_is_selected(tmp_path: Path, read: str) -> None:
    """pytest runs from the repository root, so a bare relative path is ours too."""
    files = {
        "README.md": "# Ours\n",
        "tests/test_reads_ours.py": f"TEXT = {read}\n",
        "tests/test_writes_its_own.py": 'def test_x(tmp_path): (tmp_path / "README.md").write_text("# r")\n',
    }
    assert _select(tmp_path, files, ["README.md"]) == ["tests/test_reads_ours.py"]

"""What the operator excludes is in no analyzer's reading (D259).

The built-in scan decides exclusion in one place, `metrics.is_excluded`. The
analyzers were each handed the patterns and trusted: the file-list tools
compared a pattern with single path components, lizard received every pattern
joined into one that matches nothing, and nothing filtered what came back. So
excluded files were reported as the operator's own.

The oracle here is `is_excluded`'s meaning, over each spelling the
configuration accepts.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from maintainability_audit._adapters import Exclusions, Extraction
from maintainability_audit._analysis import _ours_only_extraction as ours_only_extraction
from maintainability_audit._metric_adapters import expand_files
from maintainability_audit._metrics_types import Finding, Measurement
from maintainability_audit._runner import locate, run
from maintainability_audit._tool_adapters import adapter_for

#: One spelling of each kind, and the file it excludes.
SPELLINGS = {
    "migrations/": "app/migrations/m1.py",
    "src/gen/": "src/gen/made.py",
    "**/snap/": "a/b/snap/s.py",
    "*_pb2.py": "src/thing_pb2.py",
    "tests/fixtures/*/*.py": "tests/fixtures/one/bad.py",
    "node_modules": "ui/node_modules/dep.py",
}
KEPT = ("src/app.py", "src/generated_by_hand.py", "migrations_tool.py")


def _tree(root: Path) -> Path:
    # Each file differs: lizard reads identical files once.
    for number, rel in enumerate((*SPELLINGS.values(), *KEPT)):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"def f{number}(a):\n    return a + {number}\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("pattern", SPELLINGS)
def test_a_file_list_leaves_out_what_the_operator_excluded(pattern: str, tmp_path: Path) -> None:
    root = _tree(tmp_path / "repo")

    named = {Path(p).relative_to(root).as_posix() for p in expand_files(root, Exclusions((pattern,)))}

    assert SPELLINGS[pattern] not in named
    assert set(KEPT) <= named


def test_a_repository_below_an_excluded_name_is_still_read(tmp_path: Path) -> None:
    """`build/` excludes a folder in the repository, not the folder it sits in."""
    root = _tree(tmp_path / "build" / "repo")

    named = {Path(p).relative_to(root).as_posix() for p in expand_files(root, Exclusions(("build/",)))}

    assert set(KEPT) <= named


@pytest.mark.parametrize("absolute", [True, False])
@pytest.mark.parametrize("pattern", SPELLINGS)
def test_an_excluded_path_a_tool_reports_anyway_is_dropped(
    pattern: str, absolute: bool, tmp_path: Path
) -> None:
    root = _tree(tmp_path / "repo")

    def spelled(rel: str) -> str:
        return str(root / rel) if absolute else rel

    paths = [spelled(SPELLINGS[pattern]), *(spelled(rel) for rel in KEPT)]
    reported = Extraction(
        measurements=tuple(Measurement("cyclomatic_complexity", p, 9.0, "lizard", p) for p in paths),
        findings=tuple(Finding("style", p, 1, "m", "ruff") for p in paths),
    )

    kept = ours_only_extraction(reported, root, adapter_for("lizard"), Exclusions((pattern,)), None)

    assert [m.path for m in kept.measurements] == paths[1:]
    assert [f.path for f in kept.findings] == paths[1:]


def test_an_excluded_symlink_is_dropped_wherever_it_points(tmp_path: Path) -> None:
    """The path the tool reported is the one the operator's pattern is about."""
    root = _tree(tmp_path / "repo")
    outside = tmp_path / "elsewhere.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    link = root / "vendor" / "linked.py"
    link.parent.mkdir()
    link.symlink_to(outside)
    reported = Extraction(findings=(Finding("style", str(link), 1, "m", "ruff"),))

    kept = ours_only_extraction(reported, root, adapter_for("ruff"), Exclusions(("vendor/",)), None)

    assert kept.findings == ()


def test_a_whole_tree_rate_and_a_path_outside_the_tree_are_kept(tmp_path: Path) -> None:
    """A rate names no file, and an unplaceable path is not evidence of exclusion.

    Covers existing behaviour: the filter must not start dropping these.
    """
    root = _tree(tmp_path / "repo")
    rate = Measurement("duplication", "<tree>", 3.0, "jscpd", "")
    outside = Finding("style", str(tmp_path / "migrations" / "x.py"), 1, "m", "ruff")

    kept = ours_only_extraction(
        Extraction(measurements=(rate,), findings=(outside,)), root,
        adapter_for("ruff"), Exclusions(("migrations/",)), None)

    assert kept.measurements == (rate,)
    assert kept.findings == (outside,)


def test_lizard_is_told_each_exclusion_separately(tmp_path: Path) -> None:
    """Joined by commas they are one pattern, which matches nothing."""
    root = _tree(tmp_path / "repo")

    argv = adapter_for("lizard").invocation(
        root, excludes=Exclusions(("migrations/", "*_pb2.py"), ("lib",))).argv

    assert not [token for token in argv if "," in token]
    assert argv.count("--exclude") >= 3


@pytest.mark.skipif(locate("lizard") is None, reason="lizard is not installed here")
def test_lizard_itself_skips_the_excluded_files(tmp_path: Path) -> None:
    root = _tree(tmp_path / "repo")
    adapter = adapter_for("lizard")
    excludes = Exclusions(("migrations/", "src/gen/", "*_pb2.py"))

    read = adapter.parse(run("lizard", adapter.invocation(root, excludes=excludes)))

    paths = {Path(m.path).relative_to(root).as_posix() for m in read.measurements}
    assert paths, f"lizard read nothing: {read.parse_error}"
    assert not paths & {"app/migrations/m1.py", "src/gen/made.py", "src/thing_pb2.py"}
    assert set(KEPT) <= paths


def test_interrogate_is_told_where_a_nested_exclusion_is(tmp_path: Path) -> None:
    """Its answer is one rate for the tree, so nothing can be filtered afterwards."""
    root = _tree(tmp_path / "repo")

    argv = adapter_for("interrogate").invocation(
        root, excludes=Exclusions(("migrations/", "*_pb2.py"))).argv

    assert str(root / "app" / "migrations") in argv
    assert str(root / "src" / "thing_pb2.py") in argv
    assert str(root / "src" / "app.py") not in argv

"""An audit of a change reports the change, and does not read the rest twice (D262).

``--changed-only`` never told the external analyzers what had changed. Each read
the whole tree, one after another, and findings from files nobody touched were
reported as part of the change. The security scan then ran after all of them.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from maintainability_audit import _analysis, _runner, _security_delegate
from maintainability_audit._adapters import BaseAdapter, Extraction
from maintainability_audit._generic import DECLARED, declared_adapter, sarif_path
from maintainability_audit._metric_adapters import expand_files
from maintainability_audit._metrics_types import Finding, Measurement
from maintainability_audit._pipeline_results import add_pipeline_results
from maintainability_audit._ratio_adapters import JscpdAdapter
from maintainability_audit._runner import Outcome, ToolResult
from maintainability_audit._selection import Selected
from maintainability_audit._tool_adapters import ADAPTERS
from maintainability_audit.cli import main
from maintainability_audit.config import load_config
from maintainability_audit.git_tools import changed_paths
from maintainability_audit.report import build_report

WAIT = 20  # seconds; only a deadlock reaches it
#: The hand-written adapters and the ones declared as data.
EVERY_ADAPTER = {**{slug: make() for slug, make in ADAPTERS.items()},
                 **{slug: declared_adapter(slug) for slug in DECLARED}}


def _selected(adapter: BaseAdapter) -> Selected:
    return Selected(tool={"slug": adapter.slug}, adapter=adapter, reads=("python",))


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
                   cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".secure-code").mkdir(parents=True)
    (root / ".secure-code" / "history.jsonl").write_text("{}\n", encoding="utf-8")
    for name in ("changed.py", "untouched.py"):
        (root / name).write_text("import os\n", encoding="utf-8")
    (root / "README.md").write_text("# r\n", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "start")
    return root


class _Tool(BaseAdapter):
    """Reports one finding and one reading for every file, and one rate for the tree.

    ``whole`` walks the tree itself; otherwise it is handed a file list, as
    multimetric and pydocstyle are, in a full audit too.
    """

    def __init__(self, root: Path, *, whole: bool) -> None:
        super().__init__(slug="fake", emits="both", executable="fake", concepts=("style",))
        self._whole = whole
        self._root = root

    def target_files(self, root: Path, excludes=()) -> tuple[str, ...] | None:
        return None if self._whole else expand_files(root, excludes, (".py",))

    def _read(self, result: ToolResult) -> Extraction:
        paths = [str(self._root / name) for name in ("changed.py", "untouched.py")]
        return Extraction(
            findings=tuple(Finding(tool="fake", rule="r", path=p, line=1, message="m", concept="style")
                           for p in paths),
            measurements=tuple(Measurement(concept="style", unit=p, value=1.0, tool="fake", path=p)
                               for p in (*paths, "")),
        )


@pytest.fixture
def analyze_with(monkeypatch: pytest.MonkeyPatch, repo: Path):
    """Run the real analysis over one fake tool; returns it and the argv of each run."""
    def go(*, whole: bool, only_paths: set[str] | None):
        runs: list[tuple[str, ...]] = []

        def fake_run(slug, invocation, **_):
            runs.append(tuple(invocation.argv))
            return ToolResult(slug=slug, outcome=Outcome.RAN, stdout="[]", exit_code=0)

        chosen = _selected(_Tool(repo, whole=whole))
        monkeypatch.setattr(_analysis, "run", fake_run)
        monkeypatch.setattr(_analysis, "select_runnable", lambda *_, **__: ([chosen], []))
        probe = SimpleNamespace(check=lambda *_: SimpleNamespace(usable=True, version="1", outcome=Outcome.RAN, detail=""))
        config = load_config(None)
        return _analysis.analyze(repo, config, probe, only_paths=only_paths), runs
    return go


def _names(items) -> set[str]:
    return {Path(item.path).name for item in items}


def test_a_tool_that_is_handed_a_file_list_is_handed_only_the_change(analyze_with, repo: Path) -> None:
    _, (argv,) = analyze_with(whole=False, only_paths={"changed.py"})
    assert str(repo / "changed.py") in argv
    assert str(repo) not in argv
    assert not any("untouched.py" in part for part in argv)


def test_a_tool_that_finds_its_own_files_runs_exactly_as_in_a_full_audit(analyze_with, repo: Path) -> None:
    """Its own excludes, file kinds and settings then hold, because nothing about the run differs."""
    _, changed_only = analyze_with(whole=True, only_paths={"changed.py"})
    _, full = analyze_with(whole=True, only_paths=None)
    assert changed_only == full
    assert str(repo) in full[0]


@pytest.mark.parametrize("whole", [True, False])
def test_only_what_changed_is_reported_whatever_the_tool_read(analyze_with, whole: bool) -> None:
    analysis, _ = analyze_with(whole=whole, only_paths={"changed.py"})
    assert _names(analysis.findings) == {"changed.py"}
    # The rate for the whole tree, reported with no path, is not about the change either.
    assert _names(analysis.measurements) == {"changed.py"}
    row = next(item for item in analysis.coverage if item.slug == "fake")
    assert (row.findings, row.measurements) == (1, 1), "the coverage row counts what was dropped"


@pytest.mark.parametrize("whole", [True, False])
def test_no_tool_runs_when_nothing_it_reads_changed(analyze_with, whole: bool) -> None:
    analysis, runs = analyze_with(whole=whole, only_paths={"README.md"})
    assert runs == []
    row = next(item for item in analysis.coverage if item.slug == "fake")
    assert row.outcome == "not-applicable"
    assert "chang" in row.detail, "the row does not say why the tool did not run"


def test_a_full_audit_reads_and_reports_everything(analyze_with, repo: Path) -> None:
    analysis, (argv,) = analyze_with(whole=False, only_paths=None)
    assert {str(repo / "changed.py"), str(repo / "untouched.py")} <= set(argv)
    assert _names(analysis.findings) == {"changed.py", "untouched.py"}
    assert len(analysis.measurements) == 3


@pytest.mark.parametrize("slug", ["ruff", "pylint", "radon", "lizard", "multimetric", "pydocstyle", "cohesion", "complexipy"])
def test_no_reading_of_a_changed_file_is_lost(slug: str, repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real tool, both ways: the same evidence about the file that changed."""
    if _runner.locate(slug) is None:
        pytest.skip(f"{slug} is not installed here")
    chosen = _selected(EVERY_ADAPTER[slug])
    (repo / "changed.py").write_text("import os\nimport sys\n\n\ndef f(a):\n    if a:\n        return 1\n    return 2\n\n\n"
                                     "class C:\n    def g(self):\n        self.x = 1\n        return self.x\n",
                                     encoding="utf-8")
    monkeypatch.setattr(_analysis, "select_runnable", lambda *_, **__: ([chosen], []))

    def about_the_change(only_paths):
        found = _analysis.analyze(repo, load_config(None), only_paths=only_paths)
        return {repr(i) for i in (*found.findings, *found.measurements) if Path(i.path).name == "changed.py"}

    full = about_the_change(None)
    assert full, f"{slug} said nothing about the file; this comparison would prove nothing"
    assert about_the_change({"changed.py"}) == full


def _delegate(effect):
    def run(root, **_):
        effect(root)
        return _security_delegate.DelegateRun(None, "stub")
    return run


def test_the_security_scan_runs_beside_the_analyzers(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each waits for the other to have started, so one after the other cannot pass."""
    scanning, analyzing, met = threading.Event(), threading.Event(), []

    def scan(_root):
        scanning.set()
        met.append(analyzing.wait(WAIT))

    def analyze(*_, **__):
        analyzing.set()
        met.append(scanning.wait(WAIT))
        return _analysis.Analysis()

    monkeypatch.setattr("maintainability_audit._analyzer_sections.analyze", analyze)
    monkeypatch.setattr(_security_delegate, "run_security_delegate", _delegate(scan))
    build_report(repo, load_config(None), run_analyzers=True)
    assert met == [True, True]


def test_the_scans_own_history_is_not_blamed_on_an_analyzer(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Covers existing behaviour: the scan appends to a tracked file, now while an analyzer runs beside it."""
    written = threading.Event()

    def scan(root):
        with (root / ".secure-code" / "history.jsonl").open("a", encoding="utf-8") as history:
            history.write("{}\n")
        written.set()

    def slow_tool(slug, invocation, **_):
        assert written.wait(WAIT)
        return ToolResult(slug=slug, outcome=Outcome.RAN, stdout="[]", exit_code=0)

    chosen = _selected(_Tool(repo, whole=True))
    monkeypatch.setattr(_analysis, "run", slow_tool)
    monkeypatch.setattr(_analysis, "select_runnable", lambda *_, **__: ([chosen], []))
    monkeypatch.setattr(BaseAdapter, "installed_version", lambda self: "1")
    monkeypatch.setattr(_analysis.Probe, "check", lambda *_: SimpleNamespace(
        usable=True, version="1", outcome=Outcome.RAN, detail=""))
    monkeypatch.setattr(_security_delegate, "run_security_delegate", _delegate(scan))
    assert build_report(repo, load_config(None), run_analyzers=True)["summary"]


def test_an_analyzer_that_edits_source_beside_the_scan_is_still_named(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Covers existing behaviour: the exception above must stay as narrow as one file."""
    def vandal(slug, invocation, **_):
        (repo / "untouched.py").write_text("", encoding="utf-8")
        return ToolResult(slug=slug, outcome=Outcome.RAN, stdout="[]", exit_code=0)

    monkeypatch.setattr(_analysis, "run", vandal)
    with pytest.raises(_analysis.RepositoryModifiedError, match=r"fake modified.*untouched\.py"):
        _analysis._run_batches(_Tool(repo, whole=True), repo, (), 60)


def test_a_failure_in_the_security_scan_still_reaches_the_caller(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Covers existing behaviour: a thread must not swallow what used to stop the audit."""
    def broken(_root):
        raise RuntimeError("scan broke")

    monkeypatch.setattr(_security_delegate, "run_security_delegate", _delegate(broken))
    with pytest.raises(RuntimeError, match="scan broke"):
        build_report(repo, load_config(None), run_analyzers=False)


# -- nothing is dropped without a word --------------------------------------


@pytest.fixture
def audit(monkeypatch: pytest.MonkeyPatch, repo: Path, tmp_path: Path):
    """Run the command line over one fake whole-tree tool; returns exit code, report and tool runs."""
    def go(*args: str, output_format: str = "json"):
        runs = []

        def fake_run(slug, invocation, **_):
            runs.append(slug)
            return ToolResult(slug=slug, outcome=Outcome.RAN, stdout="[]", exit_code=0)

        chosen = _selected(_Tool(repo, whole=True))
        monkeypatch.setattr(_analysis, "run", fake_run)
        monkeypatch.setattr(_analysis, "select_runnable", lambda *_, **__: ([chosen], []))
        monkeypatch.setattr(_analysis.Probe, "check", lambda *_: SimpleNamespace(
            usable=True, version="1", outcome=Outcome.RAN, detail=""))
        out = tmp_path / f"report.{output_format}"
        code = main(["--root", str(repo), "--analyzers", "--format", output_format, "--output", str(out), *args])
        return code, out.read_text(encoding="utf-8"), runs
    return go


def _commit(repo: Path, message: str = "change") -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def test_the_report_counts_what_it_left_out_by_tool(audit, repo: Path) -> None:
    """A change can cause a finding in a file it does not touch. Hiding that is not honest."""
    (repo / "changed.py").write_text("import sys\n", encoding="utf-8")
    _commit(repo)
    _, text, _ = audit("--changed-only", "HEAD~1...HEAD")
    report = json.loads(text)
    assert {Path(f["path"]).name for f in report["analyzer_findings"]} == {"changed.py"}
    (row,) = [r for r in report["analyzer_coverage"]["by_outcome"]["ran"] if r["tool"] == "fake"]
    assert row["findings_outside_change"] == 1


@pytest.mark.parametrize("output_format", ["markdown", "html"])
def test_a_reader_is_told_what_was_left_out_and_how_to_see_it(audit, repo: Path, output_format: str) -> None:
    (repo / "changed.py").write_text("import sys\n", encoding="utf-8")
    _commit(repo)
    _, text, _ = audit("--changed-only", "HEAD~1...HEAD", output_format=output_format)
    (line,) = [part for part in text.splitlines() if "did not touch" in part]
    assert "fake" in line and "1" in line and "full audit" in line


def test_a_full_audit_claims_to_have_left_nothing_out(audit) -> None:
    """Covers existing behaviour: the sentence is about a change, so a full audit has none."""
    _, text, _ = audit(output_format="markdown")
    assert "did not touch" not in text


# -- a file that is gone is a change ----------------------------------------


def test_a_change_that_only_deletes_still_runs_the_whole_tree_tools(audit, repo: Path) -> None:
    """Deleting the last caller is how code becomes dead."""
    (repo / "changed.py").unlink()
    _commit(repo)
    _, text, runs = audit("--changed-only", "HEAD~1...HEAD")
    assert runs == ["fake"]
    (row,) = [r for r in json.loads(text)["analyzer_coverage"]["by_outcome"]["ran"] if r["tool"] == "fake"]
    assert row["findings_outside_change"] == 1


def test_a_file_renamed_out_of_the_language_is_a_change_to_it(audit, repo: Path) -> None:
    """Covers existing behaviour: git names only the new path of a rename; the Python file that went away must count."""
    _git(repo, "mv", "changed.py", "changed.txt")
    _commit(repo)
    _, _, runs = audit("--changed-only", "HEAD~1...HEAD")
    assert runs == ["fake"]


def test_a_tool_that_is_handed_a_file_list_is_never_handed_a_deleted_one(analyze_with, repo: Path) -> None:
    (repo / "changed.py").unlink()
    analysis, runs = analyze_with(whole=False, only_paths={"changed.py"})
    assert runs == []
    assert next(i for i in analysis.coverage if i.slug == "fake").outcome == "not-applicable"


# -- the gate judges the same change ----------------------------------------


@pytest.mark.parametrize(("breached", "code"), [("changed.py", 1), ("untouched.py", 0)])
def test_the_gate_fails_on_the_change_and_only_on_it(audit, repo: Path, breached: str, code: int) -> None:
    """Covers existing behaviour: a whole-tree tool reports both files, and moves the gate for neither."""
    gated = repo / "maintainability-agent.json"
    gated.write_text(json.dumps({"hard_gates": {"fail_on_function_failures": True}}), encoding="utf-8")
    _commit(repo, "gate long functions")
    long_function = "def f():\n" + "    x = 1\n" * 200
    if breached == "untouched.py":
        (repo / breached).write_text(long_function, encoding="utf-8")
        _commit(repo, "before")
        (repo / "changed.py").write_text("import sys\n", encoding="utf-8")
    else:
        (repo / breached).write_text(long_function, encoding="utf-8")
    _commit(repo)
    result, _, runs = audit("--changed-only", "HEAD~1...HEAD", "--fail-on-gate", "--config", str(gated))
    assert runs == ["fake"]
    assert result == code


# -- what the first version of this fix got wrong ----------------------------


def test_the_scans_history_does_not_implicate_a_file_that_was_already_edited(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The person's own uncommitted edit is there before and after; nothing touched it."""
    (repo / "untouched.py").write_text("import json\n", encoding="utf-8")

    def scan_appends(slug, invocation, **_):
        with (repo / ".secure-code" / "history.jsonl").open("a", encoding="utf-8") as history:
            history.write("{}\n")
        return ToolResult(slug=slug, outcome=Outcome.RAN, stdout="[]", exit_code=0)

    monkeypatch.setattr(_analysis, "run", scan_appends)
    _analysis._run_batches(_Tool(repo, whole=True), repo, (), 60)


def test_a_changed_notebook_is_still_linted(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ruff reads notebooks, so a full audit reports them; an audit of the change must too."""
    if _runner.locate("ruff") is None:
        pytest.skip("ruff is not installed here")
    cell = {"cell_type": "code", "execution_count": None, "id": "a", "metadata": {}, "outputs": [], "source": ["import os\n"]}
    (repo / "changed.ipynb").write_text(json.dumps(
        {"cells": [cell], "metadata": {"language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}),
        encoding="utf-8")
    monkeypatch.setattr(_analysis, "select_runnable", lambda *_, **__: ([_selected(EVERY_ADAPTER["ruff"])], []))

    def about_the_notebook(only_paths):
        found = _analysis.analyze(repo, load_config(None), only_paths=only_paths).findings
        return {repr(f) for f in found if f.path.endswith("changed.ipynb")}

    full = about_the_notebook(None)
    assert full, "ruff said nothing about the notebook; this comparison would prove nothing"
    assert about_the_notebook({"changed.ipynb"}) == full


@pytest.mark.parametrize("whole", [True, False])
def test_a_tool_is_credited_only_with_the_languages_that_changed(
    repo: Path, monkeypatch: pytest.MonkeyPatch, whole: bool,
) -> None:
    """A Python change is no evidence that anything examined the C++ beside it."""
    (repo / "other.cpp").write_text("int main() { return 0; }\n", encoding="utf-8")
    chosen = Selected(tool={"slug": "fake"}, adapter=_Tool(repo, whole=whole), reads=("python", "cpp"))
    monkeypatch.setattr(_analysis, "select_runnable", lambda *_, **__: ([chosen], []))
    monkeypatch.setattr(_analysis, "run", lambda slug, invocation, **_: ToolResult(
        slug=slug, outcome=Outcome.RAN, stdout="[]", exit_code=0))
    probe = SimpleNamespace(check=lambda *_: SimpleNamespace(usable=True, version="1", outcome=Outcome.RAN, detail=""))

    def languages(only_paths):
        found = _analysis.analyze(repo, load_config(None), probe, only_paths=only_paths)
        return set(next(item for item in found.coverage if item.slug == "fake").languages)

    assert languages({"changed.py"}) == {"python"}
    assert languages(None) == {"python", "cpp"}


@pytest.mark.parametrize("spelling", ["plain", "file-url", "file-url-with-a-space"])
def test_a_declared_result_about_a_changed_file_is_kept_however_it_spells_the_path(repo: Path, spelling: str) -> None:
    """SARIF writes locations as URIs, and many tools write absolute `file:///` ones."""
    name = "a changed.py" if spelling == "file-url-with-a-space" else "changed.py"
    (repo / name).write_text("import os\n", encoding="utf-8")
    uri = name if spelling == "plain" else (repo / name).resolve().as_uri()
    (repo / "out.sarif").write_text(json.dumps({"version": "2.1.0", "runs": [{
        "tool": {"driver": {"name": "Other"}},
        "results": [{"ruleId": "R1", "message": {"text": "m"}, "locations": [{"physicalLocation": {
            "artifactLocation": {"uri": uri}, "region": {"startLine": 1}}}]}]}]}), encoding="utf-8")
    analysis = _analysis.Analysis(concerns=("all",), languages={"Python": "python"},
                                  scored_languages=("Python",), only_paths={name})
    add_pipeline_results(analysis, repo, {"analyzers": {"pipeline_results": [
        {"path": "out.sarif", "covers": ["style"]}]}})
    assert len(analysis.findings) == 1


@pytest.mark.parametrize(("uri", "path"), [
    ("src/C#/App.cs", "src/C#/App.cs"),
    ("src/what?.py", "src/what?.py"),
    ("src/a%20b.py", "src/a b.py"),
    ("src/caf%C3%A9.py", "src/café.py"),
    ("src/100%.py", "src/100%.py"),
    ("file:///repo/C%23/App.cs", "/repo/C#/App.cs"),
    ("file://localhost/repo/a.py", "/repo/a.py"),
    ("https://example.invalid/a%20b.py", "https://example.invalid/a%20b.py"),
])
def test_a_sarif_location_becomes_the_path_it_names(uri: str, path: str) -> None:
    """Some tools write a raw `#` or `?` where the standard wants it escaped."""
    assert sarif_path(uri) == path


# -- what the code review of the pull request found --------------------------


def test_a_file_the_project_excludes_is_not_reported_because_it_changed(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ruff ignores its own exclude for a file named on the command line."""
    if _runner.locate("ruff") is None:
        pytest.skip("ruff is not installed here")
    (repo / "ruff.toml").write_text('extend-exclude = ["changed.py"]\n', encoding="utf-8")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(_analysis, "select_runnable", lambda *_, **__: ([_selected(EVERY_ADAPTER["ruff"])], []))

    def findings(only_paths):
        found = _analysis.analyze(repo, load_config(None), only_paths=only_paths).findings
        return {repr(f) for f in found if Path(f.path).name == "changed.py"}

    assert findings({"changed.py"}) == findings(None)


@pytest.mark.parametrize("prose", ["README.md", "notes.rst", "LICENSE.txt"])
def test_a_change_to_prose_alone_runs_no_tool(analyze_with, prose: str) -> None:
    _, runs = analyze_with(whole=True, only_paths={prose})
    assert runs == []


def test_a_change_to_a_tools_settings_runs_the_tool(analyze_with) -> None:
    """Settings decide what is found everywhere; a kind of file nobody knows is no reason to skip."""
    analysis, runs = analyze_with(whole=True, only_paths={"pyproject.toml"})
    assert len(runs) == 1
    assert next(i for i in analysis.coverage if i.slug == "fake").findings_outside_change == 2


@pytest.mark.parametrize(("first", "second"), [("changed.py", "untouched.py"), ("untouched.py", "changed.py")])
def test_a_copy_added_by_the_change_is_reported_whichever_side_the_tool_names_first(
    repo: Path, monkeypatch: pytest.MonkeyPatch, first: str, second: str,
) -> None:
    adapter = JscpdAdapter()

    def fake_run(slug, invocation, **_):
        clone = {"lines": 9, "firstFile": {"name": str(repo / first), "start": 1},
                 "secondFile": {"name": str(repo / second), "start": 40}}
        (adapter.scratch() / "jscpd-report.json").write_text(json.dumps(
            {"duplicates": [clone], "statistics": {"total": {"percentage": 1}}}), encoding="utf-8")
        return ToolResult(slug=slug, outcome=Outcome.RAN, exit_code=0)

    monkeypatch.setattr(_analysis, "run", fake_run)
    monkeypatch.setattr(_analysis, "select_runnable", lambda *_, **__: ([_selected(adapter)], []))
    probe = SimpleNamespace(check=lambda *_: SimpleNamespace(usable=True, version="1", outcome=Outcome.RAN, detail=""))
    analysis = _analysis.analyze(repo, load_config(None), probe, only_paths={"changed.py"})
    (finding,) = analysis.findings
    assert (Path(finding.path).name, finding.line) == ("changed.py", 1 if first == "changed.py" else 40)
    assert next(i for i in analysis.coverage if i.slug == "jscpd").findings_outside_change == 0


def test_an_audit_of_a_folder_inside_a_repository_sees_its_changes(repo: Path) -> None:
    """git names files from the top of the repository, the audit from the folder it was given."""
    service = repo / "services" / "api"
    service.mkdir(parents=True)
    (service / "app.py").write_text("import os\n", encoding="utf-8")
    (repo / "changed.py").write_text("import sys\n", encoding="utf-8")
    _commit(repo)
    assert changed_paths(service, "HEAD~1...HEAD", both_names=True) == {"app.py"}
    assert changed_paths(repo, "HEAD~1...HEAD", both_names=True) == {"services/api/app.py", "changed.py"}


def test_concerns_a_tool_examined_for_the_change_are_not_called_unexamined(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The TypeScript beside a Python change is not part of what this audit is about."""
    (repo / "page.ts").write_text("export const a = 1;\n", encoding="utf-8")
    chosen = Selected(tool={"slug": "fake"}, adapter=_Tool(repo, whole=True), reads=("python", "typescript"))
    monkeypatch.setattr(_analysis, "select_runnable", lambda *_, **__: ([chosen], []))
    monkeypatch.setattr(_analysis, "run", lambda slug, invocation, **_: ToolResult(
        slug=slug, outcome=Outcome.RAN, stdout="[]", exit_code=0))
    probe = SimpleNamespace(check=lambda *_: SimpleNamespace(usable=True, version="1", outcome=Outcome.RAN, detail=""))
    analysis = _analysis.analyze(repo, load_config(None), probe, only_paths={"changed.py"})
    assert "style" in analysis.measured_concepts()
    assert set(analysis.scored_languages) == {"Python"}


def _declared(repo: Path, results: list[dict], only_paths: set[str]) -> _analysis.Analysis:
    (repo / "out.sarif").write_text(json.dumps({"version": "2.1.0", "runs": [{
        "tool": {"driver": {"name": "Other"}}, "results": results}]}), encoding="utf-8")
    analysis = _analysis.Analysis(concerns=("all",), languages={"Python": "python"},
                                  scored_languages=("Python",), only_paths=only_paths)
    add_pipeline_results(analysis, repo, {"analyzers": {"pipeline_results": [
        {"path": "out.sarif", "covers": ["style"], "languages": ["Python"]}]}})
    return analysis


def _at(uri: str) -> dict:
    return {"ruleId": "R1", "message": {"text": "m"}, "locations": [{"physicalLocation": {
        "artifactLocation": {"uri": uri}, "region": {"startLine": 1}}}]}


def test_a_result_from_another_machine_is_matched_to_the_file_that_changed(repo: Path) -> None:
    """CI writes its own checkout's absolute paths."""
    (repo / "src").mkdir()
    (repo / "src" / "a.py").write_text("import os\n", encoding="utf-8")
    elsewhere = "file:///home/runner/work/app/app/src/"
    analysis = _declared(repo, [_at(elsewhere + "a.py"), _at(elsewhere + "b.py")], {"src/a.py"})
    assert [Path(f.path).name for f in analysis.findings] == ["a.py"]
    assert analysis.coverage[-1].findings_outside_change == 1


def test_a_finding_that_names_no_file_is_kept(repo: Path) -> None:
    """Nothing shows it is about another file, so leaving it out in silence would hide it."""
    analysis = _declared(repo, [{"ruleId": "P1", "message": {"text": "project policy"}}], {"changed.py"})
    assert [f.message for f in analysis.findings] == ["project policy"]


@pytest.mark.parametrize("folder", ["", "services/api"])
def test_the_scans_history_is_recognised_where_the_project_keeps_it(
    repo: Path, monkeypatch: pytest.MonkeyPatch, folder: str,
) -> None:
    root = repo / folder
    (root / "trend").mkdir(parents=True)
    (root / "trend" / "security.jsonl").write_text("{}\n", encoding="utf-8")
    (root / "secure-code-agent.json").write_text(json.dumps(
        {"outputs": {"history_path": "trend/security.jsonl"}}), encoding="utf-8")
    (root / "code.py").write_text("x = 1\n", encoding="utf-8")
    _commit(repo)

    def scan_appends(slug, invocation, **_):
        with (root / "trend" / "security.jsonl").open("a", encoding="utf-8") as history:
            history.write("{}\n")
        return ToolResult(slug=slug, outcome=Outcome.RAN, stdout="[]", exit_code=0)

    monkeypatch.setattr(_analysis, "run", scan_appends)
    _analysis._run_batches(_Tool(repo, whole=True), root, (), 60)


def test_a_failed_audit_does_not_wait_for_the_security_scan(repo: Path, tmp_path: Path) -> None:
    """The scan can run for fifteen minutes; its child must end with the audit that started it."""
    started, finished = tmp_path / "started", tmp_path / "finished"
    script = f"""
import pathlib, sys, time
from maintainability_audit import _analyzer_sections, _runner, _security_delegate as delegate
from maintainability_audit.config import load_config
from maintainability_audit.report import build_report

child = "import pathlib,time; pathlib.Path({str(started)!r}).touch(); time.sleep(25); pathlib.Path({str(finished)!r}).touch()"

def scan(root, **_):
    _runner.run("secure-code-agent", _runner.Invocation(argv=(sys.executable, "-c", child)), timeout_seconds=60)
    return delegate.DelegateRun(None, "stub")

def fail(*_, **__):
    while not pathlib.Path({str(started)!r}).exists():
        time.sleep(0.05)
    raise RuntimeError("analyzer failed")

delegate.run_security_delegate = scan
_analyzer_sections.analyze = fail
build_report(pathlib.Path({str(repo)!r}), load_config(None), run_analyzers=True)
"""
    began = time.monotonic()
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60, check=False)
    assert "analyzer failed" in done.stderr
    assert time.monotonic() - began < 15, "the failure waited for the scan"
    assert not finished.exists()


def test_a_settings_change_runs_no_tool_for_a_language_the_repository_lacks(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Fortran linter over a Python tree examines nothing, and its row would say it ran."""
    seen = []
    monkeypatch.setattr(_analysis, "select_runnable", lambda _pool, _root, inventory, *_, **__: (seen.append(inventory), ([], []))[1])
    _analysis.analyze(repo, load_config(None), only_paths={"pyproject.toml"})
    (inventory,) = seen
    assert inventory.applicable(("python",))
    assert not inventory.applicable(("fortran",))


def test_a_scan_that_can_be_cancelled_still_ends_at_its_time_limit(tmp_path: Path) -> None:
    """A child of the scan's thread is waited on in steps; the whole wait is still limited."""
    finished = tmp_path / "finished"
    child = f"import pathlib,time; time.sleep(8); pathlib.Path({str(finished)!r}).touch()"
    token = _runner.scan_cancelled.set(threading.Event())
    try:
        began = time.monotonic()
        result = _runner.run("scan", _runner.Invocation(argv=(sys.executable, "-c", child)), timeout_seconds=1)
    finally:
        _runner.scan_cancelled.reset(token)
    assert result.outcome is Outcome.TIMED_OUT
    assert time.monotonic() - began < 6
    assert not finished.exists()

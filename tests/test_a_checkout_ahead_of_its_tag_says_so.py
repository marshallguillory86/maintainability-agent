"""A checkout ahead of its release tag reports a version that says so (D249).

`__version__` names the last release. Code run from a git checkout that
has moved past that release's tag `v<version>` is not that release, yet
every surface reported it as one: two scores of one repository, both
labelled 5.1.3, came from different code — one from an editable checkout
already carrying a later fix, one from the published wheel.

The running version is now the release when the code *is* the release —
an installed package, or a checkout exactly at `v<version>` — and
`<version>+dev.<short sha>` (a PEP 440 local version) when it is a
checkout anywhere else. Only this project's own checkout is consulted,
never the git of a repository being audited, and every failure to read
git falls back to the plain version without raising.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

RELEASE = "1.0.0"


def effective_version(package: Path, release: str) -> str:
    from maintainability_audit._effective_version import effective_version as unit

    return unit(package, release)


def _git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=env
    ).stdout.strip()


def _commit(root: Path, name: str) -> str:
    (root / name).write_text(name, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-q", "-m", name)
    return _git(root, "rev-parse", "HEAD")


def _project(root: Path, *, name: str = "maintainability-agent", git: bool = True) -> Path:
    """A source tree laid out like this project's, returning its package dir."""
    package = root / "src" / "maintainability_audit"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(f'__version__ = "{RELEASE}"\n', encoding="utf-8")
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\ndynamic = ["version"]\n', encoding="utf-8")
    if git:
        _git(root, "init", "-q")
        _commit(root, "first")
    return package


def _tag(root: Path, ref: str = "HEAD") -> None:
    _git(root, "-c", "tag.gpgsign=false", "tag", f"v{RELEASE}", ref)


def test_a_checkout_at_its_release_tag_reports_the_plain_version(tmp_path: Path) -> None:
    package = _project(tmp_path)
    _tag(tmp_path)

    assert effective_version(package, RELEASE) == RELEASE


def test_a_checkout_ahead_of_its_tag_reports_a_dev_version_naming_the_commit(
        tmp_path: Path) -> None:
    package = _project(tmp_path)
    _tag(tmp_path)
    head = _commit(tmp_path, "second")

    reported = effective_version(package, RELEASE)

    assert reported == f"{RELEASE}+dev.{head[:7]}"
    # A valid PEP 440 local version, whose public part is the release.
    # (PEP 440's local-segment grammar, checked here without importing
    # `packaging`, which this project does not declare.)
    public, _, local = reported.partition("+")
    assert public == RELEASE
    assert re.fullmatch(r"[a-z0-9]+(\.[a-z0-9]+)*", local), local


def test_a_checkout_whose_release_is_not_tagged_yet_reports_a_dev_version(
        tmp_path: Path) -> None:
    """Between the version bump and the tag the code is not the release either."""
    package = _project(tmp_path)
    head = _git(tmp_path, "rev-parse", "HEAD")

    assert effective_version(package, RELEASE) == f"{RELEASE}+dev.{head[:7]}"


def test_a_detached_head_ahead_of_the_tag_reports_a_dev_version(tmp_path: Path) -> None:
    package = _project(tmp_path)
    _tag(tmp_path)
    head = _commit(tmp_path, "second")
    _git(tmp_path, "checkout", "-q", "--detach", head)

    assert effective_version(package, RELEASE) == f"{RELEASE}+dev.{head[:7]}"


def test_a_detached_head_at_the_tag_reports_the_plain_version(tmp_path: Path) -> None:
    package = _project(tmp_path)
    _tag(tmp_path)
    _commit(tmp_path, "second")
    _git(tmp_path, "checkout", "-q", "--detach", f"v{RELEASE}")

    assert effective_version(package, RELEASE) == RELEASE


def test_an_installed_package_inside_an_audited_repository_reports_the_plain_version(
        tmp_path: Path) -> None:
    """A wheel in a venv inside some other repository: that repository's git is not ours."""
    audited = tmp_path / "audited"
    audited.mkdir()
    _git(audited, "init", "-q")
    _commit(audited, "theirs")
    package = audited / ".venv" / "lib" / "site-packages" / "maintainability_audit"
    package.mkdir(parents=True)

    assert effective_version(package, RELEASE) == RELEASE


def test_another_projects_checkout_is_never_consulted(tmp_path: Path) -> None:
    """Same layout, but the pyproject names another project: not this one's git."""
    package = _project(tmp_path, name="some-other-project")

    assert effective_version(package, RELEASE) == RELEASE


def test_a_source_tree_with_no_git_reports_the_plain_version(tmp_path: Path) -> None:
    package = _project(tmp_path, git=False)

    assert effective_version(package, RELEASE) == RELEASE


def test_git_missing_reports_the_plain_version(tmp_path: Path, monkeypatch) -> None:
    package = _project(tmp_path)
    _commit(tmp_path, "second")
    empty = tmp_path / "no-git-here"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    assert effective_version(package, RELEASE) == RELEASE


def test_a_shallow_clone_without_the_tag_reports_a_dev_version(tmp_path: Path) -> None:
    """A shallow clone cannot prove it is the release, so it is not labelled as one (D250).

    `actions/checkout` defaults to one commit and no tags. Labelling that
    checkout as the release put its scans into the published package's
    history series; an unproven checkout keeps out of it instead.
    """
    origin = tmp_path / "origin"
    origin.mkdir()
    _project(origin)
    _tag(origin)
    _commit(origin, "second")
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", "--depth", "1", "--no-tags",
         origin.as_uri(), str(clone))
    assert _git(clone, "rev-parse", "--is-shallow-repository") == "true"

    head = _git(clone, "rev-parse", "HEAD")

    assert (effective_version(clone / "src" / "maintainability_audit", RELEASE)
            == f"{RELEASE}+dev.{head[:7]}")


def test_a_failed_git_read_is_not_kept_for_the_life_of_the_process(
        tmp_path: Path, monkeypatch) -> None:
    """One failed git call must not pin the plain release on every later scan (D251).

    The fallback answer is retried on the next call; only an answer git
    actually gave is kept.
    """
    from maintainability_audit import git_tools
    from maintainability_audit._effective_version import VersionCache

    package = _project(tmp_path)
    _tag(tmp_path)
    head = _commit(tmp_path, "second")
    real = git_tools.probe_git

    def wedged(*_args, **_kwargs):
        raise RuntimeError("git wedged")

    cache = VersionCache(package, RELEASE)
    monkeypatch.setattr(git_tools, "probe_git", wedged)
    assert cache.get() == RELEASE
    monkeypatch.setattr(git_tools, "probe_git", real)
    assert cache.get() == f"{RELEASE}+dev.{head[:7]}"
    monkeypatch.setattr(git_tools, "probe_git", wedged)
    assert cache.get() == f"{RELEASE}+dev.{head[:7]}", "a settled answer is kept"


def test_an_inherited_git_dir_does_not_redirect_the_question(
        tmp_path: Path, monkeypatch) -> None:
    """A hook's `GIT_DIR` must not make another repository answer for this one (D231)."""
    package = _project(tmp_path / "ours")
    _tag(tmp_path / "ours")
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q")
    _commit(other, "theirs")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))

    assert effective_version(package, RELEASE) == RELEASE


@pytest.mark.parametrize("broken", ["", "not a version"])
def test_nothing_raises_on_a_nonsense_release(tmp_path: Path, broken: str) -> None:
    package = _project(tmp_path)

    assert isinstance(effective_version(package, broken), str)


# --- every surface that prints the version reports the running one --------

DEV = "9.9.9+dev.abc1234"


def test_the_cli_version_flag_reports_the_running_version(monkeypatch, capsys) -> None:
    from maintainability_audit import _arguments

    monkeypatch.setattr(_arguments, "running_version", lambda: DEV)
    import argparse

    parser = argparse.ArgumentParser()
    _arguments.add_arguments(parser)
    with pytest.raises(SystemExit):
        parser.parse_args(["--version"])

    assert DEV in capsys.readouterr().out


def test_the_gate_reply_reports_the_running_version(monkeypatch, tmp_path: Path) -> None:
    from maintainability_audit import _mcp_gate

    monkeypatch.setattr(_mcp_gate, "running_version", lambda: DEV)
    monkeypatch.setattr(_mcp_gate, "mark_repo_seen", lambda root: None)

    assert _mcp_gate._envelope(tmp_path)["agent_version"] == DEV


def test_the_audit_result_reports_the_running_version(monkeypatch, tmp_path: Path) -> None:
    from maintainability_audit import _mcp_audit

    monkeypatch.setattr(_mcp_audit, "running_version", lambda: DEV)
    report = {"hard_gate_failures": [], "changed_code_policy": {}}

    result = _mcp_audit._top_level_result(report, tmp_path, "", False, None, False)

    assert result["agent_version"] == DEV


def test_server_info_reports_the_running_version(monkeypatch) -> None:
    from maintainability_audit import mcp_server

    monkeypatch.setattr(mcp_server, "running_version", lambda: DEV)

    assert mcp_server.server_info(roots=())["agent_version"] == DEV


def test_scan_history_records_the_running_version(monkeypatch, tmp_path: Path) -> None:
    from maintainability_audit import _mcp_loop

    seen: list[str] = []

    def record_of(report, config, version, *rest, **kw):
        seen.append(version)
        return object()

    monkeypatch.setattr(_mcp_loop, "running_version", lambda: DEV)
    monkeypatch.setattr(_mcp_loop, "record_of", record_of)
    monkeypatch.setattr(_mcp_loop, "finding_fingerprints", lambda report: ())
    monkeypatch.setattr(_mcp_loop, "attach_history_views", lambda *a, **k: None)

    _mcp_loop.record_scan_and_attach({}, {}, tmp_path / "h.jsonl", tmp_path,
                                     record=False, want_targets=False)

    assert seen == [DEV]


def test_backfilled_history_records_the_running_version(monkeypatch, tmp_path: Path) -> None:
    import argparse

    from maintainability_audit import cli

    seen: list[str] = []

    def backfill(root, spec, config, version, *rest, **kw):
        seen.append(version)
        return 0

    monkeypatch.setattr(cli, "running_version", lambda: DEV)
    monkeypatch.setattr(cli, "backfill", backfill)
    args = argparse.Namespace(backfill="HEAD~1..HEAD", backfill_interval=1)

    cli._backfill_action(argparse.ArgumentParser(), args, tmp_path, {})

    assert seen == [DEV]

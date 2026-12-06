"""The version the running code actually is (D249).

`__version__` names the last release and stays the one literal (D198).
Code run from a git checkout that has moved past that release's tag
`v<version>` is not that release, yet every surface reported it as one:
two scores of one repository, both labelled 5.1.3, came from different
code — an editable checkout already carrying a later fix, and the
published wheel.

`running_version()` is what surfaces print and what scan history records:

* the plain release when the code *is* the release — an installed
  package, or this project's checkout exactly at `v<version>`;
* `<version>+dev.<short sha>`, a PEP 440 local version, when it is this
  project's checkout at any other commit, including before the release
  has been tagged at all.

Only this project's own checkout is consulted: the package directory must
sit at `<root>/src/maintainability_audit` under a `pyproject.toml` naming
this project, with a `.git` beside it. A wheel installed into a venv
inside some audited repository never reaches that repository's git.

Nothing here raises. Git missing or failing answers the plain version,
and that answer is retried on the next call rather than kept (D251): a
missing suffix is the old behaviour, a crash would be a new failure. A
shallow clone without the tag cannot prove it is the release, so it is
labelled `+dev` like any other checkout off its tag (D250).

`version_drift` (D188) and the MCP server registry still compare the
plain release, because they compare against installed metadata, which
never carries the suffix.
"""
from __future__ import annotations

import re
from pathlib import Path

from .config import VERSION

_PROJECT_NAME = re.compile(r'^name\s*=\s*"maintainability-agent"\s*$', re.MULTILINE)


def _own_checkout(package_dir: Path) -> Path | None:
    """The checkout root this package was loaded from, or `None`."""
    try:
        package_dir = package_dir.resolve()
        if package_dir.name != "maintainability_audit" or package_dir.parent.name != "src":
            return None
        root = package_dir.parent.parent
        pyproject = root / "pyproject.toml"
        if not (root / ".git").exists() or not pyproject.is_file():
            return None
        if not _PROJECT_NAME.search(pyproject.read_text(encoding="utf-8", errors="replace")):
            return None
    except OSError:
        return None
    return root


def _resolve(package_dir: Path, release: str) -> tuple[str, bool]:
    """The label, and whether it is settled: an answer git actually gave.

    A failed git read answers the plain release but is not settled, so the
    next call asks again (D251).
    """
    try:
        root = _own_checkout(package_dir)
        if root is None:
            return release, True
        from . import git_tools

        head = git_tools.probe_git(["rev-parse", "--verify", "-q", "HEAD"], root)
        if not head:
            return release, False
        tagged = git_tools.probe_git(
            ["rev-parse", "--verify", "-q", f"refs/tags/v{release}^{{commit}}"], root)
        if tagged == head:
            return release, True
        return f"{release}+dev.{head[:7]}", True
    except Exception:  # noqa: BLE001 - a version label must never fail a run
        return release, False


def effective_version(package_dir: Path, release: str) -> str:
    """`release`, or `release+dev.<short sha>` for a checkout not proven at its tag."""
    return _resolve(package_dir, release)[0]


class VersionCache:
    """Keeps a settled label for the process; retries one that git failed to give."""

    def __init__(self, package_dir: Path, release: str) -> None:
        self._package_dir = package_dir
        self._release = release
        self._settled: str | None = None

    def get(self) -> str:
        if self._settled is not None:
            return self._settled
        label, settled = _resolve(self._package_dir, self._release)
        if settled:
            self._settled = label
        return label


_RUNNING = VersionCache(Path(__file__).parent, VERSION)


def running_version() -> str:
    """The version every surface prints. Settled once per process."""
    return _RUNNING.get()

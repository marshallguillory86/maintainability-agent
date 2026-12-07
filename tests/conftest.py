"""Shared fixtures.

The population floors (ADR 005) are deliberately **not** configurable in
production: a floor a repository could lower is not a floor, and P2 promises
one rubric applied identically everywhere. That leaves tests of rubric
mechanics — rollup arithmetic, grade gating, evidence states — needing trees
larger than the corpus minimum for reasons that have nothing to do with what
they are testing.

So the floors are lifted for the suite by default and restored explicitly
where the floors themselves are the subject. Two guards keep that from
becoming a hole big enough to hide a regression in:

* `test_population_floors.py` and `test_scan_scope.py` opt back in via the
  `real_population_floors` fixture and exercise the shipped values;
* `test_the_shipped_floors_are_the_corpus_minima`, in
  `test_population_floors.py`, asserts the production defaults are what the
  corpus says, so lifting them in tests cannot drift the values that ship.

Nothing in this file is a test. Three `test_`-prefixed functions used to
live here and none of them ever ran: pytest loads a conftest as a plugin,
and `python_files` matches `test_*.py`, which this is not. They are in
`test_suite_isolation.py` and `test_population_floors.py` now, and
`test_the_isolation_guards_are_collected` fails if one comes back.
"""

from __future__ import annotations

import os
import site
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from maintainability_audit import _formula

# Captured at import, before any fixture touches the table, so the tests that
# read it compare against what the package actually ships.
# `test_population_floors.test_the_shipped_floors_are_the_corpus_minima`.
SHIPPED_FLOORS = dict(_formula.POPULATION_FLOORS)

# Every process the suite starts reads *this* repository's coverage settings.
# The test-execution tests run a suite inside a temporary tree; under
# `pytest --cov` that child writes coverage data, reading its settings from
# its own working directory — which has none, so it records statements while
# this repository records branches, and `combine` aborts after the pass count
# has already been printed. Set at import so it is in place before any test
# starts a child, and `setdefault` so an operator's own choice still wins.
# `test_coverage_config_reaches_children.py`.
os.environ.setdefault(
    "COVERAGE_RCFILE",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pyproject.toml"),
)

# No git in this suite is pointed at a repository by whoever launched it (D231).
# A git hook exports `GIT_DIR` and its siblings; run from one, every fixture
# `git init`, `commit` and `config` wrote into the real repository instead of
# its temporary one -- sixty fixture commits on a real branch, and `core.bare`
# set in its config. The names come from git itself, so a variable a later git
# adds is dropped too. At import, before collection or any test runs git.
for _name in subprocess.run(
    ["git", "rev-parse", "--local-env-vars"],
    capture_output=True, text=True, check=True,
).stdout.split():
    os.environ.pop(_name, None)


@pytest.fixture(autouse=True)
def _isolate_user_config(tmp_path, monkeypatch):
    """No test may read or write the developer's real XDG config or state."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))


@pytest.fixture(autouse=True)
def _isolate_system_temp(tmp_path_factory, monkeypatch):
    """No test may write to the system temp directory (D235).

    Tests that build an adapter and call it piecemeal never reach the
    release in `_run_one`, and left 29 directories per suite run there after
    the adapters were fixed. Pointed at a directory of its own under
    pytest's base temp, for this process and the children it spawns, so
    pytest prunes it with the rest. Beside `tmp_path`, never inside it:
    `tmp_path` is often the tree under audit, and a scratch directory there
    is a write into the audited repository.
    """
    scratch = tmp_path_factory.mktemp("system-tmp")
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    monkeypatch.setenv("TMPDIR", str(scratch))


@pytest.fixture(autouse=True)
def _lift_population_floors(request, monkeypatch):
    """Let rubric tests use small trees, unless they asked for the real floors."""
    if "real_population_floors" in request.fixturenames:
        return
    monkeypatch.setattr(
        _formula, "POPULATION_FLOORS", dict.fromkeys(SHIPPED_FLOORS, 0), raising=True
    )


@pytest.fixture(autouse=True)
def _security_delegate_is_stubbed(request, monkeypatch):
    """The suite builds thousands of reports; each would spawn secure-code-agent.

    Stubbed to a stated non-measurement so every other test keeps its speed
    and its determinism. A test about the delegate asks for
    `real_security_delegate` and gets the real child process.
    """
    if "real_security_delegate" in request.fixturenames:
        return
    from maintainability_audit import report as report_module

    try:
        from maintainability_audit._security_delegate import DelegateRun
    except ImportError:  # a base that predates D177
        return

    from maintainability_audit import _mcp_gate

    # The preflight the chat door runs before an audit is the same child.
    monkeypatch.setattr(_mcp_gate, "scanner_gaps", lambda root, **_: [], raising=False)
    monkeypatch.setattr(
        report_module, "run_security_delegate",
        lambda root, **_: DelegateRun(None, "secure-code-agent is not run by the test suite"),
        # A base that predates D177 has no such name; the falsifier prover
        # runs these tests there, and a fixture that raised would turn every
        # proof into an import error instead of the assertion it is.
        raising=False,
    )


@pytest.fixture
def real_security_delegate():
    """Opt in to running the real secure-code-agent child (D177)."""
    return True


@pytest.fixture
def real_population_floors(monkeypatch):
    """Restore the shipped floors for tests that are about the floors."""
    monkeypatch.setattr(_formula, "POPULATION_FLOORS", dict(SHIPPED_FLOORS), raising=True)
    return SHIPPED_FLOORS


@contextmanager
def _restored_environ(names: tuple[str, ...]) -> Iterator[None]:
    """Put each named environment variable back as it was, set or unset."""
    previous = {name: os.environ.get(name) for name in names}
    try:
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


# Settings that must hold no matter what any configuration file says,
# which is why they go through `GIT_CONFIG_COUNT` -- the one layer no
# config file can outrank. Each is here for its own reason:
#
# * `gc.auto` and `maintenance.auto` are on by git's *built-in
#   defaults* (6700 and true), not by a config file, so isolating
#   configuration cannot turn them off. See `_git_never_maintains_the_fixtures`.
# * `commit.gpgsign` and `tag.gpgsign` are not about the developer's
#   machine -- `_git_ignores_developer_configuration` already handles
#   that class. They are here because a fixture repository has no
#   signing key, so an attempted signature cannot succeed, it can only
#   abort the command. A test that supplies its own hostile global
#   config to exercise something else should not have to know that.
_GIT_HOUSEKEEPING_OFF = (
    ("gc.auto", "0"),
    ("maintenance.auto", "false"),
    ("commit.gpgsign", "false"),
    ("tag.gpgsign", "false"),
)


@pytest.fixture(scope="session", autouse=True)
def _git_never_maintains_the_fixtures() -> Iterator[None]:
    """Stop git's background maintenance writing into fixture repos.

    Several tests assert that an audit leaves the tree it audited byte
    for byte unchanged. `git commit` schedules `git maintenance run
    --auto`, which **detaches**, so the maintenance a fixture's own
    commit scheduled lands milliseconds later -- inside the window
    between those tests' before and after snapshots -- and writes
    `.git/objects/maintenance.lock`.

    That is the fixture's git, not the product's. D71 stopped the
    product from triggering maintenance (`run_git` prepends the same two
    settings to every command it builds), and macOS CI kept failing
    afterwards because the commit that *set up* the repository had
    already scheduled it. Same commit, three CI runs, two failures and
    one pass: a race, not a regression.

    Session-scoped and via `GIT_CONFIG_*` so it reaches every git in the
    suite, including the ones spawned deep inside the product, without
    each fixture having to remember. `git_env()` does not scrub these --
    it scrubs the location overrides (`GIT_DIR` and siblings), which
    redirect a command at another repository; these only turn off
    housekeeping.
    """
    settings = _GIT_HOUSEKEEPING_OFF
    names = ("GIT_CONFIG_COUNT", *(
        f"GIT_CONFIG_{part}_{index}"
        for index in range(len(settings)) for part in ("KEY", "VALUE")
    ))
    with _restored_environ(names):
        os.environ["GIT_CONFIG_COUNT"] = str(len(settings))
        for index, (key, value) in enumerate(settings):
            os.environ[f"GIT_CONFIG_KEY_{index}"] = key
            os.environ[f"GIT_CONFIG_VALUE_{index}"] = value
        yield


def child_import_path() -> str:
    """This process's own import path, for a spawned child to inherit.

    Derived from `sys.path` rather than assumed, so a subprocess imports
    exactly what the test process is exercising — `src/` in a checkout,
    site-packages when installed — plus whatever else the parent needed
    to run at all.

    **Why the suite has to set this.** `_git_ignores_developer_configuration`
    below moves `HOME` to isolate git. Python computes *user*
    site-packages from `HOME`, so on a machine where this package is
    installed with `pip install --user`, moving `HOME` deletes the child's
    only route to the package under test. The failure is
    `No module named maintainability_audit` from a test whose subject is
    not imports, and it appears on a developer's laptop while CI — which
    installs into a virtualenv, where site-packages is not `HOME`-derived
    — stays green.

    The deeper reason to fix it here rather than in a shell is that
    parent and child were free to disagree about *which* installed copy is
    under test. A stale wheel elsewhere on the path would be exercised by
    every subprocess assertion while the in-process tests measured the
    working tree, and nothing in the suite would say so.
    `test_a_spawned_child_imports_the_same_package_this_process_did`, in
    `test_suite_isolation.py`, fails if that ever comes apart again.

    Tests that deliberately exercise an *installed artifact* must scrub
    this, or a wheel missing a module would import from `src/` and pass.
    `test_installed_wheel_runtime` does both halves already: `_clean_env`
    pops `PYTHONPATH`, and `_INSTALLED_PROBE` then asserts inside the venv
    child that no checkout path reached `sys.path` at all — so setting this
    variable session-wide cannot quietly weaken the one suite it would hurt.
    """
    return os.pathsep.join(entry for entry in sys.path if entry)


@pytest.fixture(scope="session", autouse=True)
def _git_ignores_developer_configuration(tmp_path_factory) -> Iterator[None]:
    """No git in this suite reads the developer's own configuration.

    The suite creates fixture repositories and commits into them. Every one
    of those commands inherited whatever the developer had configured
    globally, so the suite's result depended on the machine it ran on. CI
    never noticed, because a runner has almost no global configuration —
    which is exactly why this went unseen until a correctly configured
    laptop ran it.

    Two ambient settings were observed breaking it, and they are worth
    naming because they are different in kind:

    * `commit.gpgsign=true` made every fixture commit attempt a signature:
      175 failures and 28 errors.
    * `init.templateDir` installed the developer's own `pre-commit` hook
      into every repository `git init` created, and that hook rejected the
      `t@t` address the fixtures commit under. It fires *before* signing,
      so fixing signing alone left the suite red.

    `docs/machine-setup.md` section 2 instructs developers to turn on
    global signing, so following this project's own setup guide broke its
    own build. That is the defect, and patching the two settings named
    above would only have been the two instances of it — `core.hooksPath`,
    `core.excludesfile`, `commit.template` and an aliased `commit` all
    reach a fixture the same way.

    So this isolates the *class* rather than the two instances: an empty
    `HOME` for the session, so git's global lookup finds nothing, and
    `GIT_CONFIG_NOSYSTEM` for the system file. Environment rather than
    command arguments, because it reaches the gits spawned deep inside the
    product without each of the suite's 37 commit sites having to remember;
    session scope, because a fixture repository outlives a single test.

    **`HOME`, deliberately, and not `GIT_CONFIG_GLOBAL`.** Pointing
    `GIT_CONFIG_GLOBAL` at an empty file isolates just as well but does not
    *compose*: it outranks `HOME`, so a test that sets up its own fake home
    and runs `git config --global` writes into this session's shared file
    instead of its own, and every test after it inherits the setting. That
    is not hypothetical — it is what `test_fixture_commits_ignore_ambient_
    global_signing` did, turning signing back on mid-session and failing 166
    tests while each file passed alone. Isolating at `HOME` leaves the
    override that tests actually use free to nest.

    `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` are cleared rather than set,
    for the same reason: either one arriving from an outer environment would
    outrank `HOME` and silently defeat all of this.

    `test_no_git_in_this_suite_reads_developer_configuration`, in
    `test_suite_isolation.py`, fails if this stops holding.
    """
    home = tmp_path_factory.mktemp("git-isolation-home")
    names = ("HOME", "USERPROFILE", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM",
             "GIT_CONFIG_NOSYSTEM", "PYTHONPATH", "PYTHONUSERBASE")
    with _restored_environ(names):
        _point_git_at_an_empty_home(home)
        yield


def _point_git_at_an_empty_home(home: Path) -> None:
    """The settings `_git_ignores_developer_configuration` holds for the session."""
    # Read before `HOME` moves, because Python derives the user base from
    # it. `PYTHONPATH` below repairs imports for children that keep it,
    # but the product's runner strips `PYTHONPATH` from every analyzer
    # child on purpose (`_runner._CODE_LOADING_VARS`), so a delegate it
    # launches — secure-code-agent, installed with `pip install --user` —
    # lost its user site-packages and failed with a ModuleNotFoundError on
    # a developer's laptop while a real audit on the same machine, with its
    # real `HOME`, ran it fine. Pinning the user base keeps that one route.
    os.environ.setdefault("PYTHONUSERBASE", site.getuserbase())
    os.environ["HOME"] = str(home)
    os.environ["USERPROFILE"] = str(home)
    os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
    os.environ.pop("GIT_CONFIG_GLOBAL", None)
    os.environ.pop("GIT_CONFIG_SYSTEM", None)
    # Repaired here because it is broken here: see `child_import_path`.
    os.environ["PYTHONPATH"] = child_import_path()


# The guards for everything in this file live in `test_suite_isolation.py`,
# not here. Two of them used to sit at the bottom of this module and were
# never collected once: pytest loads a conftest as a plugin, and
# `python_files` matches `test_*.py`, which `conftest.py` is not. A test
# written in the convenient place is a test that cannot go red.
# `test_the_isolation_guards_are_collected` now fails if one comes back.
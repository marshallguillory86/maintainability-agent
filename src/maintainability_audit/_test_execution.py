"""Running the repository's own test suite — the one place this agent
executes the audited tree, behind a disclosed, default-off opt-in.

Decision 9 said the agent never executes the audited repository's code.
plan-81dc6870 Class 5 amends that to: never, *unless* the operator opted
in at setup for the suite and configured its command. The opt-in is
``test_execution.requested``; the command is ``expected_commands.test``.
Nothing here runs without both.

The suite is spawned through ``_runner`` like every other child, in the
repository root, with no coverage flag injected — if the command already
produces a coverage artifact it is read, otherwise effectiveness stays
unscored and says so. A failing suite is *data* (recorded), never a
maintainability gate.

Coverage is read only from an artifact *this run* produced. A
``coverage.xml`` the tree already carried — committed, or left by an
earlier run — is ignored, because its provenance is the repository rather
than the suite we just executed, and reading it would let a repository
set its own ``test_effectiveness``. A symlinked artifact is refused
outright, the same posture ``_safe_write`` takes on the write side.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

from ._catalog import MAX_TIMEOUT_SECONDS, MIN_TIMEOUT_SECONDS
from ._operator_reads import PathNotAllowed, read_source_file
from ._runner import Invocation, run
from ._user_config import user_config_answers
from ._xml import AnalyzerXmlRefused, parse_analyzer_xml

_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*=")

# A test suite is slower than an analyzer; the 120s analyzer cap killed
# real suites mid-run. Ten minutes by default, overridable per repository.
DEFAULT_SUITE_TIMEOUT_SECONDS = 600


def _parse_command(command: list[str]) -> tuple[dict[str, str], list[str]]:
    """Split a stored test command into ``(env, argv)``.

    Two shapes setup can leave behind, both normalized here so the
    no-shell runner can execute them:

    - a single-element list holding a whole command line (``["pytest -q"]``,
      or a hand-written config) is tokenized with ``shlex`` — a split, not
      a shell, so nothing is interpreted or expanded;
    - leading ``NAME=VALUE`` tokens become the child's environment, the way
      a shell applies ``NAME=VALUE prog`` without a shell. The operator
      opted this command in explicitly, so ``PYTHONPATH=src pytest`` names
      env they chose for their own command — it is not the audited tree
      choosing what the child loads, which is what the stripped default
      guards against.
    """
    tokens = list(command)
    if len(tokens) == 1 and (" " in tokens[0] or "=" in tokens[0]):
        tokens = shlex.split(tokens[0])
    env: dict[str, str] = {}
    while tokens and _ENV_ASSIGNMENT.match(tokens[0]):
        name, _, value = tokens.pop(0).partition("=")
        env[name] = value
    return env, tokens


def suite_opted_in(config: dict[str, Any]) -> bool:
    """Both halves of the opt-in: the request, and a command to run.

    A pure function of the config it is handed, deliberately.
    `load_config` strips **`test_execution.requested`** out of the
    repository tier before the merge (D147), so the *request* reaching
    here came from the person.

    `expected_commands.test` is **not** stripped, and this docstring
    used to say it was. That key is documentation — "this is how you
    test me" — and `require_test_command` reads it, so removing it would
    fail a real gate on every repository that correctly documents its
    command. The consequence is that the command in a merged config may
    be the tree's, which makes this function the wrong place to learn
    *what* to run. It answers only whether a run was consented to and
    whether any command is documented; `opted_in_command` answers which
    program the person actually agreed to.
    """
    requested = bool((config.get("test_execution") or {}).get("requested"))
    command = (config.get("expected_commands") or {}).get("test")
    return requested and bool(command)


def repository_key(root: Path) -> str:
    """The repository a consent belongs to: its resolved root path.

    A path rather than a remote, because a remote is shared by every
    clone and fork of a repository while consent is given for one tree
    on one host. A moved checkout is asked again, which is the safe
    direction.
    """
    return str(Path(root).resolve())


def _consents(answers: dict[str, Any]) -> dict[str, Any]:
    """The person's consents, keyed by repository. Empty list = declined."""
    recorded = (answers.get("test_execution") or {}).get("commands")
    return recorded if isinstance(recorded, dict) else {}


def opted_in_command(root: Path) -> list[str]:
    """The test command the person consented to — user tier only.

    Cited by `config._host_authority_stripped` and by `_setup_persist`
    as the reader that makes keeping `expected_commands.test` in the
    repository document safe. **It did not exist.** Three docstrings
    described a boundary that nothing enforced, and `run_test_suite`
    read the merged config instead — so a repository that documented a
    command had that command executed the moment any person opted in,
    which is the authority inversion D147 named and did not close.

    The distinction it restores: the tree may *say* how it is tested;
    only the person may choose what this host runs. Setup writes the
    command into the user tier at the moment it is shown and accepted
    (`_setup_persist`), so consent and program are recorded together.

    Empty means the person opted in without a command reaching their
    tier, which is not permission to fall back to the repository's.

    **Per repository.** The tier held one `expected_commands.test`, so
    consent given while setting up one repository ran that program in
    every repository audited afterwards — this project's own `pytest
    --cov=maintainability_audit` against a private application's JavaScript. The
    command is now recorded against the repository it was consented for,
    and read only there.
    """
    command = _consents(user_config_answers() or {}).get(repository_key(root))
    return list(command) if isinstance(command, list) else []


def consented_without_command(root: Path) -> bool:
    """Opted in to running the suite, with no command in the person's tier.

    `run_tests_pending` covers the config written before the opt-in existed:
    no `test_execution` key at all, so the question was never asked. This
    covers the state after it — the answer is recorded, `requested` is true,
    and `expected_commands.test` never reached the user tier because setup
    captured the consent without capturing the program.

    Neither surface said anything about it. The report explained why nothing
    ran and named no remedy, and the MCP gate treats a present `test_execution`
    key as asked-and-answered, so it offered no discovery line either. A person
    who said yes got silence on every door.

    A decline recorded for this repository is an answer, not a gap, so
    it is not reported here and the gate does not ask again for it.
    """
    answers = user_config_answers() or {}
    requested = bool((answers.get("test_execution") or {}).get("requested"))
    return requested and repository_key(root) not in _consents(answers)


def _no_command_detail(root: Path) -> str:
    """Why nothing ran, naming the consent that exists and is not this one's."""
    answers = user_config_answers() or {}
    # Counted, never named: a report is about one repository and may be
    # shared, and another checkout's path is not this report's to print.
    elsewhere = sum(1 for key, command in _consents(answers).items()
                    if command and key != repository_key(root))
    if elsewhere:
        return (
            "the test command you consented to was recorded for another repository, "
            "and consent is per repository, so it is not run here. Reconfigure this "
            "repository to consent to its own command"
        )
    if (answers.get("expected_commands") or {}).get("test"):
        return (
            "a test command consented to before consent was recorded per repository "
            "is not run, because which repository it was given for is not known. "
            "Reconfigure this repository to record the command you consent to here"
        )
    return (
        "opted in, but no test command is recorded in the user tier; "
        "the repository's documented command is not run on its own say-so. "
        "Reconfigure to record the command you consent to"
    )


def _bounded_suite_timeout(configured: Any) -> int:
    """A suite timeout the audited tree cannot weaponise.

    The same clamp `_catalog._bounded_timeout` applies to
    `analyzers.timeout_seconds`, on the sibling door: a crafted
    `2147483647` makes the host wait sixty-eight years for a child it
    was told to run, which is D40's family in a field that was missing
    the bound. A non-integer or out-of-band value falls back to the
    default rather than propagating.
    """
    try:
        seconds = int(configured)
    except (TypeError, ValueError):
        return DEFAULT_SUITE_TIMEOUT_SECONDS
    return max(MIN_TIMEOUT_SECONDS, min(seconds, MAX_TIMEOUT_SECONDS))


def run_test_suite(root: Path, config: dict[str, Any]) -> dict[str, Any] | None:
    """Execute the configured test command, or ``None`` when not opted in.

    Returning ``None`` on the default path is the Decision-9 guarantee: no
    opt-in, no spawn, no difference from an audit that never had this code.
    """
    if not suite_opted_in(config):
        return None
    # Every spawn setting is read from the **person's** tier, never from
    # the merged config. `config["expected_commands"]["test"]` is what
    # this line used to be, and the repository's document reaches that
    # key by design (it is documentation `require_test_command` needs),
    # so reading it here let the tree choose the program the moment
    # anybody opted in. The keys are named here rather than hidden
    # behind the helper so a reader sees which population is governed.
    answers = user_config_answers() or {}
    command = opted_in_command(root)
    if not command:
        return _not_run(
            (config.get("expected_commands") or {}).get("test") or [],
            _no_command_detail(root))
    env, argv = _parse_command(command)
    # A whole test suite is legitimately slower than a single analyzer, so
    # it gets its own timeout rather than the 120s analyzer cap that was
    # killing real suites mid-run. Operator-configurable under
    # `test_execution.timeout_seconds`, and clamped: a repository naming
    # a timeout is naming how long this host waits.
    timeout = _bounded_suite_timeout(
        (answers.get("test_execution") or {}).get(
            "timeout_seconds", DEFAULT_SUITE_TIMEOUT_SECONDS))
    if not argv:
        # A command that is only env assignments (or empty) names no
        # program to run. Report it as configured but unrunnable rather
        # than spawning nothing and calling it a pass.
        return _not_run(command, "no program in the configured test command")
    return _execute_suite(root, command, env, argv, timeout)


def _not_run(command: Any, detail: str) -> dict[str, Any]:
    """The suite record for a command that was never spawned."""
    return {
        "command": command,
        "resolved_program": None,
        "ran": False, "exit_code": None, "passed": False,
        "detail": detail,
        "coverage_percent": None,
    }


def _execute_suite(root: Path, command: list[str], env: dict[str, str],
                   argv: list[str], timeout: int) -> dict[str, Any]:
    """Spawn the consented command once and record what it did."""
    # Snapshot the artifact's state *before* the run so a pre-existing
    # coverage.xml cannot be mistaken for this run's output.
    before = _coverage_fingerprint(root)
    result = run(
        "test-suite",
        Invocation(argv=tuple(argv), env=env or None, findings_exit_codes=(0, 1)),
        cwd=root, timeout_seconds=timeout,
    )
    # A test suite executed iff it exited 0 (all passed) or 1 (some failed),
    # regardless of how quiet it was — unlike an analyzer, a suite that ran
    # and failed is a real result, not a tool that produced nothing. Any
    # other exit (or a timeout, `exit_code` None) is the command failing to
    # run at all, which is not effectiveness data.
    ran = result.exit_code in (0, 1)
    return {
        "command": command,
        # What was configured is not what ran. `locate` searches the
        # agent's own script directory before PATH (D142), so the same
        # name resolves to different programs depending on the
        # interpreter running the agent — and this reported only the name
        # it was handed. Through one door `pytest` was the project's;
        # through another it was a different environment's, which could
        # not import the project, so the suite did not run and test
        # effectiveness was unmeasured on one surface and measured on the
        # other with nothing saying why (D196).
        "resolved_program": result.resolved_program,
        "ran": ran,
        "exit_code": result.exit_code,
        "passed": result.exit_code == 0,
        "detail": result.detail or "",
        "coverage_percent": _coverage_from_this_run(root, before) if ran else None,
    }


#: Coverage artifacts this reads, in order, each with its parser. Cobertura
#: XML is what Python's coverage writes; `lcov.info` is what JavaScript's
#: tools write (c8, nyc, jest, vitest) — a private application measured with V8 and
#: left `test_effectiveness` unscored because only the first was read.
COVERAGE_ARTIFACTS: tuple[str, ...] = ("coverage.xml", "coverage/lcov.info", "lcov.info")


def _coverage_fingerprint(root: Path) -> dict[str, int]:
    """Each coverage artifact's modification time in ns, by relative path.

    An artifact that is absent, symlinked (refused — we do not follow a
    link the tree planted) or unreadable is left out, which is how
    ``_coverage_from_this_run`` tells a fresh artifact from a
    pre-existing one.
    """
    stamps: dict[str, int] = {}
    for name in COVERAGE_ARTIFACTS:
        report = root / name
        # Every step of the route, not only the last: a symlinked
        # `coverage/` directory led the read out of the tree (audit, 2026-09-28).
        route = [root / Path(*Path(name).parts[:depth]) for depth in range(1, len(Path(name).parts) + 1)]
        if any(step.is_symlink() for step in route) or not report.is_file():
            continue
        try:
            stamps[name] = report.stat().st_mtime_ns
        except OSError:
            continue
    return stamps


def _coverage_from_this_run(root: Path, before: dict[str, int]) -> float | None:
    """A coverage percentage from an artifact *this run* produced, else ``None``.

    The artifact must exist after the run and be newer than the snapshot
    taken before it: a report the repository committed, or one a
    previous run left untouched, has the tree for its provenance rather
    than the suite we just executed, so scoring it would let a repository
    set its own ``test_effectiveness``. The first fresh artifact in
    ``COVERAGE_ARTIFACTS`` order is read; XML goes through the same
    entity-refusing guard the analyzer XML uses, because it is still
    output from the audited tree.
    """
    after = _coverage_fingerprint(root)
    for name in COVERAGE_ARTIFACTS:
        if name in after and after[name] > before.get(name, -1):
            try:
                return _read_coverage(root / name)
            except PathNotAllowed:
                # Refused, not read as absent coverage (D145): a FIFO named
                # like a report would hang the audit after the suite ran.
                raise
            except (AnalyzerXmlRefused, ValueError, SyntaxError, OSError):
                # Unreadable, including the XML parser's own `ParseError`
                # (a `SyntaxError`), which escaped this handler before.
                continue  # a later artifact may still be readable
    return None


def _read_coverage(report: Path) -> float | None:
    """Line coverage in percent from one artifact."""
    text = "\n".join(read_source_file(report))
    if report.suffix == ".xml":
        rate = parse_analyzer_xml(text, fallback="<coverage/>").get("line-rate")
        return round(float(rate) * 100, 1) if rate is not None else None
    found = hit = 0
    for line in text.splitlines():
        if line.startswith("LF:"):
            found += int(line[3:].strip() or 0)
        elif line.startswith("LH:"):
            hit += int(line[3:].strip() or 0)
    # No instrumented lines is no measurement, not 0% and not 100%.
    return round(hit / found * 100, 1) if found else None

"""The interactive first run: ask once, write the answer down, never again.

Release-plan 6.1, and its exit condition is the whole design: *"Prompts
only on a TTY with no config; never in CI; the answer persists."* Every
clause is a refusal —

- **Only on a TTY.** A prompt in a pipeline is a hung build. The check
  is `sys.stdin.isatty()`, not an environment-variable heuristic,
  because CI systems disagree about `$CI` and none of them attach a
  terminal to stdin.
- **Only with no config.** A repository that has chosen its depth and
  policy is never re-asked, and its file is never rewritten. The prompt
  creates configuration where none exists; it does not revise it.
- **The answer persists** to ``maintainability-agent.json`` at the
  repository root — the same file ``discovered_config`` already reads.
  Persistence is not a second mechanism, which is what keeps the second
  run silent for free.

``analyzers.prompt_when_interactive`` gates the whole thing. The key
sat in ``DEFAULTS``, documented as reserved, read by nothing, from
0.6 until now.
"""
from __future__ import annotations

import contextlib
import json
import sys
from pathlib import Path

from ._catalog import DEFAULTS, DEPTH_ORDER, LICENSE_POLICIES
from ._catalog import PRESENTATIONS as PRESENTATIONS  # noqa: PLC0414 - re-export
from .config import CONFIG_FILENAME, PathNotAllowed, discovered_config, read_operator_file

# One retry per question, then the default. An audit must never be able
# to loop forever on a held-down return key.
_ATTEMPTS = 2


def maybe_prompt_first_run(root: Path, explicit_config: str | None) -> None:
    """Run first-run setup at a terminal, once, through the shared answers.

    One setup, not one per surface. `_mcp_setup` asks the identical
    question set over MCP elicitation and persists through the same
    `apply_answers`; this is that setup's terminal transport (the arch
    "chat-path twin"). The CLI had drifted to a depth/license-only subset
    that never answered pool execution, so the mere existence of the file
    it wrote defaulted the pool on and marked setup complete for a
    decision nobody made (audit of `63ab820`). Asking `run_pool` and
    `record_scan_history` here, and persisting through `apply_answers`,
    makes a repository configured at a terminal identical to one
    configured in chat.

    The presentation format keeps its own prompt because ADR 011 asks it
    on *every* invoke rather than once at setup, so it is not part of
    this reply.

    Economics is asked here, and was not until D150. `docs/cli.md` says
    an interactive first run is "the **same** setup questions as
    chat/MCP"; it asked five of the seven, and the missing one was the
    economic scenario — so a terminal user was never offered money in
    their reports and nothing told them the option existed. The claim in
    the doc was true of every question except the one nobody noticed was
    absent, which is why the count is now derived by
    `test_the_terminal_asks_every_setup_question` rather than trusted.

    Its bounds stay a staged second ask, exactly as on the other
    surfaces: `_economics_questions` returns the gate alone, and
    `economics_bounds_pending` collects the rates on the next call when
    the answer was "include". Asking three labor rates of somebody who
    just declined is the defect that staging fixed, and the terminal
    inherits the fix rather than a copy of it.
    """
    if not _should_prompt(root, explicit_config):
        return

    from ._mcp_setup import apply_answers

    apply_answers(root, _ask_setup_questions())
    print(f"Wrote {root / CONFIG_FILENAME}")


def _should_prompt(root: Path, explicit_config: str | None) -> bool:
    """Only at a terminal, only with no config and no carried answers, only when enabled."""
    if explicit_config or discovered_config(root) is not None:
        return False
    # The person's answers carry to a new repository on every door
    # (first-run.md; Decision 4); what is this repository's own, its test
    # command, is asked by `maybe_prompt_test_command`.
    from ._user_config import user_config_answers

    if user_config_answers() is not None:
        return False
    if not _stdin_is_a_tty():
        return False
    return bool(DEFAULTS.get("prompt_when_interactive"))


def _ask_setup_questions() -> dict[str, str]:
    """The shared setup question set, asked in its fixed order."""
    return {
        "run_pool": _ask(
            "Run the external analyzer pool? (yes/no) [yes]: ", ("yes", "no"), "yes"),
        "depth": _ask(
            f"Analyzer depth {DEPTH_ORDER} [{DEFAULTS['depth']}]: ",
            tuple(DEPTH_ORDER), str(DEFAULTS["depth"])),
        "license_policy": _ask(
            f"License policy {tuple(sorted(LICENSE_POLICIES))} [{DEFAULTS['license_policy']}]: ",
            tuple(LICENSE_POLICIES), str(DEFAULTS["license_policy"])),
        "record_scan_history": _ask(
            "Record scan history so recurrence can be tracked? (yes/no) [yes]: ",
            ("yes", "no"), "yes"),
        # Decision 9 amendment (Class 5): disclosed, default-off opt-in to
        # run the tree's own suite. Asked on every surface so a repository
        # configured at a terminal and one in chat stay byte-identical.
        "run_tests": _ask(
            "Run this repository's test suite for coverage? THIS EXECUTES THE "
            "TREE. (yes/no) [no]: ", ("yes", "no"), "no"),
        # D150. The gate only; the three rates are the staged second ask
        # that `economics_bounds_pending` raises on the next call, the
        # same shape chat and MCP use.
        "economics": _ask(
            "Add the economic scenario (loaded labor rate per hour) beside "
            "the score? Skip leaves money out of reports. "
            "(include/skip) [skip]: ", ("include", "skip"), "skip"),
        "pipeline_results": _ask_pipeline_results(),  # Decision 17
    }


def _stdin_is_a_tty() -> bool:
    try:
        return bool(sys.stdin.isatty())
    except (AttributeError, ValueError):
        # A closed or replaced stdin is not a terminal. Refusing to
        # prompt is the safe reading in every such environment.
        return False


def _ask(question: str, allowed: tuple[str, ...], default: str) -> str:
    """One answer from the catalog's vocabulary, or the default.

    An unknown answer gets one correction and then the default — the
    same value a non-interactive run would have used — rather than an
    error. First contact with the tool should not end in a traceback
    over a typo.
    """
    for _ in range(_ATTEMPTS):
        answer = input(question).strip().lower()
        if not answer:
            return default
        if answer in allowed:
            return answer
        print(f"  {answer!r} is not one of {allowed}")
    return default


# `PRESENTATIONS` is re-exported above rather than defined here: every
# surface that recites the options reads it — the MCP `default_format`
# question, the gate's instruction line, the skill, the server prompt
# and the MCP door's validator — and their tests derive the population
# from it rather than naming the words.


def ask_presentation() -> str:
    """Which skin, asked at every interactive invoke.

    Never persisted, deliberately (ADR 011 §3): a remembered answer is a
    flag the user cannot see, and the whole point of asking is that
    today's audience may not be yesterday's. Enter is chat, because chat
    is where the question was asked.
    """
    answer = input(
        "Report format — chat (Enter), markdown, html, or json: "
    ).strip().lower()
    if answer in PRESENTATIONS:
        return answer
    if answer:
        print(f"  {answer!r} is not one of {PRESENTATIONS}; using chat")
    return "chat"


def maybe_prompt_economics(root: Path, config: dict) -> None:
    """Ask for the labor range once, under exactly the 6.1 silence rules.

    Fires only at a TTY, only when no labor range is configured or
    supplied by environment for this run, and never when the operator
    set ``analyzers.prompt_when_interactive`` to false. Answers merge
    into ``maintainability-agent.json`` — merge, not overwrite, because
    the 6.1 ask may have written the analyzers block moments earlier.
    Enter declines: nothing is written and no block is produced, which
    is the honest reading of a question the user waved away.
    """
    from ._economics import economic_context_from

    if not _stdin_is_a_tty():
        return
    if (config.get("analyzers") or {}).get(
        "prompt_when_interactive", DEFAULTS["prompt_when_interactive"]
    ) is False:
        return
    if economic_context_from(config) is not None:
        return

    print("Optional: a labor-cost range adds a cost scenario beside the score.")
    labor: dict[str, float] = {}
    for bound in ("low", "base", "high"):
        answer = input(f"Loaded labor cost per hour, {bound} (Enter to skip): ").strip()
        if not answer:
            return  # declined; a partial range is not a range
        labor[bound] = float(answer)

    if not 0 < labor["low"] <= labor["base"] <= labor["high"]:
        print(f"  ignored: expected low <= base <= high, got {labor}")
        return

    from ._safe_write import write_bounded

    target = root / CONFIG_FILENAME
    # A symlink here would redirect both the read of the existing config
    # and the write. `write_bounded` refuses it on the write; refuse it
    # before the read too, so a linked config cannot be read out either.
    if target.is_symlink():
        raise PathNotAllowed(
            f"{target} is a symlink; the audited tree cannot redirect "
            "where first-run configuration is read or written."
        )
    existing = json.loads(read_operator_file(target)) if target.exists() else {}
    existing["economic_context"] = {
        "version": 1,
        "loaded_engineering_cost_per_hour": labor,
    }
    written = write_bounded(root, target, json.dumps(existing, indent=2) + "\n")
    config["economic_context"] = existing["economic_context"]
    print(f"Wrote {written}")


def _input_with_default(prompt: str, default: str) -> str:
    """`input()` with the line pre-filled, where the terminal allows it.

    `readline` is what makes the default *editable* rather than merely
    described: the text is inserted into the line buffer, so Enter submits
    it, backspace edits it, and clearing it returns the empty string that
    has always meant "cancel". Without that, a pre-filled default and a
    blank-means-cancel rule cannot both be true on one keystroke.

    Absent or unusable `readline` — Windows without pyreadline, a terminal
    that refuses the hook — falls back to a plain `input()`. The default is
    still named in the prompt text, so the operator loses the keystroke and
    not the information. Never let this be the thing that fails a setup.
    """
    if not default:
        return input(prompt)
    try:
        import readline
    except ImportError:
        return input(prompt)

    def _prefill() -> None:
        readline.insert_text(default)
        readline.redisplay()

    try:
        readline.set_startup_hook(_prefill)
        return input(prompt)
    except Exception:  # noqa: BLE001 - a cosmetic hook must not fail setup
        return input(prompt)
    finally:
        # Global state: a hook left installed would pre-type this command
        # into whatever the session asks next.
        with contextlib.suppress(Exception):
            readline.set_startup_hook()


def maybe_prompt_test_command(root: Path, config: dict) -> None:
    """Ask the opted-in operator for the test command, once -- the CLI half
    of the Class 5 second stage, mirroring the labor-rate ask. Fires only at
    a TTY, only when the suite was opted into and no command is stored, and
    a blank answer cancels the opt-in. Nothing runs until a command exists.

    Where the tree's manifests name a runner, the line is **pre-filled**
    with that command rather than merely mentioning it, so this surface and
    the MCP one carry the same default in the same field: Enter accepts,
    editing replaces, and clearing the line cancels exactly as before.
    """
    if not _should_ask_for_test_command(root, config):
        return

    from ._test_commands import suggested_test_command

    suggested = suggested_test_command(root)
    detected = " ".join(suggested.command) if suggested is not None else ""
    prompt = (
        f"Detected `{detected}` from {suggested.evidence}. The command that "
        "runs this repository's test suite (Enter to accept, clear the line "
        "to cancel running it): "
        if suggested is not None else
        "The command that runs this repository's test suite, e.g. `pytest` "
        "(Enter to cancel running it): "
    )
    _record_test_command(root, config, _input_with_default(prompt, detected).strip())


def _should_ask_for_test_command(root: Path, config: dict) -> bool:
    """The four conditions that all have to hold before anybody is asked.

    Asking is the cheap half; not asking is the half with rules. Kept
    together and apart from the ask so the conditions read as a list of
    reasons to stay silent rather than as four early returns threaded
    through a prompt.
    """
    if not _stdin_is_a_tty():
        return False
    if (config.get("analyzers") or {}).get(
        "prompt_when_interactive", DEFAULTS["prompt_when_interactive"]
    ) is False:
        return False
    # The same rule the chat door asks by, from the person's tier where
    # consent is recorded per repository (D214). The merged config said
    # "asked" for every repository after the first, because the person's
    # one command merged into all of them.
    from ._mcp_setup import test_command_pending

    return test_command_pending(root)


def _record_test_command(root: Path, config: dict, answer: str) -> None:
    """Persist the answer, including the blank one that cancels the opt-in.

    A blank answer is a decision, not a non-answer: it writes
    ``test_execution.requested: False`` so the next run does not ask
    again and nothing runs in the meantime.
    """


    target = root / CONFIG_FILENAME
    if target.is_symlink():
        raise PathNotAllowed(
            f"{target} is a symlink; the audited tree cannot redirect "
            "where first-run configuration is read or written."
        )
    # One writer for both doors: the repository documents the command, and
    # the person's tier records the consent against this repository (D214).
    # It wrote the repository tier only, so a consent given at a terminal
    # never reached the tier the suite runs from.
    from ._setup_persist import _apply_command

    merged = _apply_command(root, {"test_command": answer})
    config["expected_commands"] = merged.get("expected_commands") or {}
    if not answer:
        config["test_execution"] = {"requested": False}
    print(f"Wrote {target}")


def _ask_pipeline_results() -> str:
    """Whether the developer's own pipeline writes SARIF; the files are the
    second stage, `maybe_prompt_pipeline_files` (Decision 17)."""
    from ._mcp_setup import pipeline_results_question

    return _ask(pipeline_results_question()["prompt"] + " (none/declare) [none]: ",
                ("none", "declare"), "none")


def maybe_prompt_pipeline_files(root: Path, config: dict) -> dict:
    """The CLI half of the Decision 17 second stage: at a TTY, after `declare`.

    Returns the configuration this run should use, so files declared at the
    prompt are read by the audit that asked for them.
    """
    from ._mcp_setup import pipeline_files_pending, pipeline_files_questions
    from ._setup_persist import _apply_pipeline_files

    if not _stdin_is_a_tty() or not pipeline_files_pending(root):
        return config
    answer = input(pipeline_files_questions()[0]["prompt"] + " ").strip()
    return _apply_pipeline_files(root, {"pipeline_files": answer})

"""Executable checks for the workflow's forbidden-term protections.

Covers existing behaviour: moved verbatim out of `test_authorship_gates.py` when that file
crossed the size line; the tests are the ones it had.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import test_authorship_gates
from test_authorship_gates import (
    EXAMPLE_TERM,
    _require_git,
    _run_gate,
)

# The fixture is bound here, not registered through `pytest_plugins`: a test
# module's plugin list is not honoured when files run by explicit path across
# workers, which is how the push gate runs the tests a change reaches.
signed_repo = test_authorship_gates.signed_repo

TREE_GATE = "No private repository's name anywhere in the tree"


def test_a_forbidden_term_in_a_message_fails_in_any_case(
    signed_repo: tuple[Path, Callable[..., str]],
) -> None:
    repo, commit = signed_repo
    commit(message=f"change mentioning {EXAMPLE_TERM.upper()}")

    result = _run_gate(repo, "No forbidden term in the change")

    assert result.returncode == 1, result.stdout
    assert "identity or message contains a forbidden term" in result.stdout


def test_a_forbidden_term_added_to_a_file_fails_without_printing_it(
    signed_repo: tuple[Path, Callable[..., str]],
) -> None:
    """The failure names the file, never the matched text.

    A check that echoed the term into a public CI log would publish the
    thing it exists to keep out.
    """
    repo, commit = signed_repo
    commit(content=f"a line carrying {EXAMPLE_TERM}\n")

    result = _run_gate(repo, "No forbidden term in the change")

    assert result.returncode == 1, result.stdout
    assert "adds a forbidden term" in result.stdout
    assert EXAMPLE_TERM not in (result.stdout + result.stderr).lower()


def test_a_clean_change_passes_the_forbidden_term_check(
    signed_repo: tuple[Path, Callable[..., str]],
) -> None:
    repo, commit = signed_repo
    commit()

    result = _run_gate(repo, "No forbidden term in the change")

    assert result.returncode == 0, result.stdout


def test_the_forbidden_term_check_fails_closed_without_the_secret(
    signed_repo: tuple[Path, Callable[..., str]],
) -> None:
    """An unset secret must not read as a clean change."""
    repo, commit = signed_repo
    commit()

    result = _run_gate(repo, "No forbidden term in the change", terms="")

    assert result.returncode == 1
    assert "this check proved nothing" in result.stdout


def test_a_name_already_in_the_tree_fails_though_the_change_never_touched_it(
    signed_repo: tuple[Path, Callable[..., str]],
) -> None:
    """The gap D227 closes: the step below it reads only the lines a change adds."""
    repo, commit = signed_repo
    (repo / "old.md").write_text(f"written long ago: {EXAMPLE_TERM}\n", encoding="utf-8")
    _require_git(repo, "add", "old.md")
    _require_git(repo, "commit", "-qm", "older")
    _require_git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    commit()

    result = _run_gate(repo, TREE_GATE)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "old.md:1" in result.stdout
    assert EXAMPLE_TERM not in (result.stdout + result.stderr).lower()


def test_the_tree_check_fails_closed_without_the_secrets(
    signed_repo: tuple[Path, Callable[..., str]],
) -> None:
    repo, commit = signed_repo
    commit()

    result = _run_gate(repo, TREE_GATE, terms="")

    assert result.returncode == 2
    assert "this check proved nothing" in result.stderr

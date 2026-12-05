"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`read_operator_file` opens a named path once, refuses anything over
`MAX_OPERATOR_FILE_BYTES` with an exact message, reads through the same
handle, and always closes it.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from maintainability_audit import _operator_reads
from maintainability_audit._operator_reads import (
    MAX_OPERATOR_FILE_BYTES,
    PathNotAllowed,
    read_operator_file,
)


@pytest.fixture
def closed(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    seen: list[int] = []
    real_close = os.close

    def spy(fd: int) -> None:
        seen.append(fd)
        real_close(fd)

    monkeypatch.setattr(_operator_reads.os, "close", spy)
    return seen


def test_reads_utf8_text_and_closes_the_handle(tmp_path: Path, closed: list[int]) -> None:
    target = tmp_path / "config.json"
    target.write_bytes("{\"k\": \"é\"}\r\n".encode())
    assert read_operator_file(target) == "{\"k\": \"é\"}\n"
    assert len(closed) == 1


def test_a_file_at_the_limit_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_operator_reads, "MAX_OPERATOR_FILE_BYTES", 8)
    target = tmp_path / "eight.txt"
    target.write_text("12345678", encoding="utf-8")
    assert read_operator_file(target) == "12345678"


def test_an_oversized_file_is_refused_with_the_exact_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, closed: list[int],
) -> None:
    monkeypatch.setattr(_operator_reads, "MAX_OPERATOR_FILE_BYTES", 8)
    target = tmp_path / "nine.txt"
    target.write_text("123456789", encoding="utf-8")
    with pytest.raises(PathNotAllowed) as raised:
        read_operator_file(target)
    assert str(raised.value) == (
        f"{target} is 9 bytes, over the 8-byte limit for a file named on the command line."
    )
    assert len(closed) == 1


def test_the_shipped_limit_is_unchanged() -> None:
    assert MAX_OPERATOR_FILE_BYTES == 8 * 1024 * 1024


def test_a_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PathNotAllowed):
        read_operator_file(tmp_path)

"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`_stage_and_replace` stages bytes in a unique sibling file, inherits the
target's mode, loops over short writes, fsyncs, then renames over the
target; on any failure the staging file is removed and the error raised.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from maintainability_audit import _safe_write
from maintainability_audit._safe_write import _stage_and_replace


def _leftovers(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir() if p.name.endswith(".incoming"))


def test_new_file_gets_the_body_and_returns_the_target(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    assert _stage_and_replace(target, "héllo\n") == target
    assert target.read_bytes() == "héllo\n".encode()
    assert _leftovers(tmp_path) == []


def test_existing_file_is_replaced_with_a_new_inode(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    target.write_text("old", encoding="utf-8")
    link = tmp_path / "link.json"
    os.link(target, link)
    _stage_and_replace(target, "new")
    assert target.read_text(encoding="utf-8") == "new"
    assert link.read_text(encoding="utf-8") == "old"


@pytest.mark.skipif(not hasattr(os, "fchmod"), reason="POSIX mode bits")
def test_existing_mode_is_inherited(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    target.write_text("old", encoding="utf-8")
    target.chmod(0o640)
    _stage_and_replace(target, "new")
    assert target.stat().st_mode & 0o777 == 0o640


def test_staging_name_is_a_hidden_sibling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    real_replace = os.replace

    def spy(src, dst):  # noqa: ANN001
        seen.append(Path(src).name)
        assert Path(src).parent == tmp_path
        return real_replace(src, dst)

    monkeypatch.setattr(_safe_write.os, "replace", spy)
    _stage_and_replace(tmp_path / "out.json", "x")
    assert len(seen) == 1
    assert seen[0].startswith(".out.json.") and seen[0].endswith(".incoming")


def test_short_writes_are_continued(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real_write = os.write
    sizes: list[int] = []

    def two_bytes(fd: int, data: bytes) -> int:
        sizes.append(len(data))
        return real_write(fd, data[:2])

    monkeypatch.setattr(_safe_write.os, "write", two_bytes)
    target = tmp_path / "out.txt"
    _stage_and_replace(target, "abcde")
    assert target.read_text(encoding="utf-8") == "abcde"
    assert sizes == [5, 3, 1]


def test_a_stalled_write_raises_and_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_write = os.write
    calls = {"n": 0}

    def stall(fd: int, data: bytes) -> int:
        calls["n"] += 1
        return real_write(fd, data[:3]) if calls["n"] == 1 else 0

    monkeypatch.setattr(_safe_write.os, "write", stall)
    target = tmp_path / "out.txt"
    target.write_text("keep", encoding="utf-8")
    with pytest.raises(OSError) as raised:
        _stage_and_replace(target, "abcdefg")
    assert str(raised.value) == "writing out.txt stopped after 3 of 7 bytes; nothing was changed."
    assert target.read_text(encoding="utf-8") == "keep"
    assert _leftovers(tmp_path) == []


def test_an_interrupt_during_the_write_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def interrupted(fd: int) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(_safe_write.os, "fsync", interrupted)
    with pytest.raises(KeyboardInterrupt):
        _stage_and_replace(tmp_path / "out.txt", "abc")
    assert _leftovers(tmp_path) == []
    assert not (tmp_path / "out.txt").exists()


def test_a_failed_rename_cleans_up_and_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(src, dst):  # noqa: ANN001
        raise PermissionError("no")

    monkeypatch.setattr(_safe_write.os, "replace", refuse)
    with pytest.raises(PermissionError):
        _stage_and_replace(tmp_path / "out.txt", "abc")
    assert _leftovers(tmp_path) == []


def test_empty_body_writes_an_empty_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[bytes] = []
    real_write = os.write

    def spy(fd: int, data: bytes) -> int:
        calls.append(data)
        return real_write(fd, data)

    monkeypatch.setattr(_safe_write.os, "write", spy)
    target = tmp_path / "empty.txt"
    _stage_and_replace(target, "")
    assert target.read_bytes() == b""
    assert calls == []

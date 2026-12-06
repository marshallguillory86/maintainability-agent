"""D253: a calibration row measured off the tag says so.

`tool_version` on a corpus row is provenance. A row measured from a
checkout ahead of `v<version>` came from code that is not that release,
and it carries the same `+dev.<short sha>` label every other surface
prints for that checkout (D249).
"""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "calibration" / "measure.py"


def _load():  # noqa: ANN202
    spec = importlib.util.spec_from_file_location("measure_d253", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_row_measured_off_the_tag_carries_the_dev_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load()
    monkeypatch.setattr(module, "running_version", lambda: "9.9.9+dev.abc1234", raising=False)
    root = tmp_path / "tiny"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / "m.py").write_text("def f():\n    return 1\n", encoding="utf-8")

    row = module.measure(root, {"name": "tiny", "commit": "c" * 40})

    assert row["tool_version"] == "9.9.9+dev.abc1234"

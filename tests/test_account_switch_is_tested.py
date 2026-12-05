"""A client-side account switch is tested when local user data can sync.

The claims are deliberately report-only: server bearer-token tests do not
prove device isolation, user-content stores make the missing behavior high
severity, and the finding does not affect the score.
"""
from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest

MESSAGE = "No test switches accounts on one client: user data held on the device is untested across sign-out"
CHECK = "no-client-account-switch"
REMEDIATION = (
    "Add a two-account device test: A signs in and writes, A signs out, B signs in. "
    "Assert that B's views show nothing of A's and that B's sync sends nothing of A's. "
    "Add a variant with an unsynced edit by A, and one with data written while signed out."
)


def _report(root: Path) -> dict:
    from maintainability_audit.config import load_config
    from maintainability_audit.report import build_report

    config = copy.deepcopy(load_config(None))
    return build_report(root, config, run_analyzers=False)


def _fixture(tmp_path: Path, name: str) -> Path:
    root = tmp_path / name
    shutil.copytree(Path(__file__).parent / "fixtures" / "account_switch" / name, root)
    return root


def _block(report: dict) -> dict:
    return report["test_honesty"]["account_switch"]


def test_fires_with_exact_finding_contract(tmp_path: Path) -> None:
    findings = _block(_report(_fixture(tmp_path, "fires")))["findings"]

    assert len(findings) == 1
    assert findings[0] == {
        "check": CHECK,
        "message": MESSAGE,
        "severity": "high",
        "paths": ["web/src/store.js", "web/src/sync.js"],
        "remediation": REMEDIATION,
    }


def test_client_account_switch_satisfies_the_check(tmp_path: Path) -> None:
    assert _block(_report(_fixture(tmp_path, "client_test")))["findings"] == []


def test_without_client_storage_the_check_is_silent(tmp_path: Path) -> None:
    assert _block(_report(_fixture(tmp_path, "no_client_storage")))["findings"] == []


def test_token_only_storage_is_not_high_severity(tmp_path: Path) -> None:
    root = tmp_path / "token_only"
    shutil.copytree(Path(__file__).parent / "fixtures" / "account_switch" / "fires", root)
    store = root / "web/src/store.js"
    store.write_text('localStorage.setItem("token", token);\n', encoding="utf-8")

    findings = _block(_report(root))["findings"]
    assert len(findings) == 1
    assert findings[0]["severity"] != "high"


def test_prompt_names_finding_paths_and_remediation(tmp_path: Path) -> None:
    from maintainability_audit.prompts import render_ai_prompt

    prompt = render_ai_prompt(_report(_fixture(tmp_path, "fires")))
    assert MESSAGE in prompt
    assert "web/src/store.js" in prompt and "web/src/sync.js" in prompt
    assert REMEDIATION in prompt


def test_prompt_omits_satisfied_account_switch(tmp_path: Path) -> None:
    """A repository whose client test switches accounts gets no prompt line.

    Covers existing behaviour: a must-not-fire case; before the check existed
    nothing was printed, so it passes at the base by design.
    """
    from maintainability_audit.prompts import render_ai_prompt

    assert MESSAGE not in render_ai_prompt(_report(_fixture(tmp_path, "client_test")))


def test_markdown_and_html_name_the_finding(tmp_path: Path) -> None:
    from maintainability_audit.renderers import render_html, render_markdown

    report = _report(_fixture(tmp_path, "fires"))
    assert MESSAGE in render_markdown(report)
    assert MESSAGE in render_html(report, [])


def test_the_finding_moves_no_score(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from maintainability_audit import report as report_module

    root = _fixture(tmp_path, "fires")
    with_finding = _report(root)
    monkeypatch.setattr(report_module, "account_switch", lambda *_args: {"findings": []})
    without = _report(root)

    assert _block(with_finding)["findings"]
    assert with_finding["score"] == without["score"]


def test_account_switch_report_is_deterministic(tmp_path: Path) -> None:
    first = _block(_report(_fixture(tmp_path / "one", "fires")))
    second = _block(_report(_fixture(tmp_path / "two", "fires")))

    assert first == second


def test_fires_when_store_read_and_upload_are_in_different_client_files(tmp_path: Path) -> None:
    root = tmp_path / "split_sync"
    for relative, text in {
        "web/src/session.js": "export function signIn(a) {}\nexport function signOut() {}\n",
        "web/src/store.js": "export const notes = localStorage.getItem('notes');\n",
        "web/src/sync.js": "export function sync() { return fetch('/sync', { method: 'POST' }); }\n",
    }.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    findings = _block(_report(root))["findings"]
    assert len(findings) == 1
    assert findings[0]["paths"] == ["web/src/store.js", "web/src/sync.js"]


def test_relative_store_import_in_client_test_touches_device_store(tmp_path: Path) -> None:
    root = tmp_path / "relative_store_import"
    files = {
        "web/src/session.js": "export function signIn(a) {}\nexport function signOut() {}\n",
        "web/src/store.js": "export const notes = localStorage;\n",
        "web/src/sync.js": "export function sync() { return fetch('/sync', { method: 'POST', body: notes.getAll() }); }\n",
        "web/src/store.test.js": (
            "import { notes } from './store.js';\n"
            "test('switches accounts', () => {\n"
            "  const accountA = 'A'; const accountB = 'B';\n"
            "  signOut(); expect(notes).toBeDefined();\n"
            "});\n"
        ),
    }
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    assert _block(_report(root))["findings"] == []


def test_author_is_not_classified_as_a_credential_store(tmp_path: Path) -> None:
    root = _fixture(tmp_path, "fires")
    (root / "web/src/store.js").write_text(
        'export function save(author) { localStorage.setItem("author", author); }\n',
        encoding="utf-8",
    )

    findings = _block(_report(root))["findings"]
    assert len(findings) == 1
    assert findings[0]["severity"] == "high"

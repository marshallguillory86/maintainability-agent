"""P1's network half: no HTTP client, no silent fetch, no buyer-doc lie.

The promise separates analysis from acquisition. Two classes, one file:

- **This package must not grow an HTTP client**, and a missing Node
  binary must not be fetched unless `analyzers.acquire_tools` is set.
- **Buyer docs must state both halves:** this agent does not transmit
  the tree, and the children it spawns are not network-sandboxed.

What this does not claim: child processes are not sandboxed. A tool the
user installed can do whatever that tool does; the promise is about what
*this agent* initiates.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from maintainability_audit import _adapters
from maintainability_audit._adapters import _npx, set_tool_acquisition

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "maintainability_audit"

_FORBIDDEN_IMPORTS = {
    "urllib", "urllib.request", "urllib.error", "requests", "httpx", "aiohttp",
    "http.client",
}
_FORBIDDEN_CALLS = {"urlopen", "create_connection"}

_SURFACES = (
    ROOT / "README.md",
    ROOT / "docs" / "product-intent.md",
    ROOT / "docs" / "analyzer-pool.md",
    ROOT / "docs" / "architecture.md",
)

_TRANSMIT = re.compile(
    r"does not transmit|never transmits|not transmit",
    re.I,
)
_UNPOLICED = re.compile(
    r"not network-sandbox|not sandbox|does not police|are not policed|not policed",
    re.I,
)
_OVERCLAIM = re.compile(
    r"third-party tools cannot (?:use|touch|access) the network"
    r"|kernel-air-gapped"
    r"|nothing (?:can )?leave(?:s)? the (?:machine|box)",
    re.I,
)


@pytest.fixture(autouse=True)
def _acquisition_off():
    """Every test starts from the shipped default, whatever ran before."""
    set_tool_acquisition(False)
    yield
    set_tool_acquisition(False)


def _modules() -> list[Path]:
    return sorted(PACKAGE.glob("*.py"))


def _import_names(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module:
        return [node.module] + [f"{node.module}.{a.name}" for a in node.names]
    return []


def _http_import_offenders() -> list[str]:
    offenders: list[str] = []
    for module in _modules():
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            for name in _import_names(node):
                if name in _FORBIDDEN_IMPORTS or name.split(".")[0] in _FORBIDDEN_IMPORTS:
                    offenders.append(f"{module.name}:{node.lineno} imports {name}")
    return offenders


def test_no_module_imports_an_http_client() -> None:
    """The class: the agent has no way to talk to the internet itself.

    Covers existing behaviour: split below the hotspot line by a refactor;
    the assertions are the ones it had.

    Not one file — every module, so the lint covers the module added
    next month. `socket` alone is not forbidden (stdlib neighbours use
    it indirectly); *connecting* is, and the call lint below holds that.
    """
    offenders = _http_import_offenders()

    assert not offenders, (
        "an HTTP client entered src/, and P1 says the analysis performs no "
        "network access:\n  " + "\n  ".join(offenders)
    )


def test_no_module_opens_a_network_connection() -> None:
    offenders: list[str] = []
    for module in _modules():
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            if name in _FORBIDDEN_CALLS:
                offenders.append(f"{module.name}:{node.lineno} calls {name}()")

    assert not offenders, (
        "a network connection is opened from src/:\n  " + "\n  ".join(offenders)
    )


def test_a_missing_node_tool_is_not_fetched_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No binary + no opt-in = not-installed, never `npx --yes`.

    The argv is the whole question: whatever runs it, `--yes` is an
    instruction to download. Returning the bare tool name instead lets
    the runner's probe fail exactly as it does for any absent binary,
    which lands the tool in coverage as not-installed and in the
    environment work order with its install command — the user acts,
    the agent does not.
    """
    monkeypatch.setattr(_adapters.shutil, "which", lambda name: None)

    for tool in ("jscpd", "eslint"):
        argv = _npx(tool, "--version")
        assert "--yes" not in argv, (
            f"{tool} is missing and acquisition is off, yet the argv fetches: {argv}"
        )
        assert "npx" not in argv, (
            f"{tool}: even bare npx resolves the package from the registry when "
            f"it is not cached, which is the same silent fetch: {argv}"
        )


def test_an_installed_tool_is_used_directly_regardless(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_adapters.shutil, "which", lambda name: f"/usr/local/bin/{name}")

    assert _npx("jscpd", "--version") == ("jscpd", "--version")


def test_opting_in_restores_the_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    """The capability is not deleted; it is consented to.

    Refusing acquisition outright would make the multi-language story
    depend on hand-installing a dozen ecosystems — the option product
    intent already rejected. The change is only who decides.
    """
    monkeypatch.setattr(_adapters.shutil, "which", lambda name: None)
    set_tool_acquisition(True)

    assert _npx("jscpd", "--version") == ("npx", "--yes", "jscpd", "--version")


def test_the_config_key_reaches_the_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    """`analyzers.acquire_tools` is the documented opt-in, default off."""
    from maintainability_audit._catalog import DEFAULTS, settings_from

    assert DEFAULTS.get("acquire_tools") is False, (
        "the default must be off: a fetch nobody chose is the defect"
    )
    assert settings_from({})["acquire_tools"] is False
    assert settings_from({"analyzers": {"acquire_tools": True}})["acquire_tools"] is True


def test_analyze_honours_the_opt_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The switch is thrown at analysis time, from the user's own tier.

    Asserted through `analyze()` because a module-level switch nobody
    sets is exactly the `prompt_when_interactive` defect again: a key
    that exists, documented, read by nothing.

    The source moved. This test used to set `config["analyzers"]` and
    watch the switch flip, which was the behaviour an audit named as a
    trust inversion: the merged config carries the *audited
    repository's* value, so the tree could enable a fetch on the host.
    P1 says a user enables acquisition, so the answer now comes from
    the XDG user tier and the repository cannot reach it (D35).
    """
    import json

    from maintainability_audit._user_config import user_config_path

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    from maintainability_audit._analysis import analyze
    from maintainability_audit.config import load_config

    (tmp_path / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    observed: list[bool] = []
    monkeypatch.setattr(_adapters, "set_tool_acquisition",
                        lambda enabled: observed.append(bool(enabled)))
    import maintainability_audit._analysis as analysis_module
    monkeypatch.setattr(analysis_module, "set_tool_acquisition",
                        lambda enabled: observed.append(bool(enabled)),
                        raising=False)

    config = load_config(None)
    analyze(tmp_path, config)

    tier = user_config_path()
    tier.parent.mkdir(parents=True, exist_ok=True)
    tier.write_text(
        json.dumps({"analyzers": {"acquire_tools": True}}), encoding="utf-8",
    )
    analyze(tmp_path, load_config(None))

    assert observed and observed[0] is False and observed[-1] is True, (
        f"analyze() never threw the acquisition switch from the user tier: {observed}"
    )


def test_analyze_does_not_build_fetching_argv_when_acquisition_is_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """P1 at the production seam: selected missing tools never reach a fetch argv.

    Calling ``_npx`` alone does not prove that ``analyze`` set the switch
    before the runner's availability probes. This records those real probe
    arguments for both Node adapters while acquisition is off.
    """
    from maintainability_audit._analysis import analyze
    from maintainability_audit._catalog import resolve_pool
    from maintainability_audit._runner import Outcome, ToolResult
    from maintainability_audit.config import load_config

    (tmp_path / "app.js").write_text("const value = 1;\n", encoding="utf-8")
    config = load_config(None)
    selected, _ = resolve_pool(config)
    config["analyzers"] = {
        **(config.get("analyzers") or {}),
        "acquire_tools": False,
        "allow_tools": ["eslint", "jscpd"],
        "deny_tools": [
            tool["slug"] for tool in selected
            if tool["slug"] not in {"eslint", "jscpd"}
        ],
    }
    monkeypatch.setattr(_adapters.shutil, "which", lambda _name: None)

    observed: dict[str, tuple[str, ...]] = {}

    class RecordingProbe:
        def check(self, slug: str, argv: tuple[str, ...]) -> ToolResult:
            observed[slug] = argv
            return ToolResult(
                slug=slug,
                outcome=Outcome.NOT_INSTALLED,
                detail="recorded missing tool",
            )

    analyze(tmp_path, config, probe=RecordingProbe())

    # `jscpd` alone since Decision 9: eslint is refused before an argv is
    # ever built for it, because honouring its flat config means running
    # a JavaScript program from the audited tree. The property under test
    # is unchanged and still exercised — jscpd is the npx-acquired tool
    # this test exists for — but it is now asserted as a property rather
    # than as a fixed set, so the next tool that leaves the pool does not
    # look like this test failing.
    assert observed, "no tool argv was built, so the fetching check proves nothing"
    assert "jscpd" in observed, "the npx-acquired tool is no longer exercised here"
    assert "eslint" not in observed, (
        "an argv was built for a tool selection refuses to run"
    )
    for slug, argv in observed.items():
        assert "npx" not in argv and "--yes" not in argv, (
            f"analyze() built a fetching runner argv for missing {slug}: {argv}"
        )


def test_buyer_docs_disclose_no_transmit_and_unpoliced_children() -> None:
    missing = []
    for path in _SURFACES:
        text = path.read_text(encoding="utf-8")
        if not _TRANSMIT.search(text):
            missing.append(f"{path.relative_to(ROOT)}: no 'does not transmit' clause")
        if not _UNPOLICED.search(text):
            missing.append(f"{path.relative_to(ROOT)}: no unpoliced-children clause")
    assert not missing, "network disclosure incomplete:\n" + "\n".join(missing)


def test_docs_do_not_claim_children_are_air_gapped() -> None:
    """product-intent's 'must never claim' list *names* the overclaim.
    The other buyer surfaces must not assert it as fact."""
    offenders = []
    for path in _SURFACES:
        if path.name == "product-intent.md":
            continue
        for match in _OVERCLAIM.finditer(path.read_text(encoding="utf-8")):
            offenders.append(f"{path.relative_to(ROOT)}: {match.group(0)!r}")
    assert not offenders, "overclaim:\n" + "\n".join(offenders)

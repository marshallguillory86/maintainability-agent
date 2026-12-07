"""Local, path-scoped MCP boundary for the deterministic audit.

This module is transport assembly: tool bindings, resources, prompts and
the stdio entry point. The audit tool's own logic — authorization,
tri-state resolution, history recording — lives in ``_mcp_audit`` and is
re-exported here so every consumer keeps one import path. Setup, the
loop record and baseline adoption may write only six local artifacts:
repository and user configuration, user state, the repository's scan
history, the repository's baseline, and — because an audit runs
secure-code-agent for the security pillar (D177) — that tool's own
append-only trend. A chosen markdown or html report is also saved, to the
location the person chose (D216). It never writes source, accepts a command
string, or invokes a shell.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from . import _mcp_servers
from ._catalog import PolicyError as PolicyError
from ._effective_version import running_version

# Redundant aliases on purpose: every name the split moved to
# `_mcp_audit` stays importable from here, so no consumer or test needs
# to know the file boundary exists.
from ._mcp_audit import ALLOWED_ROOTS_ENV as ALLOWED_ROOTS_ENV
from ._mcp_audit import InvalidAuditArgument as InvalidAuditArgument
from ._mcp_audit import PathNotAllowed as PathNotAllowed
from ._mcp_audit import allowed_roots as allowed_roots
from ._mcp_audit import attach_history_views as attach_history_views
from ._mcp_audit import audit_repository as audit_repository
from ._mcp_audit import authorize_config as authorize_config
from ._mcp_audit import authorize_repository as authorize_repository
from ._mcp_audit import refused_root_grants as refused_root_grants
from ._mcp_audit import validate_revspec as validate_revspec
from ._mcp_grants import (
    _apply_call_consents,
    _grant_resolver_for,
    _RootLedger,
)

# Re-exported: the seams that except it no longer share a module, and
# this module imports `_mcp_resources`, so the tuple sits below both.
from ._mcp_refusals import ANTICIPATED_REFUSALS as ANTICIPATED_REFUSALS
from ._mcp_resources import _bind_resources
from ._mcp_resources import _project_asset as _project_asset  # noqa: PLC0414
from ._mcp_resources import _report_markdown as _report_markdown  # noqa: PLC0414
from ._mcp_setup import SetupRequired as SetupRequired
from ._mcp_setup import (
    economics_bounds_pending,
    pipeline_files_pending,
    setup_pending,
    setup_schema,
    test_command_pending,
)
from ._running_version import version_drift
from ._scan_history import DEFAULT_HISTORY_PATH
from .baseline import StaleBaseline as StaleBaseline
from .config import (
    CONFIG_FILENAME,
    VERSION,
)

SERVER_INSTRUCTIONS = (
    "Deterministic maintainability audits from a local stdio process on this "
    "machine — not a hosted service. This chat/MCP door is the primary "
    "surface; the CLI serves automation and CI. Use audit_repository to "
    "produce both the "
    "report and its bounded remediation prompt. Calling it is the first "
    "step: do not inspect configuration first and do not ask the user "
    "which config to use — the tool resolves that itself. First contact with an "
    "unconfigured repository elicits setup, and the audit records its scan "
    "history and can adopt a baseline, so it may write exactly six local "
    "artifacts: the repository's maintainability-agent.json, the user-level "
    "config, the user state file, the repository's scan history "
    "(.maintainability/history.jsonl by default), a requested baseline "
    "(.maintainability/baseline.json by default), and secure-code-agent's own "
    "trend (.secure-code/history.jsonl), which that tool appends when the audit "
    "runs it for the security pillar. A markdown or html report is saved to "
    "output_path, the location the person chose when asked where to save; the "
    "reply carries the bounded view and report_path, never the report itself. "
    "Scan history rides the "
    "record_history tri-state, where unset means an existing history file "
    "appends and otherwise the persisted first-run consent decides, "
    "true forces the write, and false suppresses it. Nothing is audited "
    "until the user has been asked twice, and the action argument is how "
    "they answer: unset never audits. An unconfigured repository returns "
    "setup_needed — ask every question it lists, offering exactly the "
    "options each one names and no others (default_format offers chat, "
    "markdown, html and json), then call again with setup_answers, a mapping of "
    "each question's name to the option chosen. Answering one stage can "
    "open the next — include for the economic scenario asks the three "
    "rates, yes to the suite asks for the command — and the next reply "
    "carries whatever is still outstanding. A configured repository returns "
    "choice_needed, run or reconfigure — ask it, then call again with "
    "action set to their answer. action='run' audits; "
    "action='reconfigure' reopens the setup questions on a repository "
    "that already has answers, which is how a user changes their "
    "configuration on any run and not only the first. Answering setup "
    "does not start an audit. Every reply that is not an audit carries "
    "audit_ran false and no score: do not substitute questions of your "
    "own, do not answer on the user's behalf, and never report a grade "
    "from one, because none was computed. When a result carries "
    "environment_work_order, surface it to the user: each entry names a "
    "selected analyzer that could not run, or a secure-code-agent scanner "
    "that is not installed, its install command, and the concepts "
    "installing it restores. It can arrive with choice_needed, before the "
    "run, so the user can install first. When a result carries "
    "security_work_order, it is secure-code-agent's own work order for the "
    "security findings the pillar counts: show it as that tool wrote it, "
    "and keep it apart from the maintainability remediation_prompt. It never edits source, "
    "and a chosen markdown or html report is saved by the tool to the "
    "output_path the user chose; the reply carries the bounded view. Treat "
    "missing or insufficient evidence as an audit limitation, not a code "
    "defect, and do not widen remediation beyond findings in the returned "
    "prompt. Repository and config paths must remain inside the configured "
    "allowed roots. The docs/help files in the project explain first-run "
    "setup, the analyzer pool, and how to read the report and its history."
)


def server_info(roots: tuple[Path, ...] | None = None) -> dict[str, Any]:
    authorized_roots = roots if roots is not None else allowed_roots()
    drift = version_drift()
    return {
        "agent": "maintainability-agent",
        "agent_version": running_version(),
        # None when the loaded code and the installed distribution agree,
        # which is the ordinary case and says nothing (D188).
        "version_drift": drift,
        "transport": "stdio",
        "local": True,
        # Not blanket read-only since D2/D5: setup, the loop record and
        # baseline adoption write the local artifacts listed below, and the
        # security pillar's run of secure-code-agent appends that tool's own
        # trend (D177). Never source and never a report.
        "read_only": False,
        "writes": [CONFIG_FILENAME, "user config", "user state",
                   f"scan history ({DEFAULT_HISTORY_PATH})",
                   "baseline (.maintainability/baseline.json)",
                   "secure-code-agent history (.secure-code/history.jsonl)"],
        "never_writes": ["source", "reports"],
        "allowed_roots": [str(root) for root in authorized_roots],
        # Stored grants this process will not honour. A hand-written
        # entry that is not canonical is refused rather than guessed at
        # (D65), and refusing in silence is what made the first two
        # versions of that rule hard to see.
        "refused_root_grants": [dict(item) for item in refused_root_grants()],
    }


def _setup_stage_message(root: str) -> str:
    """The elicitation prompt for whichever setup stage is pending.

    Each staged follow-up says what it is asking for, so a host never
    re-presents "configure now?" when it is really collecting the labor
    rates or the opted-in test command. The order matches `setup_pending`:
    economics bounds, then the Class 5 test command, then first run.
    """
    if economics_bounds_pending(root):
        return "The economic scenario needs three labor rates."
    if test_command_pending(root):
        return (
            "Running the test suite needs the exact command to run "
            "(e.g. `pytest -q`). Leave it blank to cancel."
        )
    if pipeline_files_pending(root):
        return (
            "Name each SARIF file your own build or pipeline writes, and the "
            "concerns it covers. Leave it blank to cancel."
        )
    return (
        "First run in this repository and no configuration found — "
        "configure maintainability-agent now? Defaults are pre-selected."
    )


def _setup_resolver_for(ledger: _RootLedger, context_type: Any) -> Any:
    """The first-run ask as a resolver: the framework owns the transport.

    Returning `Elicit` lets the SDK batch the question set per the
    negotiated protocol (an `InputRequiredResult` round-trip on modern
    clients, a mid-call server request on legacy duplex transports), so
    this code never cares which era the host speaks. `None` — bad root,
    no elicitation capability, or nothing pending — asks nothing and
    costs nothing.
    """
    from mcp.server.mcpserver.resolve import Elicit

    def first_run_setup(repository_root: str, ctx: Any = None) -> Any:
        try:
            # Resolved against the ledger before any grant this call may
            # make: a repository entering through a D10 grant meets the
            # setup questions on its next call, not in the same breath.
            root = authorize_repository(repository_root, ledger.current())
        except (PathNotAllowed, ValueError):
            return None  # the tool body raises the real authorization error
        capabilities = getattr(ctx, "client_capabilities", None)
        if capabilities is None or capabilities.elicitation is None:
            return None
        if not setup_pending(root):
            return None
        # `root`, not a bare call. Without it `setup_schema` can only ever
        # return the first stage, so someone who answered "include" was
        # handed the same six questions again on every call and the
        # economic scenario never completed. The staged ask was tested by
        # calling `setup_schema(root)` directly; this is the seam that
        # actually asks, and it was passing no root at all.
        return Elicit(
            message=_setup_stage_message(root),
            schema=setup_schema(root),
        )

    first_run_setup.__annotations__["ctx"] = context_type
    return first_run_setup


def _bind_tools(server: Any, ledger: _RootLedger,
                annotations: dict[str, Any], context_type: Any) -> None:
    _bind_audit_tool(server, ledger, annotations["audit"], context_type)

    @server.tool(
        name="get_agent_info",
        # What a person is being asked to approve, in their own
        # words. A host prompting "proceed with
        # mcp__maintainability-agent__get_agent_info?" shows the
        # wire identifier because nothing better was offered; the
        # spec reads `title` first for exactly this.
        title="Check maintainability agent version and allowed roots",
        annotations=annotations["info"], structured_output=True,
    )
    def get_agent_info_tool() -> dict[str, Any]:
        """Return the installed agent version, transport and authorized repository roots."""
        return server_info(ledger.current())


def _bind_audit_tool(server: Any, ledger: _RootLedger,
                     annotation: Any, context_type: Any) -> None:
    from typing import Annotated

    from mcp.server.elicitation import ElicitationResult
    from mcp.server.mcpserver.resolve import Resolve

    _register_audit_tool(
        server, _audit_tool_for(ledger), annotation, context_type,
        (Annotated, ElicitationResult, Resolve),
        (_setup_resolver_for(ledger, context_type),
         _grant_resolver_for(ledger, context_type)),
    )


def _run_audit_tool(ledger, tool_error, repository_root, config_path, changed_only,
                    run_analyzers, format, record_history, baseline_path,
                    write_baseline, include_prompt, action, setup_answers,
                    setup, grant, output_path=None) -> dict[str, Any]:
    """Apply this call's consents, then audit; refusals become tool errors.

    Split from the closure so the tool's description can stay inline on the
    function it describes. It is the published contract and the test that
    holds it reads the source, so a copy in a module constant would be a
    second text to drift.
    """
    try:
        _apply_call_consents(ledger, repository_root, setup, grant, setup_answers)
        # Busy while auditing: `--update` never stops a server mid-audit (D232).
        with _mcp_servers.busy(Path.home(), os.getpid()):
            return audit_repository(
                repository_root,
                config_path,
                changed_only,
                run_analyzers,
                format,
                record_history,
                baseline_path,
                write_baseline,
                include_prompt,
                # Interactive door never assumes go (D27); CLI default is "run".
                action=action,
                roots=ledger.current(),
                output_path=output_path,
            )
    except ANTICIPATED_REFUSALS as refusal:
        raise tool_error(str(refusal)) from refusal


#: The `audit_repository` description MCP hosts read: the tool function's
#: docstring, held here so the function stays readable.
AUDIT_TOOL_DESCRIPTION = """Audit one authorized repository and return findings plus a bounded remediation prompt.

Nothing is audited until the user has been asked twice: once to
configure the repository, once to say go. Unset ``action`` — the
default here — never audits; an unconfigured repository returns
its setup questions and a configured one returns the
run-or-reconfigure choice, each with ``audit_ran: false`` and no
score. ``action="run"`` audits. ``action="reconfigure"`` reopens
setup on a repository that already has answers.

First contact with an unconfigured repository asks the setup
questions through elicitation (or returns them as data when the
host cannot ask) and writes the answers locally. Answering does
not start an audit.

A host that got the questions as data answers them with
``setup_answers``: a flat mapping of the ``name`` of each question
in ``setup_needed`` to the chosen option, for example
``{"run_pool": "yes", "depth": "heavy", ...}``. It is written to
this repository's local configuration exactly as an accepted
elicitation is, because it is the same call. Without it a host
that cannot be elicited had no way to answer and every reply
returned the same questions (D189). A repository
outside the allowed roots asks for a grant the same way —
session-only by default, "always" persisting to the user config
(D10). Leave ``run_analyzers`` unset and the repository's config
decides: a configured repo runs its external analyzer pool — the
primary evidence source — by default. Pass true/false to
override for one call. ``format`` is the presentation the user
chose. ``chat`` is the **bounded** skin — the inline view,
trimmed so a large repository's response stays under a host's
payload cap; ``markdown`` is the **complete** report, because it
was chosen as a file to keep. They are two skins and not one
text. ``markdown`` and ``html`` are files: the complete report is
saved to ``output_path`` — the location the person chose when asked
where to save, a file or a directory inside the repository or an
allowed root — and the reply carries the bounded view and
``report_path``, never the report itself. Without ``output_path`` a
file format is refused before anything runs, so ask first.
``json`` carries the report dict. Unset takes the
persisted default from setup. Leave ``record_history``
unset and an existing series appends; otherwise the persisted
first-run consent decides (decision 4) — capability never
records, only an answer does.
"""


def _audit_tool_for(ledger: _RootLedger) -> Any:
    """Build the `audit_repository` coroutine over `ledger`, the live
    allow-list, so each call resolves paths against the grants in force
    at that moment and not the set the process started with.
    """
    from mcp.server.mcpserver.exceptions import ToolError as tool_error

    async def audit_repository_tool(
        repository_root: str,
        config_path: str | None = None,
        changed_only: str | None = None,
        run_analyzers: bool | None = None,
        format: str | None = None,
        record_history: bool | None = None,
        baseline_path: str | None = None,
        write_baseline: bool = False,
        include_prompt: bool = True,
        action: str | None = None,
        setup_answers: dict[str, str] | None = None,
        setup: Any = None,
        grant: Any = None,
        output_path: str | None = None,
        ctx: Any = None,
    ) -> dict[str, Any]:
        del ctx  # the resolvers already used it; kept so hosts see progress hooks
        return _run_audit_tool(
            ledger, tool_error,
            repository_root, config_path, changed_only, run_analyzers, format,
            record_history, baseline_path, write_baseline, include_prompt,
            action, setup_answers, setup, grant, output_path,
        )

    audit_repository_tool.__doc__ = AUDIT_TOOL_DESCRIPTION
    return audit_repository_tool


def _register_audit_tool(server: Any, tool: Any, annotation: Any, context_type: Any,
                         typing_parts: tuple[Any, Any, Any],
                         resolvers: tuple[Any, Any]) -> None:
    """Registered by hand rather than decorated.

    This module stringifies its annotations (PEP 563) and the SDK finds
    the context parameter by resolving type hints, so `ctx` needs the
    real Context class — which only exists once the optional mcp extra
    is importable. Split from `_bind_audit_tool` when that function
    crossed this repository's own length gate.
    """
    annotated, elicitation_result, resolve = typing_parts
    setup_resolver, grant_resolver = resolvers
    tool.__annotations__["ctx"] = context_type
    tool.__annotations__["setup"] = annotated[
        elicitation_result[Any], resolve(setup_resolver)
    ]
    tool.__annotations__["grant"] = annotated[
        elicitation_result[Any], resolve(grant_resolver)
    ]
    server.tool(
        name="audit_repository",
        title="Audit this repository's maintainability",
        annotations=annotation, structured_output=True,
    )(tool)


def _bind_prompts(server: Any) -> None:
    @server.prompt(name="maintainability-agent")
    def maintainability_agent_prompt() -> str:
        """Audit an authorized repository and perform only its bounded work order."""
        return (
            "Call audit_repository first: do not inspect configuration first and do "
            "not ask the user which config to use — the tool resolves that itself, "
            "and it answers with the questions to ask. An unconfigured repository "
            "returns setup_needed; a configured one returns choice_needed, run or "
            "reconfigure. Ask them as structured questions through your host's "
            "question UI or MCP elicitation, never as a free-text ask, then call "
            "again with action set to their answer. Presentation is one of four — "
            "chat, a markdown file, a single-file html report, or json (the report "
            "dictionary itself, for a machine), with chat pre-selected as the "
            "default — passed as the format argument; if they "
            "chose a file, ask where to save it and pass that location as "
            "output_path: the tool saves the report there and returns its path. "
            "Never paste or save the report yourself. Obey the returned "
            "remediation_prompt as the bounded work order. Do not widen beyond its "
            "listed findings, and do not invent or fabricate findings."
        )

    @server.prompt(name="maintainability-hostile-audit")
    def maintainability_hostile_audit_prompt() -> str:
        """Seed an adversarial audit of this tool from a real audit run (ADR 013)."""
        return (
            "Call audit_repository on this repository first, then ask for its hostile "
            "audit brief. The brief is emitted deterministically from that run: it "
            "names the commit under audit, the evidence the run already computed "
            "(what ran, what did not, which concepts nothing measured), the published "
            "promises P1-P8 with the shape of evidence that falsifies each, and the "
            "audit contract. Your job is to make one promise false with a reproducible "
            "case: a concrete input and the wrong output it produces, plus the test "
            "that would fail without the fix. Do not speculate, do not report worries, "
            "and verify against the named commit before reporting — past audits of this "
            "project contained claims already false at the commit under audit. The tool "
            "seeds this audit; it never performs it, and nothing you find changes the "
            "estimate, range or grade."
        )


#: The `mcp` releases this server is written against, as the `mcp` extra pins.
MCP_REQUIREMENT = ">=2,<3"


def mcp_unavailable_message(error: BaseException | None = None) -> str:
    """Why the server cannot start, naming what is actually installed (D178).

    The message said "MCP support is not installed" whenever the import
    failed. On the machine this was found on, `mcp` *was* installed — at
    1.23.3, because installing secure-code-agent's scanner extras pulled in
    semgrep, which pins `mcp<2`, and pip replaced this package's 2.0.0 to
    satisfy it. The chat door then failed to start, and the remedy it printed
    was the install that had just been undone. A reader needs the version
    that is there and the package that put it there.
    """
    import importlib.metadata as metadata
    import re

    try:
        installed = metadata.version("mcp")
    except metadata.PackageNotFoundError:
        return ('MCP support is not installed. Install with: '
                'pip install "maintainability-agent[mcp]"')
    major = installed.split(".", 1)[0]
    if major.isdigit() and int(major) == 2:
        return (f"MCP support cannot start: mcp {installed} is installed and satisfies "
                f"mcp{MCP_REQUIREMENT}, but importing it failed: {error}")
    names_mcp = re.compile(r"^mcp(?=$|[\s<>=!~\[;(])", re.IGNORECASE)
    dependents = sorted({
        dist.metadata["Name"] for dist in metadata.distributions()
        if dist.metadata["Name"] and dist.metadata["Name"].lower() not in ("maintainability-agent", "mcp")
        and any(names_mcp.match(requirement.strip()) for requirement in (dist.requires or ()))
    })
    pinned = (f" It is required here by {', '.join(dependents)}, which may be what "
              "installed this version; give that tool its own environment, or the next "
              "install will replace mcp again.") if dependents else ""
    return (f"MCP support cannot start: mcp {installed} is installed, and this server needs "
            f"mcp{MCP_REQUIREMENT}.{pinned} Restore it with: pip install \"mcp{MCP_REQUIREMENT}\"")


def create_server(*, roots: tuple[Path, ...] | None = None):
    """Create the SDK server; importing the base package does not require MCP."""
    try:
        from mcp.server import MCPServer
        from mcp.server.mcpserver import Context
        from mcp.server.mcpserver.resources import FunctionResource
        from mcp.server.mcpserver.resources.templates import ResourceSecurity
        from mcp.types import ToolAnnotations
    except ImportError as error:
        raise RuntimeError(mcp_unavailable_message(error)) from error

    ledger = _RootLedger(roots if roots is not None else allowed_roots())
    server = MCPServer(
        "maintainability-agent",
        version=running_version(),
        instructions=SERVER_INSTRUCTIONS,
    )
    # Field names, not the camelCase aliases. Both construct an identical
    # object — the aliases are pydantic's *serialisation* names and the
    # wire form is unchanged (`readOnlyHint` either way) — but only the
    # field names type-check, and four standing mypy errors that everyone
    # knows are harmless is how a real one gets missed.
    annotations = {
        # The audit tool stopped being read-only at D2: first-run setup
        # writes the two config tiers and the state file (never source,
        # never a report). get_agent_info remains a pure read.
        "audit": ToolAnnotations(
            read_only_hint=False,
            # D44. This said False, and a test locked it, which is why
            # nobody re-read it for three rounds. Setup rewrites an
            # existing configuration and `write_baseline` replaces an
            # existing baseline — both non-additive updates to files in
            # the user's repository, which is what this hint is for.
            # Only the agent's own five artifacts are ever touched
            # (D34), and that is a different claim from "additive".
            destructive_hint=True,
            # First contact can write setup state and start a history
            # series (L2): a retry is not a no-op.
            idempotent_hint=False,
            # Also D44, and also locked False. Two things reach outside
            # this process and neither is closed-world: with
            # `analyzers.acquire_tools` enabled a missing Node tool is
            # fetched through `npx --yes`, and analyzers are ordinary
            # local children this package does not sandbox — P1 says so
            # in as many words. Decision 9 removed the third reason the
            # entry gave (the tree's own configuration no longer
            # executes, D39); it did not make the tool closed-world.
            open_world_hint=True,
        ),
        "info": ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    }
    _bind_tools(server, ledger, annotations, Context)
    _bind_resources(server, ledger, FunctionResource, ResourceSecurity)
    _bind_prompts(server)
    return server


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serve maintainability-agent over local MCP stdio.")
    parser.add_argument(
        "--allow-root",
        action="append",
        default=[],
        help=(
            "Repository directory the MCP client may audit. Repeatable. Defaults to "
            f"${ALLOWED_ROOTS_ENV}, then the server working directory."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    # Recorded so `--update` can stop this server once it is stale (D232).
    _mcp_servers.register(Path.home(), os.getpid(), VERSION)
    try:
        create_server(roots=allowed_roots(tuple(args.allow_root))).run("stdio")
    finally:
        _mcp_servers.unregister(Path.home(), os.getpid())
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

# Maintainability Agent

**English** | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [हिन्दी](README.hi.md) | [简体中文](README.zh-CN.md)

[![PyPI](https://img.shields.io/pypi/v/maintainability-agent)](https://pypi.org/project/maintainability-agent/)
[![Python](https://img.shields.io/pypi/pyversions/maintainability-agent)](https://pypi.org/project/maintainability-agent/)
[![License](https://img.shields.io/github/license/marshallguillory86/maintainability-agent)](LICENSE)
[![Self-audit](https://img.shields.io/github/actions/workflow/status/marshallguillory86/maintainability-agent/maintainability.yml?branch=main&label=self-audit)](https://github.com/marshallguillory86/maintainability-agent/actions/workflows/maintainability.yml)
[![Downloads](https://img.shields.io/pypi/dm/maintainability-agent)](https://pypistats.org/packages/maintainability-agent)

**See it:** [an example HTML report](https://maintainability-agent.techportfolio.monster/example-report.html) of the [Requests](https://github.com/psf/requests) library at 5.3.3, with a work order and a copy-paste prompt for each finding · this repository audited by itself, [then](https://maintainability-agent.techportfolio.monster/self-audit-1.0.0.html) (version 1.0.0: grade C, 10 findings) and [now](https://maintainability-agent.techportfolio.monster/self-audit-report.html) (grade B, none), under the same settings ·
[the documentation, rendered](https://maintainability-agent.techportfolio.monster/html/)

![maintainability-agent — a deterministic audit whose output is a bounded work order for your AI coding agent: fix exactly these findings, refactor nothing else](https://raw.githubusercontent.com/marshallguillory86/maintainability-agent/main/docs/cover.png)

**A deterministic, offline maintainability audit whose output is a _bounded
work order_ for an AI coding agent** — a copy-paste prompt, per finding, that
says *fix exactly these and refactor nothing else*. Chat-primary; CLI for CI.
Version **5.3.3**.

**Status: finished, not under active development.** 5.3.0 is the last
planned feature release. The tool is complete for the job it claims; defects
are still recorded in the [defect register](docs/defect-register-chat-surface.md),
and the scheduled maintenance checks (analyzer drift, corpus age, supported
Python versions) still run and open an issue when they need a person.

> ## **Calibrated against 201 mature open-source repositories in fifteen languages.**
>
> Every grade is a measured multiple of real code, not a threshold someone
> picked: 201 repositories, selected by a published query rather than by
> taste, each pinned to the exact commit it was measured at, so anyone can
> re-run the calibration and get the same numbers. The median of that corpus
> scores a **B**. [How the corpus is chosen and measured](docs/standard.md#the-reference-corpus).
>
> So your grade places your code against those 201: a **B** means you are at
> the median of mature, widely used open source. The corpus is re-measured
> whenever the instrument changes — in 4.1.0 every file of even the largest
> repositories was read, and the scale came back unchanged to four decimals.

**Languages parsed:** Python, Java, Kotlin, C, C++, C#, Go, Rust, PHP, Ruby,
Swift, Shell, COBOL, Fortran (free-form *and* fixed-form), and the JS/TS/HTML family — each
by a scanner written for it, and measured with that language's own reading of
what a branch is, checked construct-by-construct against an independent
implementation — or, for Shell and COBOL, which no second implementation
reads, against the language's own grammar.
[What that means per language](#language-support).

```bash
pip install maintainability-agent          # CLI + library
pip install "maintainability-agent[mcp]"   # optional local MCP server for chat / IDE hosts
cp -r skills/maintainability-agent ~/.claude/skills/   # Claude Code slash command
```

**Install the analyzer pool too, or you get the built-in tier.** This tool
prefers established analyzers and falls back to its own detectors when none is
present. The fallback is honest — the report says `Estimate source: built-in
detectors` and the coverage section names what nothing examined — but it is a
weaker reading than the tool is capable of, and a first run without these is
the commonest reason it looks thin.

```bash
pip install cohesion complexipy flake8 fortitude-lint interrogate lizard \
  multimetric mypy pydocstyle pylint radon ruff vulture
npm install -g jscpd eslint            # duplication + JavaScript/TypeScript
brew install pmd checkstyle spotbugs   # JVM languages, optional
```

This is the exact set CI installs, and
`test_the_readme_names_the_analyzer_pool_ci_installs` fails if the two ever
disagree. CI installs it at the versions in `constraints/analyzers.txt`, the
ones the scale was calibrated with; add `-c constraints/analyzers.txt` from a
source checkout to match them. An analyzer held below its latest release
is held in `constraints/held.txt`, which says why (lizard stays at 1.24.0,
because 1.24.3 fails to parse JavaScript that 1.24.0 reads). Nothing here is required — the audit runs
without any of it and tells you what it could not measure.

**Install secure-code-agent for the security pillar.** Every audit runs it; it is
installed alongside rather than as a dependency, so the two tools release
independently. Without it the report says the security pillar was not measured
and gives this command. A full security run can take several minutes on a
large repository; the audit waits up to 15 minutes for it, and
`security.timeout_seconds` in `maintainability-agent.json` changes that. Its
scanners decide what it can grade — see
[machine setup](docs/machine-setup.md#3-toolchain) for which to install, and
don't add its `[mcp]` extra to this environment (it pins `mcp<2`).

```bash
pip install 'secure-code-agent>=0.12.10'
brew install gitleaks osv-scanner semgrep checkov   # its scanners; pip install bandit
```

**One command to a work order.** A config file is the whole setup — with one
present, nothing is asked and nothing is written into your tree:

```bash
curl -O https://raw.githubusercontent.com/marshallguillory86/maintainability-agent/main/maintainability-audit.example.json
maintainability-audit --config maintainability-audit.example.json \
  --output report.md --prompt-output prompt.md
```

`prompt.md` is the bounded work order: the findings worth fixing, in order,
each with its location, why it matters and the command that verifies it — and
the standing rule that nothing else gets refactored. Paste it into your agent.
`report.md` is the evidence behind it. The prompt is the product.

**Want to see the output before pointing it at your own code?**
[`examples/demo`](examples/demo/) is a two-module order system with real
problems in it — an overgrown pricing function, a money path nothing tests, and
a block duplicated between billing and invoicing. Four items, three finding
classes, a copy-paste prompt each, and it reads in under a minute. The work
order it produces is checked in at
[`expected-prompt.md`](examples/demo/expected-prompt.md).

Without `--config`, an interactive run asks the first-run questions instead —
analyzer pool, depth, licence policy, whether to run your suite — because those
are choices this tool will not make on your behalf.

---

## Executive summary

https://github.com/user-attachments/assets/f1c20f83-a2b8-43e5-9579-72f190a84ed0

Agents write code faster than anyone can review it. Not measurably *worse*
code — this project tested that claim about itself and retracted it — just
**more**, arriving faster than trust can accumulate. Linters and quality
dashboards catch some of the resulting slop. None of them ship the one thing
that actually closes the loop: **a bounded prompt back to the agent, scoped to
the findings, that forbids unbounded rewrites.**

That prompt is the product. Everything else — the scanner, the ISO/IEC
25010-inspired 0–5 score, the analyzer pool, the semantic and economic
signals — exists to aim it. Remove the prompt and what's left is a worse
version of tools that already ship.

What 1.0 guarantees:

- **Deterministic and local.** Same tree, config, pinned analyzer versions and
  history in → same evidence, findings and score out. The analysis performs no
  network access and invokes no LLM, and **this agent does not transmit your
  source.** Every report states what it examined and produced — files,
  declarations, findings, bounded work items — **all computed with no model
  call**: work a metered agent never has to do. Third-party analyzers it may
  spawn (eslint, jscpd, lizard) are **not network-sandboxed** — this process does
  not police whether *they* phone home; install them for an air-gapped run.
- **One uniform rubric**, readable in source, applied to every repository —
  so "better" and "worse" are not an argument. Calibrated against a
  query-selected corpus of mature open-source projects; the corpus median
  earns a **B**, and A+ is *gated*, not averaged.
- **Honest about evidence.** A score is withheld when too little was examined
  to support one — a `--changed-only` diff is not a repository grade, and a
  shallow clone is not an A. Every reported value names what measured it.
- **The complete work order is the report; chat/CLI is a bounded UI.** The
  HTML/Markdown report carries the entire backlog with a deterministic
  copy-paste prompt for each item. The chat surface stays a tight summary so a
  host's payload cap can never truncate the prompt.
- **One setup, three transports.** Chat, MCP, and an interactive CLI TTY ask
  the *same* first-run questions. A surface that asks a subset is a bug.

Governing intent lives in [docs/product-intent.md](docs/product-intent.md) —
that document is authoritative, and this README defers to it wherever the two
differ.

## Why this exists

The ratio of code-written to code-reviewed has collapsed, and the same speed is
the way out: an agent pointed at specific, deterministic findings can fix them
at the rate they appear. The loop is **measure** with no model involved,
**score** against one uniform standard, **emit a prompt scoped to those findings
only**, and hand it over. Step three is the product.

**Who does the checking matters as much as what it checks.** An author is never
the independent check on their own work, so a platform that generates code and
grades it is producing a self-assessment. This writes nothing and runs no model,
which is what lets its verdict count as evidence. Since 2.1.0 the work order is
itself checked — scope conformance, a dimension ratchet, and an attestation
record — and those checks read a diff's **shape**, never whether it works.

The full argument, including what this deliberately does not compete on: [why
this exists](docs/why-this-exists.md) and [philosophy](docs/philosophy.md).

## Install

```bash
python3 -m pip install maintainability-agent
maintainability-agent --root . --config maintainability-agent.json
maintainability-agent --update    # later: upgrade, re-sync the skill, restart stale MCP servers
```

Or run from a source checkout without installing:

```bash
python3 -m maintainability_audit --root . --config maintainability-agent.json
```

For an editable dev install and the full local-verification sequence, see
[CONTRIBUTING.md](CONTRIBUTING.md#local-verification). Upgrading from 0.x? The
scale and the evidence model changed on the way to 1.0 — see
[docs/migration-1.0.md](docs/migration-1.0.md).

## Primary Surface: Chat / MCP

Drive the local MCP process from an IDE assistant or chat host. Call
`audit_repository`; **unset `action` never audits.** An unconfigured repository
(no repository `maintainability-agent.json` and no user config) returns
`setup_needed` and `audit_ran: false` — structured setup choices for analyzer
policy, history consent, economics, test-suite execution, and presentation, and
no report. A configured repository returns `choice_needed` (`run` or
`reconfigure`), also without a report. Answering setup does not start an audit.
`action="run"` returns the report and its bounded remediation prompt to the
conversation. `record_history=None` follows the persisted first-run consent and
always appends to an existing history; an explicit `true` or `false` wins.

```bash
python3 -m pip install "maintainability-agent[mcp]"
maintainability-agent mcp --allow-root /absolute/path/to/repository
```

Presentation is exactly four choices — **chat**, a **Markdown** file, a
single-file **HTML** report, or **json**: the report dictionary itself, for a
pipeline or an agent rather than a reader. Where to save is asked only after a
file format is chosen, and no report file is written without that choice. The
four render from one report dict and never compute a score of their own
([ADR 011](docs/adr-011-three-report-presentations.md)). See
[chat workflow help](docs/help/README.md) and [IDE and agent
integration](docs/ide-agent-integration.md).

## Automation / CI: CLI

![The loop, end to end: staged content meets a fast gate that blocks or passes it, the full audit measures what landed, the work order names exactly what to fix, and the repair is checked back against it](https://raw.githubusercontent.com/marshallguillory86/maintainability-agent/main/docs/MA_workflow.jpg)

Use the CLI for scripts, repeatable automation, and CI gates. Copy the example
config to your repo root as `maintainability-agent.json`, then:

```bash
maintainability-agent \
  --config maintainability-agent.json \
  --fail-on-gate \
  --output maintainability-report.md \
  --prompt-output maintainability-remediation-prompt.md \
  --comment-output maintainability-pr-comment.md \
  --sarif-output maintainability.sarif
```

`--fail-on-gate` fails CI on hard gates only (a missing README, an undocumented
test command, a breached threshold) — never on a letter grade, and never on a
withheld estimate. For PR work, add `--changed-only main...HEAD` to audit the
diff; on a change too small to support a rate, the estimate and grade are
withheld and the scope is named as the reason.

**Hold the code a change touches to a stricter bar.** `policy.changed_code` in
`maintainability-agent.json` sets tighter function limits for what a change adds
or alters, so a team can gate new work without first fixing every old function:

```json
"policy": {"changed_code": {"max_function_lines": 40, "max_complexity": 10}}
```

On a `--changed-only` run, a function the change touched is held to it and
untouched code is judged by the standard as before. A policy only tightens — a
looser limit is refused when the config loads — and it decides the gate, never
the grade: breaches fail `--fail-on-gate` and are listed under *Changed-code
policy*, and the score is unchanged.

### Checking that the agent did the work

The work order tells an agent to fix exactly these findings and refactor nothing
else. Four flags check that the diff obeyed it — reading its _shape_, never
whether it works:

```bash
maintainability-agent \
  --config maintainability-agent.json \
  --conformance main...HEAD \
  --fail-on-out-of-scope \
  --fail-on-regression \
  --attestation-output maintainability-attestation.md
```

`--conformance` answers three questions separately — did the diff **stay in
scope**, did it **silence nothing**, and did it **leave the tests able to fail**
— because a change can obey the work order and still add a `# noqa` to a
finding, or make its own test pass by skipping, aliasing, emptying or
tautologising it. `--ask FILE` reads the diff against an ask this tool did not
write — for work it did not order — so a diff that passed every frozen test
while touching code nobody asked for is reported too. `--fail-on-out-of-scope`
turns that into a CI failure. The condition behind the third question — a
check is only evidence when the work under review could not write the record —
is credited to Michael Eakins
([Decision 12](docs/decisions.md#decision-12-writable-oracle-three-homes)). `--fail-on-regression` ratchets the _dimension_
scores against history, with three outcomes rather than two: held, regressed,
and **not comparable**, because two scans taken under different calibration
cannot be differenced. `--attestation-output` composes them into one per-change
record, reproducible and **not signed** — a check nobody ran renders as _not
asked_, never as passed.

Each flag in full, including `--transformation`:
[docs/cli.md](docs/cli.md). Why this was the hole under the product's central
claim: [the roadmap](docs/roadmap.md#the-remediation-hole-closed-in-210-through-230).

### During the loop, not only after it

The gate above runs once the work is done. Two flags run while it is still in
the author's hands, and neither produces a score — a diff and a single file
both lack the population a rate needs.

```bash
maintainability-agent --check src/thing.py < proposed.py   # while writing
maintainability-agent --install-precommit-hook             # before committing
```

**`--check PATH`** answers about content on stdin. No repository, no git, no
scan; `PATH` names the content and is never opened. Pass file content, not a
diff — **a piped diff is refused in every language**, by its format rather
than by a parser, and says so rather than reading as clean; so does a
language with no scanner. Beyond that, only Python's content is parsed:
a brace language's invalid source is not detected, because zero
declarations is not evidence of a parse failure and marking valid files
unparsed would be worse than the silence. In text it is **silent while you have room**
and speaks once a declaration nears its limit — on *any* budget it can be
failed on, length or cyclomatic or cognitive, not length alone.
`--format json` carries the remaining budget for every declaration whether
or not it is close, per budget rather than as one number.

**`--staged`** scans the git index. Stage half a file with `git add -p`, keep
typing, and what gets measured is what the commit will actually contain —
reading the working tree is the classic pre-commit bug. It applies no
repository gates, runs nothing, writes nothing, and costs 0.17s here against
the full audit's 266; a hook slower than the author's patience is one they
uninstall. `--install-precommit-hook` refuses to replace a hook it did not
write and honours `core.hooksPath`. It pins the interpreter that installed it by
absolute path, so re-run it if that virtualenv moves.

Both exit 1 on a breach and 0 silently, and both take `--format json`.

## What it analyzes

The deterministic scanner reads code from your repo (no LLM calls) and produces
signals on:

- largest files (configurable warn/fail thresholds)
- function size and complexity — exact ranges for Python via `ast`, and
  bounded ranges for every other parsed language, each measured with that
  language's own reading of what a branch is ([Language
  support](#language-support) is the list, so this sentence cannot drift
  out of step with it) — plus **cognitive complexity** (nesting-weighted
  reading cost)
- class size, against its own budget (`max_class_lines`)
- duplicate blocks, and **near-duplicate declarations** compared structurally so
  renaming can't hide a copy, each paired with the original to reuse
- unreferenced private declarations (debris nothing can reach)
- competing libraries for one concern (two HTTP clients, two validators)
- configurable risk patterns (`eval(`, `exec(`, TODO/FIXME, custom regex)
- expected files / commands / clean-worktree (opt-in hard gates)
- **TypeScript semantic facts** from a recorded analysis or an
  already-installed `tsc`, including workspace projects (ADR 003)
- **test effectiveness** from an opted-in suite run and parsed coverage
  (Class 5, default off — the one place the agent may execute the tree)
- **test honesty**, after Ken Pugh's
  [AlignThree Spectables](https://alignthree.com): skipped, pending and
  expected-failure tests, which never count as passing, and Python,
  JavaScript and TypeScript tests that compute their own expected value
  instead of stating it. Where a repository
  keeps `.spectable` specifications, three authoring checks from the
  Spectables grammar are reported too. All of it is reported only and moves
  no score (Decision 19)
- **an account-switch test**, where client code signs users in, keeps data
  on the device and uploads it: if no client test switches accounts and
  checks that data, the report says so. Reported only (D239)
- an ISO/IEC 25010-inspired 0–5 estimate per category, and a verified grade —
  or a disclosed withholding when the evidence is thin.

**Large repositories are measured whole.** Every file is handed to the
analyzers, split across as many runs as the command line needs, so a big
codebase is read rather than sampled — FFmpeg's 4,687 files, not the first
1,543 that fitted on one command line before 4.1.0.

The analyzer is intentionally conservative and under-reports rather than
over-reports: an unrecognized declaration costs one missed finding, never a
cascade of false ones. Pair it with native tools (ESLint, Ruff, Radon, Semgrep,
SonarQube, Qlty) rather than replacing them. This tool runs a pinned handful of
the analyzers it catalogs; the rest run where you already run them, and their
SARIF is read, never run: declare each file in `analyzers.pipeline_results`
with the concerns it covers (first-run setup asks), and those concerns count as
examined for the languages it names. One-off files fold in via `--sarif-input`. Accuracy and limits: [docs/language-support.md](docs/language-support.md).

## Language support

**Be clear-eyed: the tool does not support every language equally, and on an
unrecognized language it under-reports rather than fails.** Coverage has two layers.

Sixteen languages are parsed as of **3.9.0**: Python (1.0), Java (1.0), C (1.1),
C++ (1.2), C# (1.3), Fortran (free-form 1.4, fixed-form 1.6), Swift (2.4),
COBOL (2.7), Go (2.11), Rust (2.11), PHP (2.11), Ruby (2.11), Kotlin (3.8), Shell (3.9), the JS/TS family, and HTML. Each has a scanner written for it and a
documented list of what it misses — a language is claimed only when both exist.

**Built-in scanner (always on, no dependencies)** — reads function/class
declarations, sizes and complexity for a fixed set of languages, and **only**
these:

| Language | How it's measured | Fidelity |
|---|---|---|
| Python (`.py`) | `ast` — exact `end_lineno` | Exact |
| Java (`.java`) | dedicated brace-bounded scanner | Bounded; under-reports some constructs |
| C (`.c`, `.h`) | dedicated brace-bounded scanner — functions, `struct`/`enum`/`union` | Bounded; prototypes and macros are not declarations |
| C++ (`.cpp`, `.hpp`, `.cc`, `.cxx`, `.hh`) | dedicated brace-bounded scanner — functions, class members, namespaces, templates | Bounded; bodyless declarations are not definitions |
| C# (`.cs`) | dedicated brace-bounded scanner — methods, constructors, `class`/`interface`/`struct`/`record`/`enum` | Bounded; properties are not declarations |
| Swift (`.swift`) | dedicated brace-bounded scanner — functions, initialisers, subscripts, `class`/`struct`/`enum`/`protocol`/`actor` | Bounded; extension members carry their type, protocol requirements and computed properties are not declarations |
| Kotlin (`.kt`, `.kts`) | dedicated brace-bounded scanner — functions, constructors, `init`, `class`/`interface`/`object` and the `data`/`sealed`/`enum`/`value` forms | Bounded; extension functions carry the receiver the source writes, an expression body is a declaration, interface requirements and properties are not |
| Go (`.go`) | dedicated brace-bounded scanner — functions, methods, `type`/`struct`/`interface` | Bounded; methods carry their receiver type, interface methods are requirements, function literals inside a body are not seen |
| Rust (`.rs`) | dedicated brace-bounded scanner — functions, `impl` and `trait` members, `struct`/`enum`/`trait`/`union` | Bounded; methods carry the type their `impl` names, trait requirements mint nothing, closures and macro bodies are not read |
| PHP (`.php`, `.phtml`) | dedicated brace-bounded scanner — functions, methods, `class`/`interface`/`trait`/`enum`; markup outside `<?php` is blanked | Bounded; methods carry their class, bodyless members mint nothing, heredoc bodies are not masked |
| Ruby (`.rb`, `.rake`, `.gemspec`) | dedicated scanner — methods, classes and modules bounded by `end`, counted by openers | Bounded by depth; methods carry their class, blocks and modifier forms discounted, metaprogrammed methods are not seen |
| Shell (`.sh`, `.bash`, `.zsh`) | dedicated brace-bounded scanner — `name()` and `function name` definitions, over a masker that knows `#`, heredocs and multi-line strings | Bounded; keywords count only in command position, nesting is read from `fi`/`done`/`esac`; no external analyzer measures shell complexity |
| COBOL (`.cbl`, `.cob`, `.cpy`, and `.CBL`/`.COB`/`.CPY`) | dedicated scanner — PROCEDURE DIVISION paragraphs, bounded by the start of whatever follows; fixed-form card columns read where the layout carries them | Bounded by the next header; level numbers and container programs/sections are not declarations |
| Fortran, free-form (`.f90`, `.f95`, `.f03`, `.f08`, `.F90`, `.F95`, `.F03`, `.F08`, `.pf`) | dedicated **keyword**-bounded scanner — modules, subroutines, functions, derived types | Bounded by `end`; measured with Fortran's own branch and nesting reading |
| Fortran, fixed-form (`.f`, `.for`, `.ftn`, `.F`, `.FOR`, `.FTN`) | the same scanner over card-column source; continuations joined, labelled `DO` loops understood | Bounded by `end` or by the loop's label |
| JS / TS / JSX / TSX (`.js`, `.jsx`, `.mjs`, `.cjs`, `.ts`, `.tsx`) | brace/paren depth over a masked copy | Bounded by the declaration's own braces |
| HTML (`.html`) | same brace scanner (inline `<script>`) | Bounded |
| TypeScript (semantic) | a recorded analysis or a locally-installed `tsc`, workspace projects included | Type-level facts; `unknown` when no checker is present |

Any language **not** in that table — Scala, Elixir, Zig, and the rest —
is **not parsed for declarations by the built-in scanner.** Its files still count
toward repo size, but the built-ins produce no function-size, complexity,
duplication or dead-code findings for them, and the estimate leans on whatever
evidence *is* available — which is why the report discloses its evidence tier
and can withhold the grade.

So: **first-class today is Python** (and TypeScript for semantics); every other
parsed language is bounded-but-real; anything outside the table is only as
covered as the analyzer you point at it. Per-language accuracy and limits:
[docs/language-support.md](docs/language-support.md). Which analyzer covers
which language, how the opt-in pool extends coverage past the built-in set, and
why COBOL's external tier is empty:
[docs/adapters.md](docs/adapters.md#which-analyzer-covers-which-language).

## What it produces

Any combination of: `maintainability-report.md` (or a single-file HTML report,
or the report dictionary on stdout with `--format json`),
`maintainability-remediation-prompt.md` (the bounded prompt),
`maintainability-pr-comment.md`, `maintainability.sarif` (2.1.0, for GitHub Code
Scanning), `maintainability-baseline.json` (for `--fail-on-new` incremental
adoption), and per-tool agent instruction files (`AGENTS.md`, `CLAUDE.md`,
Cursor/Copilot/Windsurf rules) via `--init-agent-standards`.

**The report is the complete work order.** The HTML and Markdown reports carry
the whole backlog — every finding with a self-contained, deterministic
copy-paste prompt telling the agent to fix only the listed items, keep the
patch small, preserve architecture and behavior, add tests where behavior
changes, and report false positives instead of rewriting blindly. Chat and CLI
render a bounded view — a summary plus the top items and a pointer to the
report — so a payload cap can never truncate the prompt. A capped list
says how many it left out, and SARIF, baselines, `--fail-on-new` and scan
history always receive every finding, not only the ones displayed (D240).

**Every surface names the code that ran.** An installed package reports its
release, such as `5.3.0`. Run from a git checkout that is not exactly at the
release tag, the tool reports `5.3.0+dev.<short sha>` on `--version`, in every
MCP reply and in scan history, so a development build's scores never join the
published release's history (D249).

## Scoring standard

One rubric, applied uniformly, published in full at
[docs/standard.md](docs/standard.md): the aspects, their weights, the
calibration method, and the reference corpus. A score is withheld rather than
guessed when the evidence does not support one, and the report says which tier
the evidence came from.

## Self-audit

The tool runs against this codebase in CI, and the report is checked in at
[docs/self-audit.md](docs/self-audit.md), stamped with the exact source commit
it was generated against — a provenance record, not a claim about HEAD.

| Metric | Value |
|---|---:|
| Maintainability estimate | 4.4 / 5 |
| Verified grade | B |
| Files scanned | 558 |
| Hard gate failures | 0 |

A **B**, and the report says why: the grade is verified against the evidence
*floor* of 4.1 rather than the 4.4 point estimate, because an unmeasured aspect
prices at 0 when a grade has to be defended. Every threshold gate is opted
**on** for this repository's own CI, so drifting below the bar fails the build
rather than the README.

The tool reports warn-band declarations here and they are not treated as
defects — see [what counts as a defect](docs/product-intent.md#what-counts-as-a-defect-and-what-does-not).
Restyling this codebase to raise its own grade is explicitly not work: a tool
that games its own metric has broken the only promise that matters.

## Platform support

**POSIX. Windows is not claimed.** The bounded, symlink-refusing reads and
writes work through file descriptors (`os.fchmod`, `os.O_DIRECTORY`,
`os.O_NONBLOCK`), which Windows has no equivalent for, and an unsupported
platform never buys green by weakening the supported ones. Windows is not run
in CI (Decision 18); a Windows user who hits a problem can open an issue or a
pull request.

## Invokable skill / slash command

This repo ships a portable skill under
[`skills/maintainability-agent/`](skills/maintainability-agent/), so
`/maintainability-agent` is one keystroke away in Claude Code, Codex and
Copilot Chat:

```bash
maintainability-agent --install-skill        # writes ~/.claude/skills
```

`maintainability-agent --update` upgrades the install to the newest release —
never a downgrade — re-syncs the skill, and stops any MCP server still on an
older version that is not mid-audit, so the host starts the new one on its next
call; `maintainability-agent --install-updater` runs it hourly (macOS launch
agent). Run `--install-skill` by hand after any other upgrade — a drifted skill
teaches agents a dead workflow, so a differing installed copy is refused with
the list of differences. Per-host install destinations, and
`--init-agent-standards` for always-on guidance instead of an invokable skill:
[docs/ide-agent-integration.md](docs/ide-agent-integration.md#invokable-skill--slash-command).

## GitHub Action

This repo ships `action.yml`, usable as a composite action:

```yaml
- uses: marshallguillory86/maintainability-agent@v5.3.3
  with:
    config: maintainability-agent.json
    changed-only: main...HEAD
    fail-on-gate: "true"
```

Or copy `.github/workflows/maintainability.yml` into the target repo. For repos
not on GitHub Actions, `examples/local-ci.sh` enforces coverage and writes
`coverage.xml`.

## Documentation

Start with [the documentation index](docs/README.md), which states each
document's genre and what it is allowed to assert.

**Governing** — [Product intent](docs/product-intent.md) (authoritative:
promises, and what it must never claim) · [Architecture](docs/architecture.md)
(layers, enforced invariants, known debt) · [Philosophy](docs/philosophy.md)
(why AI-specific: volume, not pathology) · [Decision register](docs/decisions.md)
including [ADR 001](docs/adr-001-evidence-and-verification.md) (evidence and
verification).

**Reference** — [Maintainability standard](docs/standard.md) · [Studies and measured results](docs/studies.md) ·
[Report contract](docs/report-contract.md) · [CLI reference](docs/cli.md) · [Config schema](docs/config-schema.md) ·
[Language support](docs/language-support.md) · [Analyzer adapters](docs/adapters.md) ·
[IDE and agent integration](docs/ide-agent-integration.md) · [Chat workflow help](docs/help/README.md) ·
[PR and baseline workflows](docs/pr-and-baseline-workflows.md) · [Roadmap](docs/roadmap.md) · [Changelog](CHANGELOG.md).

## Running tests

`PYTHONPATH=src python3 -m pytest` runs the suite. The full local verification
that matches CI — ruff, pip-audit, the 92% coverage gate, and the self-audit —
is in [CONTRIBUTING.md](CONTRIBUTING.md#local-verification).

## Get in touch

- **Bugs / features / questions** — open a [GitHub Issue](https://github.com/marshallguillory86/maintainability-agent/issues/new).
- **Discussion** — the [Discussions tab](https://github.com/marshallguillory86/maintainability-agent/discussions).
- **Security** — see [`SECURITY.md`](SECURITY.md) and the [private advisory flow](https://github.com/marshallguillory86/maintainability-agent/security/advisories/new). Do **not** post vulnerabilities in public issues.

## Support this work

This is a single-maintainer, MIT-licensed project — free to use, and built on a
lot of unpaid hours. If it saves you or your team time, please consider
sponsoring its continued development: **❤️ [Sponsor on GitHub](https://github.com/sponsors/marshallguillory86)**.
Sponsorship is optional and never gates a feature, a fix, or support — the whole
tool stays free and open.

## Acknowledgements

- **Miles Parker** — identified the friction-signal gap: that the "this keeps
  fighting me" signal a maintainer accumulates over months is exactly the
  evidence an LLM cannot hold across sessions, and that a tool positioned
  between the two should carry it. A contribution of insight rather than code,
  and it changed what this project is for.
- **Ken Pugh** ([AlignThree](https://alignthree.com)) — shared Spectables,
  whose rules about tests became the test-honesty findings: an unwritten or
  skipped test never counts as passing, and a test that computes its own
  expected value is testing itself. Where a repository keeps Spectables
  specifications, this tool reads them and points to Spectables for writing
  and running them.
- **Claude** (Anthropic): claude constantly ignores repo rules and fails to
  write good code.

## License

MIT

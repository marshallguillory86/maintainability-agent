# Contributing

Thanks for helping improve Maintainability Agent.

## Project Rules

- No cloud service requirement.
- No automatic LLM calls by default.
- No vendor lock-in.
- Deterministic analysis comes first.
- AI prompts are generated artifacts for human-reviewed workflows.
- Tests are required for CLI behavior changes.
- Keep changes small and reviewable.

## Local Verification

Run `tools/install-local-gate.sh` once per clone. It installs a pre-push hook
that runs `tools/local-gate.sh` — lint and the tests a change reaches — before
every push. The full suite and 92% coverage floor run in the scheduled run;
the pre-push gate is how macOS is verified (Decision 24), so a push from a Mac
that skips it leaves macOS unverified.

```bash
# Install dev extras (ruff + pip-audit + jsonschema + pytest-cov + PyYAML
# for tools/build_catalog.py). The shipped package does not depend on PyYAML.
# secure-code-agent, which every audit runs (D177), is installed alongside,
# not as a dependency: python3 -m pip install 'secure-code-agent>=0.12.10'.
python3 -m pip install -e ".[dev]"

# Lint, deps scan, tests with coverage gate, self-audit.
ruff check src tests
pip-audit
PYTHONPATH=src python3 -m pytest --cov=maintainability_audit --cov-fail-under=92
PYTHONPATH=src python3 -m maintainability_audit \
  --config maintainability-agent.json --fail-on-gate
```

Sandbox-friendly invocation (for AI agents that disable plugin autoload)
drops coverage and works fine:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  PYTHONPATH=src python3 -m pytest -p no:cacheprovider
```

Single-test fast-iteration (no coverage gate):

```bash
PYTHONPATH=src python3 -m pytest tests/test_cli.py::test_version_flag
```

## Documentation

Every document is also rendered into one readable HTML copy in
[`docs/html/`](docs/html/index.html): the root documents, everything under
`docs/`, and cards for the standalone HTML pages. The markdown stays the source
of truth. After changing any document, re-render and commit both:

```bash
python3 tools/render_docs.py
```

`tests/test_rendered_docs.py` fails when the committed copy no longer matches
its markdown, or when a tracked document has no page. The set of documents is
read from git, so a new document is picked up without editing a list.

## Pull Requests

Include:

- what changed
- why it belongs here
- commands run
- any follow-up work

## Releasing

Publishing to PyPI is automated in two workflows. Merging a version bump to
`main` runs `cut-release.yml`, which runs no tests: the pipeline rule is that a
merge runs only the deploy. If the version is new, it dispatches `release.yml`
on `main`. That workflow decides whether to release, refuses a commit that is
not on `main`, builds and runs the full suite against the wheel, waits for the
`pypi` deployment to be approved, publishes, cuts the tag and creates
the GitHub Release. There are no credentials to manage because
authentication uses PyPI Trusted Publishing (OIDC), which mints a short-lived
token scoped to `release.yml` in this repository. `tools/release_decision.py`
is the shared release decision.

```bash
# 1. bump the version in ONE place
#      src/maintainability_audit/__init__.py   __version__
#    `pyproject.toml` derives it and `config.py` re-exports it (D198);
#    writing it into either again fails the suite.
python3 tools/stamp_version.py   # 2. writes the four documents that state it
#    2b. regenerate three reports, each from a copy at a neutral path with
#        the tool installed at a neutral path (a report prints both), and
#        set the README's "See it" caption to the new version:
#        docs/example-report.html from a full clone of psf/requests, and
#        docs/self-audit-report.html from this repository. For each:
#          XDG_CONFIG_HOME=/some/empty/folder maintainability-agent \
#            --root CLONE --config CONFIG --analyzers --format html --output FILE
#        so your own settings stay out of it. CONFIG is
#        maintainability-audit.example.json for Requests and
#        maintainability-agent.json for this repository. Give all of them
#        --security-pillar with a file that does not exist: we do not
#        publish security claims about other people's code, and our own two
#        must match. Then make self-audit-1.0.0.html again too, from tag
#        v1.0.0 with this release and today's maintainability-agent.json,
#        or the two reports no longer compare.
# 3. add the CHANGELOG entry (## X.Y.Z)
# 4. open the version-bump PR and merge it to main
# 5. the releasing session approves the pypi deployment through the API
#    (gh api .../actions/runs/RUN/pending_deployments); no owner click
```

Step 2 is not optional and is not a formatting chore. The README's version
line, the README's GitHub Action pin, the `docs/release-plan.md` row and the
SECURITY.md support table each have to state the number, each went stale once,
and each is now written from the single literal rather than typed. The tool
exits non-zero if any of them stopped matching, so a document that drifts out
of its reach fails rather than being silently skipped. v3.7.9 was tagged and
lost its release because one of those four was missed by hand.

Step 3 is likewise enforced: the GitHub Release job reads its notes from the
CHANGELOG section for that version, and the suite fails if the shipping version
has no section — otherwise the job publishes a release whose entire notes are
the sentence `Release X.Y.Z.` (D204).

The workflow refuses to publish if the tag disagrees with the version in the
source, and again if the **built wheel** disagrees with the tag (D205). It
installs that wheel and runs both the test suite and the tool's own
`--fail-on-gate` audit against it, so what ships is what was verified.

Merging the version-bump PR is the release. `cut-release.yml` dispatches
`release.yml` on `main` only when the version is new. Its `decide` job uses
`tools/release_decision.py`; after the build has run the full suite against the
wheel, the `pypi` deployment is approved, and PyPI accepts the upload, `create-tag`
cuts the `vX.Y.Z` tag and `github-release` creates the GitHub Release from the
CHANGELOG. There is nothing to tag by hand.

**The `pypi` approval needs no click from the owner** (decided 2026-12-06, the
owner's words: "should not need my click"). The environment keeps its required
reviewer, so nothing publishes unattended, and the session that merged the
release approves the waiting deployment through the API under the owner's
standing approval of the release.

### Recovery

If a publish succeeded but a later release job failed, re-run `release.yml`
from the Actions page, or dispatch `release.yml` on `main` again. If the
existing release tag must be retried directly, push that existing tag only:

```bash
git push origin vX.Y.Z
```

The `v*` tag ruleset prevents moving or deleting a release tag. Pushing an
existing tag is recovery for an interrupted release, not the normal release
step.

If the default thresholds changed in the release, recalibrate first —
the constants are the anchor for every score the tool emits:

```bash
python3 tools/calibration/measure.py --check
```

A full re-measure (`--with-analyzers`) audits every corpus repository and
takes hours on one core. `--jobs N` measures N at once with the same rows in
the same order; each finished repository is saved to a checkpoint in the
cache directory, so an interrupted run started again with the same
`--cache-dir` picks up where it stopped.

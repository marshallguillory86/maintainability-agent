# S2 — The citation that names nothing

Version 0.2.0 · 2026-12-04 · Owner: Marshall Guillory · Status: **Measured: bar missed; the detector does not ship**

Changelog: 0.2.0 measured the frozen sample and recorded that the acceptance bar was missed; 0.1.0 froze the detection rule, labelling rule and precision bar before the prototype was run.

**Genre: pre-registered contract.** This fixes the rule, corpus, labels and acceptance bar before any result exists. It is not a precision result.

## 1. Purpose

[Roadmap](../roadmap.md), “Claims without warrant,” item 1, is specimen D152: three docstrings named `opted_in_command` as the reader that made a design safe; the function did not exist. A function name in a docstring is indistinguishable from a function. This finding reports a docstring or comment that names a code entity the repository does not contain.

## 2. Traces to

- [Roadmap](../roadmap.md): “Claims without warrant,” item 1, and “Why this is not scheduled.”
- [ADR 014](../adr-014-absence-as-evidence.md): frozen bar, labelled corpus, non-gating; invariants 1–7 apply.
- [ADR 003](../adr-003-deterministic-semantic-policy.md) and [semantic prototype](../semantic-prototype.md): the 0.95 precedent and the rule that corpus and bar cannot change in the change that reports a result.
- [Decision 19](../decisions.md#decision-19-test-honesty-and-spectables-specs-after-ken-pugh): report-only findings reach the remediation prompt; no weight, band, grade or calibration constant moves.
- [Product intent](../product-intent.md): P1 (deterministic) and P7.
- [D152](../defect-register-chat-surface.md).

## 3. Interface

This increment reads Python only. Python is the language whose docstrings and comments the tool already reads through its AST and tokenizer. It adds no language support. Other languages wait for a separate measurement.

## 4. The rule

Read Python docstrings (module, class and function) and `#` comments in Python files the audit already treats as in scope; its excludes apply. Do not read docstring lines beginning with `>>>` or `...` (doctest). Do not read a comment that parses as a Python statement (commented-out code).

A candidate span is one of these:

1. A single- or double-backticked span.
2. A Sphinx role target such as ``:func:`x` ``, ``:class:`x` ``, ``:meth:`x` ``, ``:attr:`x` `` or ``:mod:`x` ``. Strip leading `~` and `.`.
3. Outside backticks, a token of the form `name()` or `a.b.c()` with empty parentheses.
4. Outside backticks, a dotted path `a.b` or longer whose first segment is a top-level module or package of the repository itself.

A span qualifies only when its whole content is a Python identifier or dotted path of identifiers, optionally followed by `()`, and it has citation shape: an underscore, dot, `()`, internal capital letter (CamelCase), or it came from a Sphinx role. A single plain lowercase word in backticks is prose, not a citation.

The following fixed exclusions are never hits:

- Python keywords and builtins; `True`, `False` and `None`.
- A name whose first segment is a standard-library module (`sys.stdlib_module_names`); a module the repository imports but does not contain (a third-party dependency); or a name imported from such a module anywhere in the repository.
- URLs and anything containing `://`, `/` or `\`; file names whose final segment has a common extension (`py`, `json`, `md`, `txt`, `toml`, `yml`, `yaml`, `cfg`, `ini`, `html`, `js`, `ts`, `sh`, `rst`, `csv`).
- Spans containing whitespace (shell commands or sentences), command-line flags (leading `-`), numbers and quoted literals.
- Upper-case names with no lower-case letter and no leading underscore (environment variables and constants named from outside the code).
- Placeholder names `foo`, `bar`, `baz`, `spam`, `eggs`, and names starting `my_` or `your_`.

A candidate resolves, and is not a hit, if its final segment appears as an identifier anywhere in the repository's own Python code: a def or class name, assignment or attribute target, parameter, keyword argument, attribute access, import alias, or module or package name (a `.py` file stem or package directory). A hit is a candidate that resolves nowhere. Resolution is by name, deliberately coarse; it trades recall for precision.

## 5. Acceptance criteria

A labeller reads the source around each sampled hit and the repository at the pinned commit. A true positive names, in the author's own voice, a code entity a reader would expect to find in this repository, and that entity exists nowhere in the repository's code (checked by whole-repository text search across all languages) or in the dependency or external API the passage is evidently about. Typical true positives are a renamed or removed function, a misspelled name, or a name that never existed.

A false positive is a name that exists somewhere (in another language in the tree, generated at runtime, in a dependency, or in the external system the passage describes), or a span that is not a code citation (prose, a value, configuration key, environment variable, CLI option, external file-format field, example or placeholder). Record a reason for every label. Label ambiguous cases false positive, never true: doubt counts against the detector.

The corpus is the Python members of `tools/calibration/corpus.json`: 13 repositories, each at its pinned commit: ansible, django, fastapi, flask, hackingtool, keras, localstack, manim, models, scrapy, transformers, youtube-dl and yt-dlp. This is an external corpus; none of the specimens were found in it.

List every hit sorted by repository, path, line and name. Draw the sample with fixed random seed `20261204`, at most 10 hits per repository, filled round-robin across repositories until at least 50 hits are labelled. If the corpus yields fewer than 50 hits total, label every hit; the bar is not met because there are too few to measure. Check in the labelled sample as `tests/fixtures/citation_resolution/labels.json`. Each entry carries repository, commit, path, line, cited name, verdict and reason.

The frozen bar is precision of at least **0.95** on at least **50 labelled hits**. The 0.95 follows the precedent in ADR 003 and [semantic-prototype.md](../semantic-prototype.md); it is stricter than the first proposed 0.90, and the stricter number stands. Recall has no minimum. Report precision with sample size and name the false-positive classes. If the bar is missed, the detector does not ship. Record measured precision and false-positive classes; under ADR 014 this is a real possible outcome.

The detection rule, exclusions, labelling rule, seed and bar cannot change in the change that reports a result. Changing exclusions after seeing labelled hits voids the measurement. A re-measurement draws a fresh sample with a new seed recorded in a new version of this note.

## 6. Invariants

If shipped, the finding is report-only on Decision 19's terms. It reaches the report and remediation prompt through the same finding, identity and prompt mechanisms Decision 19's findings use. It never fails `--fail-on-gate` and enters no score, weight, band, grade or calibration constant. A scored audit is byte-identical with and without it, apart from reported findings.

Every finding names the file, line and cited name (ADR 014 invariant 5). A file that cannot be parsed is reported as unread for this check, never as zero findings (ADR 014 invariant 4). Output is deterministic (P1).

## 7. Out of scope

Other languages; Markdown and other documentation files; resolving a name to a specific scope or signature (resolution is by name only); roadmap items 2 to 5 in “Claims without warrant.”

## 8. Tests

Planned only if the bar is met: the D152 shape (a docstring citing a function the tree does not define) must fire; every excluded class in section 4 must not fire; a name defined anywhere in the tree must not fire; and determinism and the byte-identical scored audit must hold.

## 9. Result

The labelled sample contains 50 hits from the 13-repository corpus, with 4 true positives and 46 false positives. Precision was **0.08** (4/50), against the frozen bar of **0.95 on at least 50 labelled hits**. The 1,887 total hits were distributed as follows: ansible 202, django 119, fastapi 37, flask 36, hackingtool 2, keras 187, localstack 71, manim 11, models 256, scrapy 46, transformers 871, youtube-dl 18 and yt-dlp 31.

The false-positive classes were:

- **external-system: names a function, class or field of another program or library the passage is about** (16): `requestUri` is a botocore/AWS service-model field; it appears in the repository's JSON service specs.
- **data-key-or-value: a configuration key, protocol field, dictionary key or string value, not a code entity** (9): `URIs` is a field of the Debian sources.list format, quoted from its man page.
- **url-or-address: a host name or e-mail domain read as a dotted module path** (8): `fastapi.tiangolo.com` is the documentation host inside a Markdown link.
- **prose-name: a shape dimension, mathematical symbol or descriptive name, not a code entity** (7): `time_length` names a tensor dimension in a shape description.
- **example-or-placeholder: an illustrative name in an example** (6): `get_FIELD_display()` stands for Django's per-field get_<field>_display() methods, generated at runtime from _get_FIELD_display.

Under [ADR 014](../adr-014-absence-as-evidence.md), resolution by name inside the tree cannot tell a name the tree should define from one that belongs to an external system, a data format or prose. The bar was missed, so the detector does not ship. A re-measurement needs a new rule and a fresh seed in a new version of this note, per section 5; none is scheduled.

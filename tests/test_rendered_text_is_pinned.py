# ruff: noqa: E501
"""Pin rendered text before a refactor.

Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.
"""

from maintainability_audit._analysis import Analysis, ToolCoverage
from maintainability_audit._documents import coverage_document
from maintainability_audit._html_view import _chart_sections
from maintainability_audit._metrics_types import Measurement
from maintainability_audit._pressures import _declaration_pressure, declined_dimensions
from maintainability_audit._prompt_sections import prompt_focus_sections, prompt_pressure_section
from maintainability_audit._runner import Outcome
from maintainability_audit._scan_history import ScanRecord
from maintainability_audit._semantic_view import semantic_markdown

LIMITS = {
    "warn_complexity": 8, "max_complexity": 15,
    "warn_function_lines": 40, "max_function_lines": 60,
    "warn_cognitive_complexity": 10, "max_cognitive_complexity": 20,
}


def _measurement(concept: str, value: float, unit: str = "a.py:f", path: str = "a.py") -> Measurement:
    return Measurement(concept, unit, value, "analyzer", path, 1)


def test_prompt_pressure_section_pins_scored_elevated_and_unscored_outputs() -> None:
    assert prompt_pressure_section({
        "maintainability_estimate": 4.2,
        "dimensions": {"risk": 2.0, "file_size": None, "declarations": 1.1},
        "reference": {"corpus_languages": ["Python", "Go"], "unanchored_languages": ["Rust"]},
        "verified_grade_blockers": [],
    }) == [
        "",
        "*Rust is parsed but is not in the reference corpus, so a grade reported for code in it is provisional: the findings are as good as the parser, the rate they are compared against was measured on other languages.*",
        "",
        "Where this repo is worse than typical real-world code",
        "(1.0x = the median of a mature open-source corpus of 2 of the 3 parsed languages; elevated dimensions only):",
        "",
        "- **risk** at 2.0x — configured risk patterns that need a human decision, not a blanket rewrite",
        "- **declarations** at 1.1x — functions that are too long or too branchy to hold in your head at once",
        "",
        "Start with `risk`. It is the dimension costing this repo the most.",
        "",
    ]
    assert prompt_pressure_section({
        "maintainability_estimate": 4.2,
        "dimensions": {"risk": 1.0, "file_size": None},
        "reference": {"corpus_languages": ["Python"], "unanchored_languages": []},
        "verified_grade_blockers": [],
    }) == [
        "No dimension exceeds what a mature open-source codebase carries. Prefer leaving this repo alone over manufacturing work; fix only findings listed below.", "",
    ]
    assert prompt_pressure_section({
        "maintainability_estimate": None,
        "dimensions": {"risk": 2.0},
        "reference": {"corpus_languages": [], "unanchored_languages": []},
        "evidence_status": {"status": "insufficient", "reasons": []},
        "verified_grade_blockers": [],
    }) == []


def test_prompt_focus_sections_pins_all_focus_categories_when_not_withheld() -> None:
    report = {
        "hard_gate_failures": [],
        "function_hotspots": [{"path": "hot.py", "name": "big", "start_line": 4, "lines": 90, "status": "fail", "complexity": 20}],
        "largest_files": [{"path": "huge.py", "lines": 900, "status": "fail"}],
        "risk_findings": [{"path": "risk.py", "line": 3, "name": "TODO", "text": "fix later"}],
        "duplicate_blocks": [{"count": 3, "locations": ["dup.py:10", "other.py:20"]}],
        "near_duplicates": [{"path": "near.py", "start_line": 5, "name": "copy", "similarity": 0.95, "duplicate_of": {"path": "orig.py", "start_line": 1, "name": "orig"}, "cross_file": True}],
        "dead_code": [{"path": "dead.py", "start_line": 7, "name": "unused", "lines": 12}],
        "divergent_idioms": [{"concern": "http", "count": 2, "packages": [{"package": "requests", "files": 9, "example": "a.py"}, {"package": "httpx", "files": 1, "example": "idiom.py"}]}],
        "work_order": [], "design_review_candidates": [],
    }
    assert prompt_focus_sections(report) == [
        "Function hotspots to inspect first:", "", "- `hot.py:4` `big` (90 lines, complexity 20, fail).", "",
        "Large files to inspect for responsibility splits:", "", "- `huge.py` has 900 lines (fail).", "",
        "Risk pattern findings to verify:", "", "- `risk.py:3` TODO: fix later", "",
        "Duplicate blocks to inspect:", "", "- Repeated block appears 3 times near: dup.py:10, other.py:20", "",
        "Near-duplicate logic — prefer reusing the existing declaration over keeping both:", "",
        "- `near.py:5` `copy` is 95% identical to `orig` at `orig.py:1` (different file — likely written without knowing the first existed)", "",
        "Collapse a pair only when both copies genuinely represent the same responsibility. Two functions that merely look alike today, and would need to change for different reasons tomorrow, should stay separate — say so rather than merging them.", "",
        "Unreferenced private declarations — candidates for deletion:", "",
        "- `dead.py:7` `unused` (12 lines) is private and referenced nowhere in the repository", "",
        "Confirm each one before deleting. A name reached only through dynamic dispatch — `getattr`, a string-keyed lookup table, a framework that resolves by convention — is indistinguishable from a dead one here. If a finding is reachable that way, say so and leave it.", "",
        "Competing libraries for one concern:", "", "- **http** is served by `requests` in 9 file(s), `httpx` in 1 file(s). The least-used is `httpx` — for example `idiom.py`.", "",
        "Consolidating on the majority library is usually right, but confirm this is not a migration in progress before moving anything. If it is deliberate — a deprecated path being retired, or a genuine capability difference — say so and leave it.", "",
    ]


def test_prompt_focus_sections_withholds_every_category_for_major_projects() -> None:
    report = {
        "hard_gate_failures": [], "function_hotspots": [], "largest_files": [], "risk_findings": [],
        "duplicate_blocks": [{"count": 2, "locations": ["dup.py:1"]}],
        "near_duplicates": [{"path": "near.py", "start_line": 1, "name": "n", "similarity": 0.9, "duplicate_of": {"path": "orig.py", "start_line": 1, "name": "o"}, "cross_file": False}],
        "dead_code": [{"path": "dead.py", "start_line": 1, "name": "d", "lines": 2}],
        "divergent_idioms": [{"concern": "http", "packages": [{"package": "a", "files": 2, "example": "a.py"}, {"package": "b", "files": 1, "example": "b.py"}]}],
        "work_order": [
            {"finding_class": "duplicate-block", "band": "major-project", "path": "dup.py", "line": 1},
            {"finding_class": "near-duplicate", "band": "major-project", "path": "near.py", "line": 1},
            {"finding_class": "dead-code", "band": "major-project", "path": "dead.py", "line": 1},
            {"finding_class": "competing-libraries", "band": "major-project", "path": "b.py", "line": None},
        ],
        "design_review_candidates": [],
    }
    assert prompt_focus_sections(report) == []


def test_declined_dimensions_pins_empty_single_and_several_missing_concepts() -> None:
    assert declined_dimensions([]) == ()
    assert declined_dimensions([_measurement("cyclomatic_complexity", 5), _measurement("declaration_lines", 20)]) == ({
        "dimension": "declarations", "languages": ["Python"], "measured_by": "built-in detectors",
        "missing_concepts": ["cognitive_complexity"],
        "reason": "no analyzer supplied cognitive_complexity for Python, and a declaration rate built from a narrower criterion set is not comparable to the rubric's, which fails a declaration on any of the three",
    },)
    assert declined_dimensions([
        _measurement("cyclomatic_complexity", 5, "a.py:f"), _measurement("declaration_lines", 20, "a.py:f"),
        _measurement("cyclomatic_complexity", 5, "b.go:g", "b.go"),
    ]) == ({
        "dimension": "declarations", "languages": ["Go", "Python"], "measured_by": "built-in detectors",
        "missing_concepts": ["cognitive_complexity", "declaration_lines"],
        "reason": "no analyzer supplied cognitive_complexity, declaration_lines for Go, Python, and a declaration rate built from a narrower criterion set is not comparable to the rubric's, which fails a declaration on any of the three",
    },)


def test_declined_dimensions_pins_completed_missing_concepts() -> None:
    readings = [_measurement("cyclomatic_complexity", 5), _measurement("declaration_lines", 20)]
    assert declined_dimensions(readings, built_in={("a.py", 1): {"cognitive_complexity": 4.0}}, root="/") == ({
        "dimension": "declarations", "languages": ["Python"],
        "measured_by": "analyzers, completed by built-in detectors", "missing_concepts": ["cognitive_complexity"],
        "reason": "no analyzer supplies cognitive_complexity for Python, so the built-in scanner supplied it for those declarations and the analyzers supplied the rest; the criterion set is complete per declaration, which is what makes the rate comparable to the rubric's",
    },)


def test_declaration_pressure_pins_unscored_and_banded_scored_results() -> None:
    assert _declaration_pressure([], LIMITS, False) == {"declarations": None}
    assert _declaration_pressure([
        _measurement("cyclomatic_complexity", 5), _measurement("declaration_lines", 20), _measurement("cognitive_complexity", 4),
    ], LIMITS, False) == {"declarations": 0.25}
    assert _declaration_pressure([
        _measurement("cyclomatic_complexity", 30), _measurement("declaration_lines", 70), _measurement("cognitive_complexity", 25),
    ], LIMITS, False) == {"declarations": 1.0}


def test_coverage_document_pins_empty_population() -> None:
    assert coverage_document(Analysis()) == {
        "sources": {"built_in": 0, "analyzers": 0},
        "selection": {"concerns": [], "depth": "", "license_policy": "", "runnable": [], "inventory_filtered": []},
        "tools_attempted": 0, "tools_contributed": 0, "by_outcome": {},
        "scored_languages": [], "concepts_covered": [], "by_language": {}, "gaps_by_language": {},
        "concepts_single_source": [], "concepts_unexamined": [], "error": None,
    }


def test_coverage_document_pins_optional_fields_and_outcomes() -> None:
    analysis = Analysis(
        concerns=("complexity", "types", "dead-code"), depth="deep", license_policy="permissive",
        languages={"Python": "python", "Go": "go"}, scored_languages=("Go", "Python"), coverage=[
            ToolCoverage("built", Outcome.RAN.value, version="1", concepts=("complexity",), tier="built-in", languages=("Python",), measurements=2, findings=1, duration_seconds=1.5, stale=False, source_mtime=10, class_mtime=9, detail="built detail"),
            ToolCoverage("zeta", Outcome.RAN.value, version="2", concepts=("types",), languages=("Python",), measurements=3, findings=2, duration_seconds=2.5, truncated=True, stale=True, source_mtime=20, class_mtime=10),
            ToolCoverage("bad", Outcome.RAN.value, concepts=("dead-code",), languages=("Go",), parse_error="bad output"),
            ToolCoverage("miss", Outcome.NOT_INSTALLED.value, concepts=("types",), detail="absent", inventory_filtered=True),
        ],
    )
    assert coverage_document(analysis) == {
        "sources": {"built_in": 1, "analyzers": 1},
        "selection": {"concerns": ["complexity", "types", "dead-code"], "depth": "deep", "license_policy": "permissive", "runnable": ["bad", "zeta"], "inventory_filtered": ["miss"]},
        "tools_attempted": 3, "tools_contributed": 1, "stale_artifact_evidence": True,
        "by_outcome": {
            "ran": [
                {"tool": "built", "tier": "built-in", "concepts": ["complexity"], "languages": ["Python"], "version": "1", "measurements": 2, "findings": 1, "seconds": 1.5, "stale": False, "source_mtime": 10, "class_mtime": 9, "detail": "built detail"},
                {"tool": "zeta", "tier": "analyzer", "concepts": ["types"], "languages": ["Python"], "version": "2", "measurements": 3, "findings": 2, "seconds": 2.5, "truncated": True, "stale": True, "source_mtime": 20, "class_mtime": 10},
            ],
            "parse-error": [{"tool": "bad", "tier": "analyzer", "concepts": ["dead-code"], "languages": ["Go"], "parse_error": "bad output"}],
            "not-installed": [{"tool": "miss", "tier": "analyzer", "concepts": ["types"], "detail": "absent"}],
        },
        "scored_languages": ["Go", "Python"], "concepts_covered": [], "by_language": {"Go": [], "Python": []},
        "gaps_by_language": {"Go": ["complexity", "dead-code", "types"], "Python": ["complexity", "dead-code", "types"]},
        "concepts_single_source": ["complexity"], "concepts_unexamined": ["dead-code", "types"], "error": None,
    }


def _record(*, at: str = "2026-01-02", estimate: float | None = None, pillars: dict[str, float] | None = None, practice: int | None = None) -> ScanRecord:
    return ScanRecord(at, "a", "main", "full", "1", 0.0, "d", (), (), estimate, categories={"risk": 1.0}, pillars=pillars or {}, practice_level=practice)


def test_chart_sections_pins_empty_history_and_category_chart() -> None:
    assert _chart_sections([], {"categories": {"risk": 1.0}}) == [
        "<h2>Estimate over recorded scans</h2>",
        '<svg id="chart-estimate" viewBox="0 0 680 284" role="img" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system,\'Segoe UI\',Roboto,sans-serif"><rect x="0" y="0" width="680" height="284" fill="#fff"/><line x1="54" y1="236.0" x2="660" y2="236.0" stroke="#e8edf3" stroke-width="1"/><text x="46" y="239.5" text-anchor="end" font-size="11" fill="#334155">0</text><line x1="54" y1="192.8" x2="660" y2="192.8" stroke="#e8edf3" stroke-width="1"/><text x="46" y="196.3" text-anchor="end" font-size="11" fill="#334155">1</text><line x1="54" y1="149.6" x2="660" y2="149.6" stroke="#e8edf3" stroke-width="1"/><text x="46" y="153.1" text-anchor="end" font-size="11" fill="#334155">2</text><line x1="54" y1="106.4" x2="660" y2="106.4" stroke="#e8edf3" stroke-width="1"/><text x="46" y="109.9" text-anchor="end" font-size="11" fill="#334155">3</text><line x1="54" y1="63.2" x2="660" y2="63.2" stroke="#e8edf3" stroke-width="1"/><text x="46" y="66.7" text-anchor="end" font-size="11" fill="#334155">4</text><line x1="54" y1="20.0" x2="660" y2="20.0" stroke="#e8edf3" stroke-width="1"/><text x="46" y="23.5" text-anchor="end" font-size="11" fill="#334155">5</text><line x1="54" y1="20" x2="54" y2="236" stroke="#94a3b8" stroke-width="1"/><line x1="54" y1="236" x2="660" y2="236" stroke="#94a3b8" stroke-width="1"/><text x="16" y="128" font-size="11" fill="#334155" transform="rotate(-90 16 128)" text-anchor="middle">score (0-5)</text><text x="340" y="128" text-anchor="middle" fill="#94a3b8" font-size="13">No history yet</text></svg>',
        "<h2>Pillars over time (condition)</h2>",
        '<svg id="chart-pillars" viewBox="0 0 680 308" role="img" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system,\'Segoe UI\',Roboto,sans-serif"><rect x="0" y="0" width="680" height="308" fill="#fff"/><line x1="54" y1="236.0" x2="660" y2="236.0" stroke="#e8edf3" stroke-width="1"/><text x="46" y="239.5" text-anchor="end" font-size="11" fill="#334155">0</text><line x1="54" y1="192.8" x2="660" y2="192.8" stroke="#e8edf3" stroke-width="1"/><text x="46" y="196.3" text-anchor="end" font-size="11" fill="#334155">1</text><line x1="54" y1="149.6" x2="660" y2="149.6" stroke="#e8edf3" stroke-width="1"/><text x="46" y="153.1" text-anchor="end" font-size="11" fill="#334155">2</text><line x1="54" y1="106.4" x2="660" y2="106.4" stroke="#e8edf3" stroke-width="1"/><text x="46" y="109.9" text-anchor="end" font-size="11" fill="#334155">3</text><line x1="54" y1="63.2" x2="660" y2="63.2" stroke="#e8edf3" stroke-width="1"/><text x="46" y="66.7" text-anchor="end" font-size="11" fill="#334155">4</text><line x1="54" y1="20.0" x2="660" y2="20.0" stroke="#e8edf3" stroke-width="1"/><text x="46" y="23.5" text-anchor="end" font-size="11" fill="#334155">5</text><line x1="54" y1="20" x2="54" y2="236" stroke="#94a3b8" stroke-width="1"/><line x1="54" y1="236" x2="660" y2="236" stroke="#94a3b8" stroke-width="1"/><text x="16" y="128" font-size="11" fill="#334155" transform="rotate(-90 16 128)" text-anchor="middle">condition (0-5)</text><text x="340" y="128" text-anchor="middle" fill="#94a3b8" font-size="13">No history yet</text></svg>',
        "<p class='gap-note'>No history yet.</p>",
        "<h2>Practice level over time (maturity — a separate series)</h2>",
        '<svg id="chart-practice" viewBox="0 0 680 284" role="img" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system,\'Segoe UI\',Roboto,sans-serif"><rect x="0" y="0" width="680" height="284" fill="#fff"/><line x1="54" y1="236.0" x2="660" y2="236.0" stroke="#e8edf3" stroke-width="1"/><text x="46" y="239.5" text-anchor="end" font-size="11" fill="#334155">0</text><line x1="54" y1="192.8" x2="660" y2="192.8" stroke="#e8edf3" stroke-width="1"/><text x="46" y="196.3" text-anchor="end" font-size="11" fill="#334155">1</text><line x1="54" y1="149.6" x2="660" y2="149.6" stroke="#e8edf3" stroke-width="1"/><text x="46" y="153.1" text-anchor="end" font-size="11" fill="#334155">2</text><line x1="54" y1="106.4" x2="660" y2="106.4" stroke="#e8edf3" stroke-width="1"/><text x="46" y="109.9" text-anchor="end" font-size="11" fill="#334155">3</text><line x1="54" y1="63.2" x2="660" y2="63.2" stroke="#e8edf3" stroke-width="1"/><text x="46" y="66.7" text-anchor="end" font-size="11" fill="#334155">4</text><line x1="54" y1="20.0" x2="660" y2="20.0" stroke="#e8edf3" stroke-width="1"/><text x="46" y="23.5" text-anchor="end" font-size="11" fill="#334155">5</text><line x1="54" y1="20" x2="54" y2="236" stroke="#94a3b8" stroke-width="1"/><line x1="54" y1="236" x2="660" y2="236" stroke="#94a3b8" stroke-width="1"/><text x="16" y="128" font-size="11" fill="#334155" transform="rotate(-90 16 128)" text-anchor="middle">maturity (0-5)</text><text x="340" y="128" text-anchor="middle" fill="#94a3b8" font-size="13">No history yet</text></svg>',
        "<p class='gap-note'>No history yet.</p>",
        "<h2>Categories, this scan</h2>",
        '<svg id="chart-categories" viewBox="0 0 680 284" role="img" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system,\'Segoe UI\',Roboto,sans-serif"><rect x="0" y="0" width="680" height="284" fill="#fff"/><line x1="54" y1="236.0" x2="660" y2="236.0" stroke="#e8edf3" stroke-width="1"/><text x="46" y="239.5" text-anchor="end" font-size="11" fill="#334155">0</text><line x1="54" y1="192.8" x2="660" y2="192.8" stroke="#e8edf3" stroke-width="1"/><text x="46" y="196.3" text-anchor="end" font-size="11" fill="#334155">1</text><line x1="54" y1="149.6" x2="660" y2="149.6" stroke="#e8edf3" stroke-width="1"/><text x="46" y="153.1" text-anchor="end" font-size="11" fill="#334155">2</text><line x1="54" y1="106.4" x2="660" y2="106.4" stroke="#e8edf3" stroke-width="1"/><text x="46" y="109.9" text-anchor="end" font-size="11" fill="#334155">3</text><line x1="54" y1="63.2" x2="660" y2="63.2" stroke="#e8edf3" stroke-width="1"/><text x="46" y="66.7" text-anchor="end" font-size="11" fill="#334155">4</text><line x1="54" y1="20.0" x2="660" y2="20.0" stroke="#e8edf3" stroke-width="1"/><text x="46" y="23.5" text-anchor="end" font-size="11" fill="#334155">5</text><line x1="54" y1="20" x2="54" y2="236" stroke="#94a3b8" stroke-width="1"/><line x1="54" y1="236" x2="660" y2="236" stroke="#94a3b8" stroke-width="1"/><text x="16" y="128" font-size="11" fill="#334155" transform="rotate(-90 16 128)" text-anchor="middle">score (0-5)</text><rect x="144.9" y="192.8" width="424.2" height="43.2" rx="2" fill="#2b6cb0"><title>risk: 1.0</title></rect><text x="357.0" y="187.8" text-anchor="middle" font-size="10" fill="#334155">1</text><text x="357.0" y="250.0" text-anchor="end" font-size="10" fill="#334155" transform="rotate(-30 357.0 250.0)">risk</text></svg>',
    ]


def test_chart_sections_pins_records_with_and_without_estimates_pillars_and_practice() -> None:
    records = [_record(estimate=2.0, pillars={"quality": 3.0}, practice=4), _record(at="2026-02-03")]
    result = _chart_sections(records, {"categories": {"risk": 1.0}})
    assert result[0] == "<h2>Estimate over recorded scans</h2>"
    assert result[1].endswith('<circle cx="54.0" cy="149.6" r="3" fill="#2b6cb0"><title>scan 1: 2.0</title></circle></svg>')
    assert result[2] == "<h2>Pillars over time (condition)</h2>"
    assert result[4] == "<p class='gap-note'>1 of 2 recorded scans predate this series (schema 1) and appear as gaps.</p>"
    assert result[5] == "<h2>Practice level over time (maturity — a separate series)</h2>"
    assert result[7] == "<p class='gap-note'>1 of 2 recorded scans predate this series (schema 1) and appear as gaps.</p>"


def test_semantic_markdown_pins_unknown_known_and_findings() -> None:
    assert semantic_markdown(None, None) == []
    assert semantic_markdown([], {"status": "unknown", "language": "TypeScript", "reason": "no pass"}) == [
        "## Semantic Findings (ADR 003)", "", "TypeScript semantic coverage: **unknown** — no pass", "",
    ]
    assert semantic_markdown([], {"status": "known", "language": "TypeScript", "tool": "tsc", "version": "5.4"}) == [
        "## Semantic Findings (ADR 003)", "", "TypeScript semantic coverage: **known** via tsc 5.4. Other languages have unknown semantic coverage.", "",
    ]
    assert semantic_markdown([
        {"class": "universal", "source_evidence": {"path": "src/a.ts"}, "message": "typed"},
        {"class": "policy", "policy_entry": "no-any", "source_evidence": {"path": "src/b.ts"}, "message": "policy"},
    ], {"status": "known", "tool": "tsc", "version": "5.4"}) == [
        "## Semantic Findings (ADR 003)", "", "TypeScript semantic coverage: **known** via tsc 5.4. Other languages have unknown semantic coverage.", "",
        "- **Typed fact**: `src/a.ts` — typed", "- **Configured policy** `no-any`: `src/b.ts` — policy", "",
    ]

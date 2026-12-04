"""The measured pressures a summary carries, as rates.

Split out of ``scoring`` when that module crossed the file-length gate
this tool enforces on everyone else. The seam is a real one rather than
a convenience: this layer knows only about counts and populations, the
aspect layer turns pressures into 0-5 scores, and ``scoring`` bands and
grades them. Nothing here imports either of the two above it, so the
dependency runs one way.

**Every count arrives as a typed evidence state** (ADR 001 stage 4). The
previous version read the summary dictionary with ``get(name, 0)``,
which silently turned "this report does not say how many risk findings
there were" into "there were none" — a perfect score for saying
nothing. Six audit rounds fixed instances of that shape; a seventh
found four more fields carrying it. The defence was a companion
function listing which keys had to be present, which worked only for as
long as someone remembered to extend the list.

A pressure is now computed **only from ``Measured`` inputs**. Any other
state makes the pressure ``None``, which travels as "unmeasured" all
the way to the aspect and prices at zero in the evidence floor. There is
no default to forget to guard.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from ._bands import SEVERE
from ._calibration import DIMENSION_REFERENCES, WARN_WEIGHT
from ._criteria_scope import (
    ANALYZER_DIMENSIONS as ANALYZER_DIMENSIONS,
)
from ._criteria_scope import (
    DECLARATION_CRITERIA as DECLARATION_CRITERIA,
)
from ._criteria_scope import (
    _languages_missing_a_criterion,
    _scored_units,
    _unit_languages,
    complete_from_built_ins,
    unit_locations,
)
from ._criteria_scope import (
    declaration_concepts_missing as declaration_concepts_missing,
)
from ._metrics_types import Measurement, is_test_path
from .evidence import Measured, SummaryEvidence, Unknown


def measured(state: object) -> float | None:
    """The number a state carries, or ``None`` if it does not carry one.

    The single place evidence states become arithmetic. ``Measured(0)``
    returns ``0.0``; ``Unknown`` and ``NotApplicable`` return ``None``
    and cannot be mistaken for it.
    """
    return float(state.value) if isinstance(state, Measured) else None


def _rate(count: float, population: float) -> float:
    return count / population if population > 0 else 0.0


def _weighted_rate(
    failures: float | None, warnings: float | None, population: float | None
) -> float | None:
    """Failure rate plus discounted warning rate, or None if anything is unknown."""
    if failures is None or warnings is None or population is None:
        return None
    return _rate(failures, population) + WARN_WEIGHT * _rate(warnings, population)


def _ratio(count: float | None, population: float | None) -> float | None:
    if count is None or population is None:
        return None
    return _rate(count, population)


def _banded(banded_state: object, population: float | None,
            failures: float | None, warnings: float | None) -> float | None:
    """The band-matrix pressure where the scan recorded one (ADR 008, 3.2).

    Population gates first: zero or unmeasured units is None whatever a
    banded field says — a mean over nothing is not clean. The count rate
    remains only as the fallback for evidence written before the bands
    were stored (schema-1 reports, hand-built fixtures); every live scan
    records the banded value, which is what lets complexity 16 and 45
    stop being the same fact.
    """
    if population is None or population <= 0:
        return None
    value = measured(banded_state)
    if value is not None:
        return float(value)
    if isinstance(banded_state, Unknown):
        # Withheld, not absent, and priced at the worst case. The band is a
        # refinement that can only *add* pressure over the count rate (a
        # warn at complexity 12 is worse than a plain warn), so falling
        # back to the count rate when the band is withheld only improved
        # the score -- the P3 hole the `e88b429` audit named. Dropping the
        # dimension is no better: averaging over the rest can still improve
        # the estimate when the withheld dimension was worse than its
        # peers. `SEVERE` is the only value that cannot improve any
        # dimension, so withholding a band can never raise the estimate,
        # and the field is required (`_verification`) so the grade is
        # withheld too.
        return SEVERE
    return _weighted_rate(failures, warnings, population)


def _size_and_gate_pressures(
    *,
    file_band: object, files: float | None,
    file_failures: float | None, file_warnings: float | None,
    declaration_band: object, declarations: float | None,
    function_failures: float | None, function_warnings: float | None,
    gates: float | None,
) -> dict[str, float | None]:
    """The three pressures both count families share, computed once.

    ``dimension_pressures`` and ``production_pressures`` ask the same
    three questions of two different families of counts — all code, and
    production only. The *counts* differ and are read at the call sites,
    where the field names stay literal and greppable; the arithmetic
    over them is one thing and lives here.

    Split when the two read as an 81%-similar pair: near-copies drift
    apart silently, and the band-withholding rule below is exactly the
    kind of rule that must not hold in one copy and not the other.
    """
    return {
        "file_size": _banded(file_band, files, file_failures, file_warnings),
        "declarations": _banded(
            declaration_band, declarations, function_failures, function_warnings,
        ),
        # Gates are discrete policy breaches, not a population sample, so
        # they are scaled to sit on the same footing as a rate.
        "gates": None if gates is None else 0.05 * gates,
    }


def dimension_pressures(summary: SummaryEvidence) -> dict[str, float | None]:
    """The five independently-sourced pressures, as rates.

    Unlike the previous model's five categories — which were five linear
    re-weightings of the same handful of counts — each of these is drawn
    from a different measurement, so they can disagree with each other.

    ``None`` for a dimension whose inputs were not all measured.
    """
    files = measured(summary.files_scanned)
    return {
        **_size_and_gate_pressures(
            file_band=summary.file_band_pressure,
            files=files,
            file_failures=measured(summary.file_failures),
            file_warnings=measured(summary.file_warnings),
            declaration_band=summary.declaration_band_pressure,
            declarations=measured(summary.declarations_scanned),
            function_failures=measured(summary.function_failures),
            function_warnings=measured(summary.function_warnings),
            gates=measured(summary.hard_gate_failures),
        ),
        "duplication": _ratio(measured(summary.duplicate_blocks), files),
        "risk": _ratio(measured(summary.risk_findings), files),
    }


def production_pressures(summary: SummaryEvidence) -> dict[str, float | None]:
    """The same pressures, counting production code only.

    ``analyzability`` and ``testability`` ask how understandable and how
    testable the *production* code is. Charging them for a long test body
    inverts the incentive — extracting duplicated test setup into a
    fixture would lower the score for improving the code.

    Production counts take no fallback to the combined figure: an
    ``Unknown`` stays unknown. A fallback was tried and killed twice —
    the report contract establishes that **no consumer rescores a
    historical report**, so it served no real caller, and it silently
    resurrected an ``Unknown`` as a measured value. Deleting
    ``production_declarations_scanned`` produced a measured pressure and
    raised the reported overall from 4.3 to 4.6. ADR 001 §3 forbids
    exactly this: compatibility for a consumer that does not exist.
    """
    return _size_and_gate_pressures(
        file_band=summary.production_file_band_pressure,
        files=measured(summary.production_files_scanned),
        file_failures=measured(summary.production_file_failures),
        file_warnings=measured(summary.production_file_warnings),
        declaration_band=summary.production_declaration_band_pressure,
        declarations=measured(summary.production_declarations_scanned),
        function_failures=measured(summary.production_function_failures),
        function_warnings=measured(summary.production_function_warnings),
        gates=measured(summary.production_hard_gate_failures),
    )


def normalize_production(summary: SummaryEvidence) -> dict[str, float | None]:
    """Production-only pressures, in the same normalized units."""
    return normalize(production_pressures(summary))


def normalize(pressures: dict[str, float | None]) -> dict[str, float | None]:
    """Express each pressure as a multiple of what real code carries.

    1.0 means "typical of the mature OSS corpus". 2.0 means twice the
    trouble a well-run real codebase shows on that dimension. This is
    the unit the report should speak in, because "duplication 3.1x" is
    actionable in a way that "duplication 0.6346" is not.
    """
    return {
        name: None if value is None else _relative(value, DIMENSION_REFERENCES[name])
        for name, value in pressures.items()
    }


def _relative(value: float, reference: float) -> float:
    """Express a pressure as a multiple of its reference.

    A reference of zero means the corpus showed none of this at all, so
    there is nothing to be a multiple *of*. Report 0.0 rather than
    dividing — the dimension simply carries no signal for this scale.
    """
    if reference <= 0:
        return 0.0
    return value / reference


def _units_by_concept(
    measurements: list[Measurement], production_only: bool
) -> dict[str, dict[str, float]]:
    """Each declaration's analyzer readings, keyed by unit then concept."""
    per_unit: dict[str, dict[str, float]] = defaultdict(dict)
    for measurement in measurements:
        if production_only and is_test_path(measurement.path or measurement.unit):
            continue
        per_unit[measurement.unit][measurement.concept] = measurement.value
    return per_unit


def declined_dimensions(
    measurements: list[Measurement],
    production_only: bool = False,
    built_in: dict[tuple[str, int], dict[str, float]] | None = None,
    root: str = "",
) -> tuple[dict[str, Any], ...]:
    """Dimensions the analyzer tier could not drive, and why.

    Reported so the built-in fallback is attributable rather than
    inferred from a missing number (P8).

    Per language, and it must be: this is the sentence the reader is
    given for why a built-in number is standing in, and the union across
    the repository could not produce a true one. It said nothing at all
    whenever *some* language supplied the missing criterion, which is the
    reporting half of D137 — a C repository with one `setup.py` both
    scored its C on two criteria and printed no note saying so.
    """
    raw = _units_by_concept(measurements, production_only)
    before = _languages_missing_a_criterion(raw, _unit_languages(measurements))
    if not before:
        return ()

    completed = raw
    if built_in:
        completed = complete_from_built_ins(
            raw, unit_locations(measurements, root), built_in)
    after = _languages_missing_a_criterion(completed, _unit_languages(measurements))
    # An empty population is a fallback too. Completion drops units the
    # scanner never read, so "no language is missing a criterion" can
    # mean every unit was dropped — and `_declaration_pressure` returns
    # `None` for that, which is the fallback. Reporting it as completed
    # would put the two out of step again, which is the whole reason
    # this function shares `_units_by_concept` with the scorer.
    if not completed:
        after = before

    # The same computation the score runs, deliberately. Reporting a
    # fallback the scorer did not take — or staying silent about one it
    # did — is how a report came to say "analyzer readings for
    # declarations" and "declarations measured by built-in detectors" in
    # the same document, which is worse than either alone.
    if after:
        return (_declined_entry(after),)
    # Completed rather than declined: the analyzers drove the dimension,
    # and the built-in tier supplied the criteria no analyzer measures.
    # P8 wants that composition visible, because "analyzer readings"
    # alone would credit the pool for the scanner's work — which is the
    # defect D68 filed against this very sentence.
    return (_completed_entry(before),)


def _concepts_and_languages(gaps: Any) -> tuple[list[str], list[str]]:
    """The missing concepts, sorted and deduplicated, and the languages missing them."""
    concepts = sorted({c for _language, missing in gaps for c in missing})
    return concepts, [language for language, _missing in gaps]


def _declined_entry(after: Any) -> dict[str, Any]:
    """The note for a dimension left to the built-in detectors."""
    missing, languages = _concepts_and_languages(after)
    return {
        "dimension": "declarations",
        "missing_concepts": missing,
        "languages": languages,
        "measured_by": "built-in detectors",
        "reason": (
            "no analyzer supplied " + ", ".join(missing) + " for "
            + ", ".join(languages) + ", and a declaration rate built from "
            "a narrower criterion set is not comparable to the rubric's, "
            "which fails a declaration on any of the three"
        ),
    }


def _completed_entry(before: Any) -> dict[str, Any]:
    """The note for a dimension the analyzers drove and the built-ins completed."""
    filled, languages = _concepts_and_languages(before)
    return {
        "dimension": "declarations",
        "missing_concepts": filled,
        "languages": languages,
        "measured_by": "analyzers, completed by built-in detectors",
        "reason": (
            "no analyzer supplies " + ", ".join(filled) + " for "
            + ", ".join(languages) + ", so the built-in scanner supplied "
            + ("it" if len(filled) == 1 else "them")
            + " for those declarations and the analyzers supplied the rest; "
            "the criterion set is complete per declaration, which is what "
            "makes the rate comparable to the rubric's"
        ),
    }


@dataclass(frozen=True)
class ExternalPressures:
    """A second source's reading of the scorer's dimensions, both populations.

    Both, in one object, because the scorer keeps two populations and
    substituting one reading into both slots is a real distortion rather
    than a rounding error: it charges production code for the state of
    the test suite. That was the previous behaviour, and it was invisible
    at the call site — a single dict went in and got used twice. Pairing
    them makes supplying only one impossible to do by accident.
    """

    all_code: dict[str, float | None]
    production: dict[str, float | None]
    # The raw per-unit readings the pressures were reduced from, kept so
    # the scorer can price *disagreement between tools* into the range
    # (ADR 006 §4). The pressures alone cannot carry it: by the time two
    # readings have become one rate, their spread is gone.
    measurements: tuple[Measurement, ...] = ()

    def measured_anything(self) -> bool:
        return any(value is not None for value in self.all_code.values()) or any(
            value is not None for value in self.production.values()
        )


def _declaration_pressure(
    measurements: list[Measurement],
    thresholds: dict[str, Any],
    production_only: bool,
    built_in: dict[tuple[str, int], dict[str, float]] | None = None,
    root: str = "",
) -> dict[str, float | None]:
    """Weighted breach rate over the analyzers' declarations.

    ``built_in`` carries the scanner's own reading of each declaration,
    keyed by ``(path, start_line)``, and completes criteria the analyzers
    did not measure. Optional so a caller holding only measurements still
    works, but the difference is not small: without it the analyzer tier
    can drive this dimension for Python alone.
    """
    per_unit = _units_by_concept(measurements, production_only)

    if built_in:
        per_unit = complete_from_built_ins(
            per_unit, unit_locations(measurements, root), built_in)

    # The criterion set must be complete **for each language**, though an
    # individual unit need not carry all three. The built-in path fails a
    # declaration on lines or complexity or cognitive complexity; a
    # reading that only ever saw complexity cannot produce a rate
    # comparable to it, because every long-but-simple function passes by
    # not having been measured. That is a dimension composed from a
    # partial concept set, so it is `None` — unmeasured, falling back to
    # the built-in tier — rather than a confident number about nothing.
    #
    # **Per language, because the tools are per language (D137).** The
    # union across the whole repository was the original check, and it
    # let one file buy the criterion for code in another language
    # entirely: `complexipy` reads Python and nothing else, `pmd` reads
    # five languages that do not include C, and `lizard` never reports
    # cognitive complexity at all. So a C repository holding one
    # `setup.py` passed a check meant to guarantee its C declarations
    # could fail on all three, and had them scored on two. Reproduced at
    # 50 C declarations reading `None` alone and `0.2451` with one
    # trivial Python function added.
    #
    # The check and the population are **one computation**, deliberately.
    # This bridge has now been fixed five times, and the previous four
    # each moved a formula while leaving the eligibility question
    # somewhere else — a sample of one, a Python-only concept mixed with
    # a multi-language one, two formulas wearing one name, and counting
    # complexity against three criteria. `_scored_units` answers "which
    # declarations may be scored" and nothing else answers it, so a sixth
    # variant cannot arrive by scoping the check differently from the
    # population it gates.
    scored = _scored_units(per_unit, _unit_languages(measurements))
    if scored is None:
        return dict.fromkeys(ANALYZER_DIMENSIONS)
    return _mean_band_pressure(scored, thresholds)


def _mean_band_pressure(
    scored: dict[str, dict[str, float]], thresholds: dict[str, Any],
) -> dict[str, float | None]:
    """The mean of each eligible unit's worst band, or unmeasured if none has one.

    Banded, not counted (ADR 008, 3.2): each unit takes the worst band
    among its measured concepts — the same `unit_pressure` the built-in
    path stores — so complexity 16 and 45 stop being one failure each,
    and the two sources cannot drift onto two formulas again.
    """
    from ._bands import unit_pressure

    pressures = [
        value for value in (
            unit_pressure(values, thresholds) for values in scored.values()
        )
        if value is not None
    ]
    if not pressures:
        return dict.fromkeys(ANALYZER_DIMENSIONS)
    return {"declarations": sum(pressures) / len(pressures)}


def analyzer_pressures(
    measurements: list[Measurement],
    thresholds: dict[str, Any],
    built_in: dict[tuple[str, int], dict[str, float]] | None = None,
    root: str = "",
) -> dict[str, float | None]:
    """The scorer's own dimensions, computed from analyzer measurements.

    A **drop-in for** :func:`dimension_pressures`: same formula, same
    breach criteria, the same population — every declaration, test code
    included, because that is what `declarations_scanned` counts. The
    rubric's thresholds applied to the analyzers' numbers. That is ADR
    008's seam — a tool contributes measurements, the rubric decides what
    they mean.

    Getting this wrong is not a small error, and it was made three times.
    An earlier version returned a mean band pressure where the built-in
    path returns a weighted breach rate; the next counted only complexity
    where the built-in counts lines, complexity and cognitive complexity.
    Each produced a confident ratio that described my own bridge rather
    than the code being audited.

    ``None`` where nothing was measured — never zero.
    """
    return _declaration_pressure(
        measurements, thresholds, production_only=False, built_in=built_in, root=root)


def analyzer_production_pressures(
    measurements: list[Measurement],
    thresholds: dict[str, Any],
    built_in: dict[tuple[str, int], dict[str, float]] | None = None,
    root: str = "",
) -> dict[str, float | None]:
    """The same reading, over production code only.

    The drop-in for :func:`production_pressures`, which is what
    `analyzability` and `declaration_size` actually consume. Both
    populations are needed because the scorer keeps both: substituting an
    all-declarations reading into the production slot was a stated
    compromise from when this bridge could not tell the two apart, and it
    made the alternative rollup pessimistic on any repository whose tests
    are rougher than its production code.

    The gap is not small. On flask, 1,494 of 2,206 declarations the
    analyzers see are test code; the pressure moves 0.0049 → 0.0138.
    """
    return _declaration_pressure(
        measurements, thresholds, production_only=True, built_in=built_in, root=root)

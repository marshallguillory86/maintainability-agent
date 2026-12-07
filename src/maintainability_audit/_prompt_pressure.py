"""Where this repository sits against the calibration corpus, for the prompt.

Split from `_prompt_sections` when that module crossed this repository's
600-line warning a second time. This is the one prompt section that is a
rate rather than a list of findings, which is why it is withheld with the
score (D163) and why it moves as a unit.
"""
from __future__ import annotations

from typing import Any

from . import _evidence_view as view

DIMENSION_GUIDANCE = {
    "file_size": "files carrying too many responsibilities — split along a real boundary, never by line count",
    "declarations": "functions that are too long or too branchy to hold in your head at once",
    "duplication": "repeated blocks — consolidate only where the copies represent the same responsibility",
    "risk": "configured risk patterns that need a human decision, not a blanket rewrite",
    "gates": "hard policy gates that are failing outright",
}


def corpus_span(score: dict[str, Any]) -> str:
    """How much of what this scanner parses the corpus holds, counted (D168).

    Read off `score.reference`, the two lists the corpus note is built
    from. The prompt typed "eight of the ten parsed languages" while the
    note on the same report said thirteen of fourteen: a count written
    as prose goes stale the first time a language is added, and nothing
    fails when it does.
    """
    reference = score.get("reference") or {}
    held = len(reference.get("corpus_languages") or ())
    parsed = held + len(reference.get("unanchored_languages") or ())
    return f"{held} of the {parsed} parsed languages"


def prompt_pressure_section(score: dict[str, Any], present: Any = None) -> list[str]:
    """Tell the agent *what kind* of trouble this repo is in, and how much.

    A letter grade is not actionable. These figures are multiples of what
    a mature open-source codebase carries on the same measure, so ``3.1x``
    means "three times the duplication real code lives with" — which is a
    statement an agent can prioritize against. Dimensions at or below 1.0
    are deliberately left out: they are already normal, and listing them
    invites busywork.

    **Nothing here is printed when the overall estimate was withheld
    (D163).** A corpus multiple *is* a score — it is a rate compared
    against a calibrated median — so a run that refused to issue an
    overall on too little evidence cannot turn around and rank this
    repository's dimensions against that same corpus. P7 governs both.

    The demo tree is the case that made it visible: the report said
    `Not scored` and its own README said *"only the rates are
    withheld"*, while the file the README calls the work order opened
    with `declarations at 3.9x` and `Start with declarations`. The
    complete Markdown report on the same run printed no multiples. Only
    the advertised product file did.

    The work order itself is unaffected and still names every finding —
    a finding is an observation, not a rate, and withholding those would
    leave an undersized repository with nothing at all.
    """
    if not view.is_scored(score):
        # The grade blockers still render below: those say *why* no
        # number was issued, which is exactly what this reader needs.
        return [*view.unanchored_caveat(score, present), *_grade_blocker_lines(score)]
    # Unanchored languages are provisional here too, elevated or not.
    lines: list[str] = view.unanchored_caveat(score, present)
    lines.extend(_dimension_lines(score))
    lines.extend(_grade_blocker_lines(score))
    return lines


def _dimension_lines(score: dict[str, Any]) -> list[str]:
    """The elevated dimensions worst first, or the sentence that none is.

    Split out of `prompt_pressure_section` for this project's own
    function-length gate; the scored-or-not decision stays there, and
    this holds only what a scored run says about its dimensions.
    """
    dimensions = score.get("dimensions") or {}
    elevated = sorted(
        # `is not None` first: an unmeasured dimension is legitimate --
        # a class-only tree has no banded declaration pressure -- and a
        # comparison against None crashed the prompt for exactly that
        # repository.
        ((name, value) for name, value in dimensions.items()
         if value is not None and value > 1.0),
        key=lambda item: -item[1],
    )
    if elevated:
        return [
            "Where this repo is worse than typical real-world code",
            f"(1.0x = the median of a mature open-source corpus of "
            f"{corpus_span(score)}; elevated dimensions only):",
            "",
            *(f"- **{name}** at {value}x — {DIMENSION_GUIDANCE.get(name, '')}" for name, value in elevated),
            "",
            f"Start with `{elevated[0][0]}`. It is the dimension costing this repo the most.",
            "",
        ]
    if dimensions:
        return [
            "No dimension exceeds what a mature open-source codebase carries. "
            "Prefer leaving this repo alone over manufacturing work; fix only findings listed below.",
            "",
        ]
    return []


def _grade_blocker_lines(score: dict[str, Any]) -> list[str]:
    """Why the grade is capped — printed whether or not a number was issued.

    Split out so the withheld-score path above can render it too: the
    reasons a score was capped or refused are the one part of this
    section that is not itself a rate.
    """
    blockers = view.grade_blockers(score)
    if not blockers:
        return []
    return [*(f"- Grade capped: {blocker}" for blocker in blockers), ""]

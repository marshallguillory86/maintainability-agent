"""The brace machinery every C-family scanner shares.

Split out of ``_ranges.py`` in 1.1.0, when C arrived and made the shape
of the problem obvious: one module was holding both the language-neutral
rule and one language's patterns, so every new language either grew that
file or reached into it for private names.

The rule this module owns is the one the whole design rests on: **a
declaration's range is bounded by its own body, never by where the next
declaration starts.** ``_block_end`` walks brace depth over a
``_masking``-scrubbed copy of the source; ``_is_bare_signature`` tells a
definition from a bodyless one; ``indent_bounded_end`` bounds what braces
cannot resolve. A language this project fails to recognise therefore
costs one missed finding, never a cascade of false ones.

Nothing here knows any language. The scanners — ``_ranges_js``,
``_ranges_java``, ``_ranges_c`` — import from this module, and it imports
from none of them, so adding a language is additive: a new module beside
them, a row in ``declarations.SCANNERS``, and no edit here.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ._masking import mask_lines
from ._metrics_types import DeclRange

_NAME = r"[A-Za-z_$][\w$]*"

# A declaration whose body brace has not appeared within this many
# lines is treated as expression-bodied (one line) rather than being
# allowed to run on.
_MAX_HEADER_LINES = 12

_BRACKET_DEPTH = {"(": (0, 1), ")": (0, -1), "[": (1, 1), "]": (1, -1)}


def _mask_generics(text: str) -> str:
    """Blank balanced ``<...>`` so a type argument cannot be read as syntax.

    Shared by Java and C# (1.3.0), which write generics the same way.
    Moved here from ``_ranges_java`` when the second language needed it,
    rather than copied — one of the two would have grown a fix the
    other never got.

    `Foo<T extends Bar>` must not end at the first `>`, and
    `Map<String, List<Integer>> index()` must yield the name `index`
    rather than something from inside the brackets. Unbalanced `<` — a
    comparison — is left alone, so the failure direction is "generic not
    recognised", never "half a line erased".
    """
    out = list(text)
    stack: list[int] = []
    for index, char in enumerate(text):
        if char == "<":
            stack.append(index)
        elif char == ">" and stack:
            for position in range(stack.pop(), index + 1):
                out[position] = " "
    return "".join(out)


def _matching_paren(line: str, opening: int) -> int | None:
    depth = 0
    for index in range(opening, len(line)):
        if line[index] == "(":
            depth += 1
        elif line[index] == ")":
            depth -= 1
            if depth == 0:
                return index
    return None


def _open_depth(line: str) -> int:
    return sum(1 for char in line if char in "([{") - sum(1 for char in line if char in ")]}")


def _at_top_level(depth: list[int], opened: bool) -> bool:
    return not opened and depth == [0, 0, 0]


def _close_brace(text: str, index: int, depth: list[int], opened: bool) -> tuple[bool, bool]:
    """Apply a ``}``. Returns ``(opened, finished)``.

    Clamped at zero so an unmatched closer — a masking slip, or a range
    that somehow started mid-block — reads as "back at the top level"
    rather than pushing depth negative and never closing again.
    """
    depth[2] = max(0, depth[2] - 1)
    if not opened or depth[2] > 0:
        return opened, False
    if "{" not in text[index + 1 :]:
        return opened, True
    # What closed was a return-type object literal, not the body.
    depth[2] = 0
    return False, False


def _scan_line(text: str, depth: list[int], opened: bool) -> tuple[bool, bool]:
    """Advance brace/paren depth across one masked line.

    ``depth`` is ``[paren, bracket, brace]`` and is mutated in place.
    Returns ``(opened, finished)``.
    """
    for index, char in enumerate(text):
        step = _BRACKET_DEPTH.get(char)
        if step is not None:
            depth[step[0]] = max(0, depth[step[0]] + step[1])
        elif char == "{":
            opened = opened or (depth[0] == 0 and depth[1] == 0)
            depth[2] += 1
        elif char == "}":
            opened, finished = _close_brace(text, index, depth, opened)
            if finished:
                return opened, True
        elif char == ";" and _at_top_level(depth, opened):
            return opened, True
    return opened, False


def _block_end(masked: list[str], start: int) -> int | None:
    """Last line of the block opened at 1-based line ``start``.

    Returns ``start`` for an expression-bodied or signature-only
    declaration, and ``None`` when the body never closes so the caller
    can fall back to indentation.
    """
    depth = [0, 0, 0]
    opened = False
    for number in range(start, len(masked) + 1):
        opened, finished = _scan_line(masked[number - 1], depth, opened)
        if finished:
            return number
        if not opened and number - start >= _MAX_HEADER_LINES:
            return start
    return None


def _is_bare_signature(masked: list[str], start: int, end: int) -> bool:
    """A declaration that terminates without opening a body or an arrow
    value: `declare function f(): void;`, a TS overload signature, an
    abstract method. No body to measure, so counting one mints a member
    with no code behind it (audit of `63ab820`). A real function/method
    opens a block `{`; an expression member carries `=>`; neither, closed
    on `;`, is signature only. `f() {}` and `g = () => x;` still count.
    """
    depth = [0, 0, 0]
    opened = False
    for number in range(start, end + 1):
        text = masked[number - 1]
        if "=>" in text:
            return False
        opened, _finished = _scan_line(text, depth, opened)
        if opened:
            return False
    return True


def _indent_width(text: str) -> int:
    return len(text) - len(text.lstrip())


def indent_bounded_end(lines: list[str], start: int) -> int:
    """Last line of the block at 1-based ``start``, judged by indentation.

    Used wherever brace matching is unavailable or inconclusive. The
    block ends at the first later non-blank line that returns to the
    declaration's own indentation: that line itself when it opens with a
    closing bracket, otherwise the line before it.
    """
    base = _indent_width(lines[start - 1])
    for number in range(start + 1, len(lines) + 1):
        text = lines[number - 1]
        if not text.strip() or _indent_width(text) > base:
            continue
        return number if text.lstrip()[0] in "}])" else number - 1
    return len(lines)


# A recogniser answers one question about one masked line: is a
# declaration written here, and if so what is it called and what kind is
# it. `None` for the kind means "walk into this, but do not grade it" —
# a C++ namespace holds declarations and is not itself one.
Recogniser = Callable[[str], "tuple[str, str | None] | None"]
# Where the declaration starting at a 1-based line ends. Braces by
# default; Fortran supplies an `end`-keyword finder of its own.
EndFinder = Callable[[list[str], list[str], int], int] | None
# Blanks comments and string literals, preserving line length.
Masker = Callable[[list[str]], list[str]] | None


def _bounded_end(masked: list[str], lines: list[str], start: int) -> int:
    """Where the declaration at ``start`` ends.

    Its own braces when they resolve, indentation when they do not, and
    never before the line it started on. Held apart from the walk so the
    fallback is one statement there rather than three, and so the two
    ways a body can be bounded are named in one place.
    """
    end = _block_end(masked, start)
    if end is None:
        end = indent_bounded_end(lines, start)
    return max(end, start)


def scan_bounded(
    lines: list[str],
    recognise: Recogniser,
    *,
    descend: tuple[str, ...] = (),
    ignore: tuple[str, ...] = (),
    skip_preprocessor: bool = False,
    skip_bare: bool = True,
    find_end: EndFinder = None,
    mask: Masker = None,
) -> tuple[list[DeclRange], list[str]]:
    """Walk a masked source once, bounding each declaration by its body.

    Every brace-delimited language scans the same way and differs only in
    what it recognises, so the loop lives here and the patterns live in
    the language modules. Java and C each had their own copy of this
    before 1.2.0; C++ and C# would have made four, which is how a fix
    lands in three of them and the fourth keeps the bug.

    The rules the loop enforces, identically for every language, are
    documented field by field on `_ScanRules`.
    """
    rules = _ScanRules(recognise, descend, ignore, skip_preprocessor, skip_bare,
                       find_end or _bounded_end)
    masked = (mask or mask_lines)(lines)
    ranges: list[DeclRange] = []
    number = 1
    while number <= len(masked):
        number, found = _scan_step(masked, lines, number, rules)
        if found is not None:
            ranges.append(found)
    ranges.sort(key=lambda item: (item.start, item.end))
    return ranges, masked


@dataclass(frozen=True)
class _ScanRules:
    """The language-shaped choices `scan_bounded` was called with.

    Bundled so the per-line step can read them without a nine-argument
    signature.

    The rules `scan_bounded` enforces, identically for every language:

    - A body is bounded by its own braces (`_block_end`), and by
      indentation when braces cannot resolve it. Nothing runs to
      end-of-file.
    - A declaration whose body is stepped over cannot contribute
      declarations of its own, so no statement inside a function is ever
      offered to `recognise`. Kinds named in `descend` are walked into
      instead, because that is where members live.
    - `skip_bare` drops a signature with no body — a C prototype, a C++
      pure virtual. Java leaves it off: an abstract method is a real
      declaration there.
    - `skip_preprocessor` drops `#`-led lines whole, so a function-shaped
      macro is never measured as a function.
    - Kinds named in `ignore` are stepped over and never recorded. A
      Fortran `interface` block is the case: it holds signatures with no
      bodies, and walking into one would mint a declaration for every
      procedure the module merely *describes*.
    - `find_end` decides where a body ends, and is the only part of this
      walk that is language-shaped. It defaults to braces. Fortran passes
      its own (1.4.0), because a `subroutine` ends at `end subroutine`
      and there is not a brace in the language — the *rule* that a range
      never runs past its own body is what is shared, not the mechanism
      that enforces it.
    - `mask` blanks comments and string literals before anything is
      read. It defaults to the C-family masker; Fortran passes its
      own, because `!` starts a comment there and is negation here.
      The masked copy is returned and is what complexity is scored
      over, so a language masked wrongly is a language *measured*
      wrongly, not merely parsed wrongly.
    """

    recognise: Recogniser
    descend: tuple[str, ...]
    ignore: tuple[str, ...]
    skip_preprocessor: bool
    skip_bare: bool
    resolve_end: Callable[[list[str], list[str], int], int]


def _recognised(text: str, rules: _ScanRules) -> tuple[str, str | None] | None:
    """What `rules.recognise` finds on a masked line, unless it is a directive."""
    if rules.skip_preprocessor and text.lstrip().startswith("#"):
        return None
    return rules.recognise(text)


def _scan_step(
    masked: list[str], lines: list[str], number: int, rules: _ScanRules
) -> tuple[int, DeclRange | None]:
    """One step of the walk: the next line to read, and any range found here.

    A recognised declaration either is walked into (a container, or a
    kind named in `descend`) or has its whole body stepped over, which is
    what keeps statements inside a function from ever being offered to
    the recogniser.
    """
    found = _recognised(masked[number - 1], rules)
    if found is None:
        return number + 1, None
    name, kind = found
    end = rules.resolve_end(masked, lines, number)
    # A shape with no body is not a definition, and a kind in `ignore` is
    # described rather than defined: neither has anything to grade.
    if (rules.skip_bare and _is_bare_signature(masked, number, end)) or kind in rules.ignore:
        return end + 1, None
    walk_in = kind is None or kind in rules.descend
    recorded = DeclRange(number, end, name, kind) if kind is not None else None
    return (number + 1 if walk_in else end + 1), recorded


def qualify_members(
    ranges: list[DeclRange], spans: list[tuple[int, int, str]]
) -> list[DeclRange]:
    """Name each method for the innermost container that holds it.

    PHP qualifies a method with its class, Rust with the type its `impl`
    names, and both had written the same twenty-four lines to do it —
    reported cross-file at 0.949 similarity by this repository's own
    audit. What differs between them is *which spans* to qualify
    against, which is the argument; the rule for choosing among them is
    identical, so it lives once.

    Consolidated on the condition this project sets for merging
    duplication: the same business meaning, not merely the same shape.
    Both answer "which container does this declaration belong to", and
    both answer it the same way — innermost wins, so a method inside a
    class nested in another class, or an `impl` nested in a `mod`, is
    named for the thing it is actually a member of rather than the
    outermost thing enclosing it.

    A span with no name is not a container a work order can name, so it
    is skipped. Rust needs that for an anonymous `impl`; PHP's class
    spans always carry a name, so the guard costs it nothing and states
    the rule for whichever language arrives next.
    """
    if not spans:
        return ranges
    qualified: list[DeclRange] = []
    for entry in ranges:
        holders = [
            span for span in spans
            if span[0] < entry.start and entry.end <= span[1] and span[2]
        ]
        if entry.kind == "function" and holders:
            innermost = max(holders, key=lambda span: span[0])
            qualified.append(
                DeclRange(entry.start, entry.end, f"{innermost[2]}::{entry.name}",
                          entry.kind, entry.cognitive)
            )
        else:
            qualified.append(entry)
    return qualified

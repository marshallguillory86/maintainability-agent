"""Characterize scanner outputs before the planned bounded refactor.

These tests use exact literals because the current line masking and range
boundaries are the behavior that the refactor must preserve.

Covers existing behaviour: a characterization pins what the code already
does, so every test here passes at the base by design.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from xml.etree.ElementTree import Element, SubElement

from maintainability_audit._jvm_adapters import SpotBugsAdapter
from maintainability_audit._masking import _blank_fstring_literals, mask_lines
from maintainability_audit._metrics_types import DeclRange, Finding
from maintainability_audit._ranges_core import scan_bounded
from maintainability_audit._ranges_fortran import (
    fixed_form_declaration_ranges,
    fortran_declaration_ranges,
)
from maintainability_audit._ranges_js import js_declaration_ranges
from maintainability_audit._tool_adapters import adapter_for
from maintainability_audit.duplication import duplicate_blocks


def _blank_fstring(text: str, rows: list[str], start: tuple[int, int] = (1, 0)) -> list[str]:
    """Run the private helper directly so Python 3.12 tokenization is irrelevant."""
    mutable = [list(row) for row in rows]
    token = SimpleNamespace(
        start=start,
        end=(start[0] + text.count("\n"), 0),
        string=text,
    )
    _blank_fstring_literals(mutable, token)
    return ["".join(row) for row in mutable]


def test_blank_fstring_literals_keeps_only_nested_expression_text() -> None:
    """Prose is blanked while expression text remains available to scoring."""
    assert _blank_fstring('f"hello {name}!"', ['f"hello {name}!"']) == [
        "         name   "
    ]
    assert _blank_fstring('f"{{x}} {a:{b}} stray }"', ['f"{{x}} {a:{b}} stray }"']) == [
        "         a: b   stray  \""
    ]


def test_blank_fstring_literals_resets_column_after_newline() -> None:
    """A multiline token blanks each line from its own column zero."""
    assert _blank_fstring(
        'f"""one {x}\ntwo {y}"""',
        ['f"""one {x}\n', 'two {y}"""'],
    ) == ["         x \n", "     y    "]


def test_blank_fstring_literals_ignores_out_of_range_positions() -> None:
    """A token outside the supplied rows or columns does not raise."""
    assert _blank_fstring("f'late prose'", ["short"], start=(3, 99)) == ["short"]
    assert _blank_fstring("f'prose'", ["short"], start=(1, 99)) == ["short"]


def test_mask_lines_preserves_current_comment_and_quote_masking() -> None:
    """Comments, strings, and multiline templates retain source width."""
    assert mask_lines(["// comment", "a /* x */ b", "a /* open", "still */ b"]) == [
        "          ",
        "a         b",
        "a        ",
        "         b",
    ]
    assert mask_lines(['"//" \'/*\' x', '"a\\\"b" x']) == [
        "          x",
        "       x",
    ]
    assert mask_lines(["'unterminated if (x)", '"unterminated if (x)']) == [
        "                    ",
        "                    ",
    ]
    assert mask_lines(["`one", "two` + x"]) == ["    ", "     + x"]


def test_mask_lines_uses_current_regex_literal_heuristic() -> None:
    """Regexes are blanked in value positions but division remains visible."""
    assert mask_lines(
        [
            "x = /a?b[c/d]/gi;",
            "return /x/;",
            "if (x) /x/;",
            "f(x) / 2;",
            "foo / 2;",
            'x = /x/; "str" // c',
        ]
    ) == [
        "x =             ;",
        "return    ;",
        "if (x)    ;",
        "f(x) / 2;",
        "foo / 2;",
        "x =    ;           ",
    ]


def _toy_recogniser(text: str) -> tuple[str, str] | None:
    """Recognize the small declaration vocabulary used by core probes."""
    words = text.strip().split()
    if len(words) < 2 or words[0] not in {"class", "function", "interface"}:
        return None
    return words[1].rstrip("{;"), words[0]


def test_scan_bounded_applies_preprocessor_ignore_descend_and_bare_rules() -> None:
    """The shared walker applies each policy to the toy recognizer."""
    nested = ["class Container {", "function member {", "}", "}"]
    assert scan_bounded(nested, _toy_recogniser, descend=("class",))[0] == [
        DeclRange(1, 4, "Container", "class"),
        DeclRange(2, 3, "member", "function"),
    ]
    assert scan_bounded(nested, _toy_recogniser)[0] == [
        DeclRange(1, 4, "Container", "class")
    ]
    lines = [
        "# function macro {",
        "class Outer {",
        "function inner {",
        "}",
        "interface Contract {",
        "function signature;",
        "}",
        "function bare;",
        "function real {",
        "}",
    ]
    assert scan_bounded(lines, _toy_recogniser, skip_preprocessor=True)[0] == [
        DeclRange(2, 2, "Outer", "class"),
        DeclRange(3, 4, "inner", "function"),
        DeclRange(5, 7, "Contract", "interface"),
        DeclRange(9, 10, "real", "function"),
    ]
    assert scan_bounded(lines, _toy_recogniser, ignore=("interface",))[0] == [
            DeclRange(2, 2, "Outer", "class"),
        DeclRange(3, 4, "inner", "function"),
        DeclRange(9, 10, "real", "function"),
    ]
    assert scan_bounded(lines, _toy_recogniser, skip_bare=False)[0][-2:] == [
        DeclRange(8, 8, "bare", "function"),
        DeclRange(9, 10, "real", "function"),
    ]


def test_scan_bounded_uses_custom_end_and_mask_and_sorts_ranges() -> None:
    """Custom language hooks bound declarations and the final list is sorted."""
    lines = ["function z comment", "function a", "END", "function later", "END"]

    def mask(rows: list[str]) -> list[str]:
        return [row.replace("comment", "      ") for row in rows]

    def find_end(masked: list[str], original: list[str], start: int) -> int:
        del original
        for number in range(start, len(masked) + 1):
            if masked[number - 1].strip() == "END":
                return number
        return len(masked)

    assert scan_bounded(
        lines,
        _toy_recogniser,
        find_end=find_end,
        mask=mask,
        skip_bare=False,
    )[0] == [
        DeclRange(1, 3, "z", "function"),
        DeclRange(4, 5, "later", "function"),
    ]


def test_scan_bounded_falls_back_to_indentation_for_unclosed_body() -> None:
    """An unclosed body ends at the next less-indented source line."""
    lines = ["function outer {", "  inside = 1", "next = 2"]
    assert scan_bounded(lines, _toy_recogniser)[0] == [
        DeclRange(1, 2, "outer", "function")
    ]


def test_fortran_ranges_handle_labels_nested_blocks_and_end_spellings() -> None:
    """Fortran units stay bounded across labelled and structured blocks."""
    assert fortran_declaration_ranges(
        [
            "subroutine loops",
            "  do 20 i=1,2",
            "  do 20 j=1,2",
            "20 continue",
            "end subroutine loops",
        ]
    )[0] == [DeclRange(1, 5, "loops", "function")]
    assert fortran_declaration_ranges(
        [
            "subroutine nested",
            "  if (x) then",
            "    do i=1,2",
            "    end do",
            "  end if",
            "end",
        ]
    )[0] == [DeclRange(1, 6, "nested", "function")]
    assert fortran_declaration_ranges(
        ["subroutine open", "  value = 1", "  function later"]
    )[0] == [DeclRange(1, 3, "open", "function")]
    assert fortran_declaration_ranges(["10 continue"])[0] == []


def test_fixed_form_fortran_ranges_keep_labels_out_of_statements() -> None:
    """Fixed-form columns still recognize a unit and its explicit end."""
    assert fixed_form_declaration_ranges(
        [
            "      SUBROUTINE OUTER",
            "      IF (X) THEN",
            "      END IF",
            "      END",
        ]
    )[0] == [DeclRange(1, 4, "OUTER", "function")]


def test_js_ranges_skip_type_shapes_and_bare_signatures() -> None:
    """Type members and overload signatures do not become declarations."""
    assert js_declaration_ranges(
        [
            "interface Api {",
            "  save: (x: X) => void;",
            "}",
            "type Hooks = {",
            "  load: (x: X) => void;",
            "};",
            "function after() {",
            "  return 1;",
            "}",
        ]
    )[0] == [DeclRange(7, 9, "after", "function")]
    assert js_declaration_ranges(
        ["class X {", "  handler: (x: Event) => void;", "}"]
    )[0] == [DeclRange(1, 3, "X", "class")]
    assert js_declaration_ranges(
        ["const o = {", '  "on-error": (x) => { return x; },', "};"]
    )[0] == [DeclRange(2, 2, "on-error", "function")]
    assert js_declaration_ranges(
        ["function overload(x: X): void;", "function real() {", "}"]
    )[0] == [DeclRange(2, 3, "real", "function")]


def test_js_ranges_use_indentation_for_unclosed_bodies_and_find_methods() -> None:
    """An unclosed function is bounded safely and class methods are listed."""
    assert js_declaration_ranges(
        ["function outer() {", "  if (x) {", "    y();", "next();"]
    )[0] == [DeclRange(1, 3, "outer", "function")]
    assert js_declaration_ranges(
        ["class X {", "  one() { return 1; }", "  two() { return 2; }", "}"]
    )[0] == [
        DeclRange(1, 4, "X", "class"),
        DeclRange(2, 2, "one", "function"),
        DeclRange(3, 3, "two", "function"),
    ]


def _spotbugs_finding(
    attributes: dict[str, str] | None = None,
    children: list[tuple[str, dict[str, str], str | None]] | None = None,
) -> Finding:
    """Build one BugInstance fixture without depending on XML parsing."""
    instance = Element("BugInstance", attributes or {})
    for tag, child_attributes, text in children or []:
        child = SubElement(instance, tag, child_attributes)
        child.text = text
    adapter = adapter_for("spotbugs")
    assert isinstance(adapter, SpotBugsAdapter)
    return adapter._finding_of(instance)


def test_spotbugs_finding_uses_nested_source_and_message_fallbacks() -> None:
    """SpotBugs chooses the first located source and its documented fallback order."""
    assert _spotbugs_finding(
        {"type": "TYPE", "category": "CAT"},
        [
            ("Class", {}, None),
            ("SourceLine", {"start": "bad"}, None),
            ("SourceLine", {"sourcepath": "later.java", "start": "12"}, None),
            ("ShortMessage", {}, "  short message  "),
        ],
    ) == Finding("style", "later.java", 12, "short message", "spotbugs", "TYPE")
    assert _spotbugs_finding({"type": "TYPE", "category": "CAT"}) == Finding(
        "style", "", None, "TYPE", "spotbugs", "TYPE"
    )
    assert _spotbugs_finding({"category": "CAT"}) == Finding(
        "style", "", None, "CAT", "spotbugs", None
    )
    assert _spotbugs_finding() == Finding("style", "", None, "", "spotbugs", None)
    assert _spotbugs_finding(
        {"type": "TYPE", "category": "CAT"}, [("ShortMessage", {}, "   ")]
    ) == Finding("style", "", None, "TYPE", "spotbugs", "TYPE")


def test_duplicate_blocks_preserve_source_lines_and_skip_trivial_blocks(tmp_path: Path) -> None:
    """Duplicate groups report useful repeated code and ignore low-information blocks."""
    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    first.write_text("# comment\nalpha = 1\nbeta = 2\ngamma = 3\n", encoding="utf-8")
    second.write_text("# comment\nalpha = 1\nbeta = 2\ngamma = 3\n", encoding="utf-8")
    assert duplicate_blocks(tmp_path, [first, second], 3) == [
        {
            "locations": ["a.py:2", "b.py:2"],
            "count": 2,
            "lines": 3,
            "sample": ["alpha = 1", "beta = 2", "gamma = 3"],
        }
    ]
    first.write_text("x = 1\nx = 1\nx = 1\n", encoding="utf-8")
    second.write_text("x = 1\nx = 1\nx = 1\n", encoding="utf-8")
    assert duplicate_blocks(tmp_path, [first, second], 3) == []
    first.write_text("foo\nbar\nbaz\n", encoding="utf-8")
    second.write_text("foo\nbar\nbaz\n", encoding="utf-8")
    assert duplicate_blocks(tmp_path, [first, second], 3) == []


def test_duplicate_blocks_requires_two_locations(tmp_path: Path) -> None:
    """A matching block appearing in only one file is not a duplicate."""
    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    first.write_text("alpha = 1\nbeta = 2\ngamma = 3\n", encoding="utf-8")
    second.write_text("alpha = 1\nbeta = 2\nother = 4\n", encoding="utf-8")
    assert duplicate_blocks(tmp_path, [first, second], 3) == []

"""Covers existing behaviour: a characterization pins what the code already
does before a refactor, so every test here passes at the base by design.

`mask_php_lines` blanks everything outside `<?php … ?>` (and `<?`, `<?=`),
then hands the result to `mask_lines`. These literals were captured from
the unchanged code and must survive the refactor byte for byte.
"""

from __future__ import annotations

import pytest

from maintainability_audit._masking import mask_php_lines

CASES = {
    "no_tag": (["<p>{ a }</p>", "x { y }"], ["            ", "       "]),
    "open_close_same_line": (
        ["<div>{</div><?php function f() { return 1; } ?><b>}</b>"],
        ["                  function f() { return 1; }           "],
    ),
    "multiline": (
        ["<html>{", "<?php", "function f() {", '  $a = "}"; // }', "}", "?>", "<p>}</p>"],
        ["       ", "     ", "function f() {", "  $a =    ;     ", "}", "  ", "        "],
    ),
    "short_echo": (["<a>{</a><?= $x ?>{"], ["            $x    "]),
    "bare_open": (["<? if ($a) { ?>{<? } ?>"], ["   if ($a) {       }   "]),
    "empty": ([], []),
    "empty_lines": (["", "<?php", "", ""], ["", "     ", "", ""]),
    "php_word_boundary": (["<?phpx { }"], ["  phpx { }"]),
    "two_blocks": (
        ["<?php $a=1; ?> mid { <?php $b={}; ?> end }"],
        ["      $a=1;                $b={};         "],
    ),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_mask_php_lines_output_is_pinned(name: str) -> None:
    source, expected = CASES[name]
    assert mask_php_lines(source) == expected


@pytest.mark.parametrize("name", sorted(CASES))
def test_mask_php_lines_preserves_line_count_and_lengths(name: str) -> None:
    source, _expected = CASES[name]
    masked = mask_php_lines(source)
    assert [len(line) for line in masked] == [len(line) for line in source]

"""JavaScript and TypeScript source into tokens, for the expectation reader (Decision 19).

Comments are dropped; strings, regular expressions and template literals are
kept whole, each as one token, so a bracket or a keyword inside one is never
read as code. A literal that never closes ends at its line (a string, a
regular expression) or at the end of the file (a template, a block comment),
as JavaScript's own reading of it would fail there. Every step consumes at
least one character, so tokenizing is linear in the text.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

#: The assertion forms read and the JavaScript words the reader needs, kept as data.
VOCABULARY_PATH = Path(__file__).resolve().parent / "_assets" / "javascript-assertions.json"
VOCABULARY = json.loads(VOCABULARY_PATH.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Tok:
    kind: str  # name, num, text (a string or regex literal), tpl, punct
    value: str
    line: int


_SPACE = re.compile(r"[ \t\r\f\v\ufeff\u00a0]+")
_NAME = re.compile(r"[A-Za-z_$][\w$]*")
_NUMBER = re.compile(r"(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d+)?\w*")
_PUNCT = re.compile(r">>>=|\.\.\.|===|!==|\*\*=|>>>|<<=|>>=|&&=|\|\|=|\?\?=|=>|==|!=|<=|>=|&&|\|\||\?\?"
                    r"|\?\.(?!\d)|\+\+|--|[-+*/%&|^]=|\*\*|<<|>>|[{}()\[\];,<>+\-*/%&|^!~?:=.@#]")
#: Words after which a slash starts a regular expression, not a division.
_BEFORE_EXPRESSION = frozenset(VOCABULARY["before_expression"])
CLOSERS = frozenset({")", "]", "}"})


class _Lexer:
    """Source text into tokens, with comments dropped and literals kept whole."""

    def __init__(self, text: str) -> None:
        self.text, self.pos, self.line = text, 0, 1
        self.tokens: list[Tok] = []

    def run(self) -> list[Tok]:
        while self.pos < len(self.text):
            self._step()
        return self.tokens

    def _step(self) -> None:
        text, pos = self.text, self.pos
        char = text[pos]
        space = _SPACE.match(text, pos)
        if char == "\n":
            self.line, self.pos = self.line + 1, pos + 1
        elif space:
            self.pos = space.end()
        elif text.startswith("//", pos):
            end = text.find("\n", pos)
            self.pos = len(text) if end < 0 else end
        elif text.startswith("/*", pos):
            end = text.find("*/", pos + 2)
            self._emit(None, len(text) if end < 0 else end + 2)
        elif char in "'\"":
            self._emit("text", _string_end(text, pos))
        elif char == "`":
            self._emit("tpl", _template_end(text, pos))
        elif char == "/" and self._regex_allowed():
            self._emit("text", _regex_end(text, pos))
        else:
            self._word()

    def _emit(self, kind: str | None, end: int) -> None:
        if kind:
            self.tokens.append(Tok(kind, self.text[self.pos:end], self.line))
        self.line += self.text.count("\n", self.pos, end)
        self.pos = end

    def _regex_allowed(self) -> bool:
        if not self.tokens:
            return True
        last = self.tokens[-1]
        if last.kind == "name":
            return last.value in _BEFORE_EXPRESSION
        return last.kind == "punct" and last.value not in CLOSERS

    def _word(self) -> None:
        for kind, pattern in (("num", _NUMBER), ("name", _NAME), ("punct", _PUNCT)):
            match = pattern.match(self.text, self.pos)
            if match and match.end() > self.pos:
                self._emit(kind, match.end())
                return
        self.pos += 1


def _string_end(text: str, pos: int) -> int:
    """End of a quoted string; an unterminated one ends at its line, as JavaScript's does."""
    quote, index = text[pos], pos + 1
    while index < len(text) and text[index] not in (quote, "\n"):
        index += 2 if text[index] == "\\" else 1
    return min(index + 1, len(text)) if index < len(text) and text[index] == quote else index


def _template_end(text: str, pos: int) -> int:
    """End of a template literal, past any `${...}` substitutions inside it."""
    return _template_parts(text, pos)[0]


def _template_parts(text: str, pos: int) -> tuple[int, list[tuple[int, int]]]:
    """A template literal's end, and the span of the code in each `${...}` substitution."""
    index, substitutions = pos + 1, []
    while index < len(text):
        char = text[index]
        if char == "`":
            return index + 1, substitutions
        if text.startswith("${", index):
            end = _substitution_end(text, index + 2)
            substitutions.append((index + 2, end))
            index = end + 1
            continue
        index += 2 if char == "\\" else 1
    return len(text), substitutions


def _substitution_end(text: str, index: int) -> int:
    """Where the `}` closing a substitution sits, past the braces, strings and templates inside it."""
    depth = 0
    while index < len(text):
        char = text[index]
        if char == "}" and depth == 0:
            return index
        depth += {"{": 1, "}": -1}.get(char, 0)
        index = _QUOTED_END[char](text, index) if char in _QUOTED_END else index + 1
    return len(text)


_QUOTED_END = {"'": _string_end, '"': _string_end, "`": _template_end}


def _regex_end(text: str, pos: int) -> int:
    """End of a regular-expression literal with its flags.

    One that never closes runs to the end of its line, read as one opaque
    literal: rescanning from each later slash would cost the square of the
    line, and what follows an unclosed slash is not code anyway.
    """
    line_end = text.find("\n", pos)
    line_end = len(text) if line_end < 0 else line_end
    index, in_class = pos + 1, False
    while index < line_end:
        char = text[index]
        if char == "/" and not in_class:
            flags = _NAME.match(text, index + 1)
            return flags.end() if flags else index + 1
        in_class = (in_class or char == "[") and char != "]"
        index += 2 if char == "\\" else 1
    return line_end


def bracket_pairs(tokens: list[Tok]) -> dict[int, int]:
    """Each opening bracket's index mapped to its closer's, and each closer's back to its opener."""
    pairs: dict[int, int] = {}
    stack: list[int] = []
    closer_of = {"(": ")", "[": "]", "{": "}"}
    for index, tok in enumerate(tokens):
        if tok.kind != "punct":
            continue
        if tok.value in closer_of:
            stack.append(index)
        elif tok.value in CLOSERS and stack and closer_of[tokens[stack[-1]].value] == tok.value:
            opener = stack.pop()
            pairs[opener], pairs[index] = index, opener
    return pairs


def tokenize(text: str) -> list[Tok]:
    """The tokens of a JavaScript or TypeScript source text."""
    return _Lexer(text).run()


def template_substitutions(template: str) -> list[str]:
    """The code inside each `${...}` of one template literal token."""
    return [template[start:end] for start, end in _template_parts(template, 0)[1]]

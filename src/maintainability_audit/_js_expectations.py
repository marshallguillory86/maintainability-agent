"""JavaScript and TypeScript tests read for computed expectations (Decision 19).

The Python rule in `_test_honesty` decides what is computed and what is
stated; this module only reads a JavaScript or TypeScript test file into the
three things that rule needs for each function: its equality assertions as
(actual, expected, line), its local names and the expression each was last
assigned, and how often each name is read. Expressions are translated into
Python `ast` nodes (a call into `ast.Call`, `a * b` into `ast.BinOp`, a string
or template literal into text) so the one rule judges both languages.

The forms read are Jest and Vitest `expect(a).toBe / toEqual /
toStrictEqual(b)`, chai `expect(a).to.equal / to.deep.equal / to.eql(b)` and
node or chai `assert.equal / strictEqual / deepEqual / deepStrictEqual(a, b)`.

The reading is a conservative tokenizer and expression parser, not a
JavaScript grammar, and it misses rather than guesses: an assertion it cannot
parse is not reported. Known misses: negated and asynchronous matchers
(`.not.toBe`, `.resolves.toBe`), other assertion libraries (`should`, AVA's
`t.is`, tap), assertions outside any function, function bodies it does not
recognise (a method with a TypeScript return type), arrow functions, function
expressions and object methods as values, and JSX text that holds a quote,
which can unbalance what follows. A regular expression and division are told
apart by the token before the slash, as JavaScript itself does.
"""
from __future__ import annotations

import ast
import json
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

JS_SUFFIXES = frozenset({".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"})
#: The assertion forms read and the JavaScript words the reader needs, kept as data.
VOCABULARY_PATH = Path(__file__).resolve().parent / "_assets" / "javascript-assertions.json"
_VOCABULARY = json.loads(VOCABULARY_PATH.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class _Tok:
    kind: str  # name, num, text (a string or regex literal), tpl, punct
    value: str
    line: int


_SPACE = re.compile(r"[ \t\r\f\v\ufeff\u00a0]+")
_NAME = re.compile(r"[A-Za-z_$][\w$]*")
_NUMBER = re.compile(r"(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d+)?\w*")
_PUNCT = re.compile(r">>>=|\.\.\.|===|!==|\*\*=|>>>|<<=|>>=|&&=|\|\|=|\?\?=|=>|==|!=|<=|>=|&&|\|\||\?\?"
                    r"|\?\.(?!\d)|\+\+|--|[-+*/%&|^]=|\*\*|<<|>>|[{}()\[\];,<>+\-*/%&|^!~?:=.@#]")
#: Words after which a slash starts a regular expression, not a division.
_BEFORE_EXPRESSION = frozenset(_VOCABULARY["before_expression"])
_CLOSERS = frozenset({")", "]", "}"})


class _Lexer:
    """Source text into tokens, with comments dropped and literals kept whole."""

    def __init__(self, text: str) -> None:
        self.text, self.pos, self.line = text, 0, 1
        self.tokens: list[_Tok] = []

    def run(self) -> list[_Tok]:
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
            self.tokens.append(_Tok(kind, self.text[self.pos:end], self.line))
        self.line += self.text.count("\n", self.pos, end)
        self.pos = end

    def _regex_allowed(self) -> bool:
        if not self.tokens:
            return True
        last = self.tokens[-1]
        if last.kind == "name":
            return last.value in _BEFORE_EXPRESSION
        return last.kind == "punct" and last.value not in _CLOSERS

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
    index, in_class = pos + 1, False
    while index < len(text) and text[index] != "\n":
        char = text[index]
        if char == "\\":
            index += 1 if text.startswith("\n", index + 1) else 2
            continue
        if char == "/" and not in_class:
            flags = _NAME.match(text, index + 1)
            return flags.end() if flags else index + 1
        in_class = (in_class or char == "[") and char != "]"
        index += 1
    return min(index, len(text))


def _pairs(tokens: list[_Tok]) -> dict[int, int]:
    """Each opening bracket's index mapped to its closer's, and each closer's back to its opener."""
    pairs: dict[int, int] = {}
    stack: list[int] = []
    closer_of = {"(": ")", "[": "]", "{": "}"}
    for index, tok in enumerate(tokens):
        if tok.kind != "punct":
            continue
        if tok.value in closer_of:
            stack.append(index)
        elif tok.value in _CLOSERS and stack and closer_of[tokens[stack[-1]].value] == tok.value:
            opener = stack.pop()
            pairs[opener], pairs[index] = index, opener
    return pairs


class _Unreadable(Exception):
    """An expression this reader does not translate; the assertion is not reported."""


_ARITHMETIC = {"+": ast.Add, "-": ast.Sub, "*": ast.Mult, "/": ast.Div, "%": ast.Mod, "**": ast.Pow,
               "|": ast.BitOr, "^": ast.BitXor, "&": ast.BitAnd, "<<": ast.LShift, ">>": ast.RShift,
               ">>>": ast.RShift}
_PRECEDENCE = {"??": 1, "||": 2, "&&": 3, "|": 4, "^": 5, "&": 6, "==": 7, "!=": 7, "===": 7, "!==": 7,
               "<": 8, ">": 8, "<=": 8, ">=": 8, "instanceof": 8, "in": 8, "<<": 9, ">>": 9, ">>>": 9,
               "+": 10, "-": 10, "*": 11, "/": 11, "%": 11, "**": 12}
_UNARY = {"-": ast.USub, "+": ast.UAdd, "!": ast.Not, "~": ast.Invert, "typeof": ast.Not,
          "void": ast.Not, "delete": ast.Not}
_CONSTANTS: dict[str, Any] = {"true": True, "false": False, "null": None, "undefined": None,
                              "NaN": 0.0, "Infinity": 0.0}
_STATEMENT_WORDS = frozenset(_VOCABULARY["statement_words"])
_TEXT_KINDS = frozenset({"text", "tpl"})


def _binary(op: str, left: ast.expr, right: ast.expr) -> ast.expr:
    if op in _ARITHMETIC:
        return ast.BinOp(left=left, op=_ARITHMETIC[op](), right=right)
    if op in ("??", "||", "&&"):
        return ast.BoolOp(op=ast.And(), values=[left, right])
    return ast.Compare(left=left, ops=[ast.Eq()], comparators=[right])


class _Parser:
    """One JavaScript expression from a token position, as a Python `ast` expression."""

    def __init__(self, tokens: list[_Tok], pairs: dict[int, int], pos: int) -> None:
        self.tokens, self.pairs, self.pos = tokens, pairs, pos

    def peek(self, offset: int = 0) -> _Tok | None:
        index = self.pos + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def at(self, value: str) -> bool:
        tok = self.peek()
        return tok is not None and tok.kind in ("punct", "name") and tok.value == value

    def take(self) -> _Tok:
        tok = self.peek()
        if tok is None:
            raise _Unreadable
        self.pos += 1
        return tok

    def expect(self, value: str) -> None:
        if not self.at(value):
            raise _Unreadable
        self.pos += 1

    def expression(self) -> ast.expr:
        test = self.binary(0)
        if not self.at("?"):
            return test
        self.pos += 1
        body = self.expression()
        self.expect(":")
        return ast.IfExp(test=test, body=body, orelse=self.expression())

    def binary(self, floor: int) -> ast.expr:
        left = self.unary()
        while True:
            tok = self.peek()
            if tok is not None and tok.kind == "name" and tok.value in ("as", "satisfies"):
                self.pos += 1
                self.skip_type()
                continue
            precedence = _PRECEDENCE.get(tok.value, 0) if tok and tok.kind in ("punct", "name") else 0
            if precedence <= floor:
                return left
            self.pos += 1
            right = self.binary(precedence - 1 if tok.value == "**" else precedence)
            left = _binary(tok.value, left, right)

    def unary(self) -> ast.expr:
        tok = self.take()
        if tok.value in ("++", "--") and tok.kind == "punct":
            return self.unary()
        if tok.value == "await" and tok.kind == "name":
            return ast.Await(value=self.unary())
        if tok.value in _UNARY and tok.kind in ("punct", "name"):
            return ast.UnaryOp(op=_UNARY[tok.value](), operand=self.unary())
        self.pos -= 1
        return self.postfix(self.primary())

    def primary(self) -> ast.expr:
        tok = self.take()
        if tok.kind == "num":
            return ast.Constant(value=0)
        if tok.kind in _TEXT_KINDS:
            return ast.Constant(value="")
        if tok.kind == "name":
            return self.name(tok)
        handlers = {"(": self.group, "[": self.array, "{": self.object}
        if tok.value not in handlers:
            raise _Unreadable
        return handlers[tok.value]()

    def name(self, tok: _Tok) -> ast.expr:
        if self.at("=>") or tok.value in _STATEMENT_WORDS:
            raise _Unreadable
        if tok.value in _CONSTANTS:
            return ast.Constant(value=_CONSTANTS[tok.value])
        if tok.value != "new":
            return ast.Name(id=tok.value, ctx=ast.Load())
        made = self.postfix(self.primary())
        return made if isinstance(made, ast.Call) else ast.Call(func=made, args=[], keywords=[])

    def group(self) -> ast.expr:
        closer = self.pairs.get(self.pos - 1)
        if closer is None or (closer + 1 < len(self.tokens) and self.tokens[closer + 1].value == "=>"):
            raise _Unreadable
        inner = self.expression()
        self.expect(")")
        return inner

    def array(self) -> ast.expr:
        elements: list[ast.expr] = []
        while not self.at("]"):
            if self.at(","):
                self.pos += 1
                continue
            elements.append(self.element())
            if not self.at("]"):
                self.expect(",")
        self.pos += 1
        return ast.List(elts=elements, ctx=ast.Load())

    def element(self) -> ast.expr:
        if self.at("..."):
            self.pos += 1
            return ast.Starred(value=self.expression(), ctx=ast.Load())
        return self.expression()

    def object(self) -> ast.expr:
        keys: list[ast.expr | None] = []
        values: list[ast.expr] = []
        while not self.at("}"):
            key, value = self.entry()
            keys.append(key)
            values.append(value)
            if not self.at("}"):
                self.expect(",")
        self.pos += 1
        return ast.Dict(keys=keys, values=values)

    def entry(self) -> tuple[ast.expr | None, ast.expr]:
        """One object entry. A named or quoted key is text and a numeric key a number, as in Python."""
        if self.at("..."):
            self.pos += 1
            return None, self.expression()
        tok = self.take()
        if tok.value == "[":
            key = self.expression()
            self.expect("]")
        elif tok.kind in ("name", "num", "text"):
            key = ast.Constant(value=0 if tok.kind == "num" else tok.value)
        else:
            raise _Unreadable
        if self.at(":"):
            self.pos += 1
            return key, self.expression()
        if tok.kind == "name" and (self.at(",") or self.at("}")):
            return key, ast.Name(id=tok.value, ctx=ast.Load())
        raise _Unreadable

    def postfix(self, node: ast.expr) -> ast.expr:
        while True:
            tok = self.peek()
            if tok is None or tok.kind not in ("punct", "tpl"):
                return node
            if tok.kind == "tpl":
                self.pos += 1
                node = ast.Call(func=node, args=[ast.Constant(value="")], keywords=[])
            elif tok.value in (".", "?."):
                node = self.member(node)
            elif tok.value == "(":
                node = ast.Call(func=node, args=self.arguments(), keywords=[])
            elif tok.value == "[":
                self.pos += 1
                node = ast.Subscript(value=node, slice=self.expression(), ctx=ast.Load())
                self.expect("]")
            elif tok.value in ("!", "++", "--"):
                self.pos += 1  # a TypeScript non-null assertion, or an increment
            else:
                return node

    def member(self, node: ast.expr) -> ast.expr:
        self.pos += 1
        if self.at("(") or self.at("["):
            return node  # `?.(` and `?.[`: the call or index follows
        if self.at("#"):
            self.pos += 1
        tok = self.take()
        if tok.kind != "name":
            raise _Unreadable
        return ast.Attribute(value=node, attr=tok.value, ctx=ast.Load())

    def arguments(self) -> list[ast.expr]:
        self.expect("(")
        args: list[ast.expr] = []
        while not self.at(")"):
            args.append(self.element())
            if not self.at(")"):
                self.expect(",")
        self.pos += 1
        return args

    def skip_type(self) -> None:
        """Step over a TypeScript type after `as` or `satisfies`: `number`, `A.B<C>[]`, `{...}`."""
        tok = self.take()
        if tok.value in ("(", "[", "{"):
            if self.pos - 1 not in self.pairs:
                raise _Unreadable
            self.pos = self.pairs[self.pos - 1] + 1
            return
        while self.at(".") and self.peek(1) is not None:
            self.pos += 2
        if self.at("<"):
            self.skip_angles()
        while self.at("[") and self.peek(1) is not None and self.peek(1).value == "]":
            self.pos += 2

    def skip_angles(self) -> None:
        depth = 0
        while True:
            tok = self.take()
            depth += 1 if tok.value == "<" else 0
            depth -= len(tok.value) if tok.value in (">", ">>", ">>>") else 0
            if depth <= 0:
                return


def _parse(tokens: list[_Tok], pairs: dict[int, int], pos: int) -> ast.expr | None:
    try:
        return _Parser(tokens, pairs, pos).expression()
    except (_Unreadable, RecursionError):
        return None


_DECLARATIONS = frozenset(_VOCABULARY["declarations"])
_MEMBER_ACCESS = frozenset({".", "?."})


def _initializer(tokens: list[_Tok], pairs: dict[int, int], index: int) -> int | None:
    """Where a declaration's value starts, past a TypeScript annotation: `x: T = value`."""
    if index >= len(tokens) or tokens[index].value not in ("=", ":"):
        return None
    while index < len(tokens):
        tok = tokens[index]
        if tok.value == "=" and tok.kind == "punct":
            return index + 1
        if tok.value in (";", ",", ")", "}") or tok.value in _DECLARATIONS or _new_statement(tokens, index):
            return None
        index = pairs.get(index, index) + 1 if tok.value in ("(", "[", "{") else index + 1
    return None


def _new_statement(tokens: list[_Tok], index: int) -> bool:
    """A name on a later line than a finished word or bracket: JavaScript inserts a semicolon between."""
    tok, before = tokens[index], tokens[index - 1]
    ended = before.kind in ("name", "num") or before.value in _CLOSERS
    return tok.kind == "name" and tok.line > before.line and ended


def _assignments(tokens: list[_Tok], pairs: dict[int, int]) -> list[tuple[int, str, ast.expr]]:
    """Each `const/let/var name = value` and `name = value`, as (position, name, value)."""
    found = []
    for index, tok in enumerate(tokens[:-1]):
        if tok.kind != "name" or (index and tokens[index - 1].value in _MEMBER_ACCESS):
            continue
        start = None
        if tokens[index + 1].value == "=" and tokens[index + 1].kind == "punct":
            start = index + 2
        elif index and tokens[index - 1].value in _DECLARATIONS:
            start = _initializer(tokens, pairs, index + 1)
        value = _parse(tokens, pairs, start) if start is not None else None
        if value is not None:
            found.append((index, tok.value, value))
    return found


def _binding_positions(tokens: list[_Tok]) -> list[tuple[int, str]]:
    """Each name declared or assigned with `=`, with or without a value it reads."""
    return [(index, tok.value) for index, tok in enumerate(tokens[:-1])
            if tok.kind == "name" and not (index and tokens[index - 1].value in _MEMBER_ACCESS)
            and ((index and tokens[index - 1].value in _DECLARATIONS)
                 or (tokens[index + 1].value == "=" and tokens[index + 1].kind == "punct"))]


#: The value of a name bound more than once in one function. A block may
#: shadow it, so its value is not known: it is never the code under test,
#: never a computed expectation, and, holding a call, nothing worked out
#: from it is reported either.
_UNKNOWN = ast.List(elts=[ast.Call(func=ast.Name(id="unknown", ctx=ast.Load()), args=[], keywords=[])],
                    ctx=ast.Load())


#: `expect(actual).<chain>(expected)`: Jest and Vitest matchers, and chai chains.
_MATCHERS = frozenset(tuple(chain) for chain in _VOCABULARY["expect_matchers"])
#: `assert.<method>(actual, expected)`: node's `assert` and chai's.
_NODE = frozenset(_VOCABULARY["assert_methods"])


def _equality(node: ast.expr | None) -> tuple[ast.expr, ast.expr] | None:
    """(actual, expected) when `node` is one of the equality forms read, else None."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args):
        return None
    receiver = node.func.value
    if isinstance(receiver, ast.Name) and receiver.id == "assert":
        return (node.args[0], node.args[1]) if node.func.attr in _NODE and len(node.args) >= 2 else None
    actual, chain = _expect_chain(node.func)
    return (actual, node.args[0]) if actual is not None and chain in _MATCHERS else None


def _expect_chain(matcher: ast.Attribute) -> tuple[ast.expr | None, tuple[str, ...]]:
    """`expect(actual).to.deep.equal` as (actual, ("to", "deep", "equal")); None when not `expect(...)`."""
    chain: list[str] = []
    node: ast.expr = matcher
    while isinstance(node, ast.Attribute):
        chain.insert(0, node.attr)
        node = node.value
    is_expect = (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                 and node.func.id == "expect" and bool(node.args))
    return (node.args[0] if is_expect else None), tuple(chain)


def _equalities(tokens: list[_Tok], pairs: dict[int, int]) -> list[tuple[int, ast.expr, ast.expr, int]]:
    """Each equality assertion, as (position, actual, expected, line)."""
    found = []
    for index, tok in enumerate(tokens):
        if tok.kind != "name" or tok.value not in ("expect", "assert"):
            continue
        if index and tokens[index - 1].value in _MEMBER_ACCESS:
            continue
        try:
            parser = _Parser(tokens, pairs, index + 1)
            sides = _equality(parser.postfix(ast.Name(id=tok.value, ctx=ast.Load())))
        except (_Unreadable, RecursionError):
            continue
        if sides:
            found.append((index, sides[0], sides[1], tok.line))
    return found


def _read_positions(tokens: list[_Tok]) -> list[tuple[int, str]]:
    """Each name read as a variable: not a property, a declared or assigned name, or an object key."""
    reads = []
    for index, tok in enumerate(tokens):
        if tok.kind != "name" or tok.value in _STATEMENT_WORDS or tok.value in _CONSTANTS:
            continue
        before = tokens[index - 1].value if index else ""
        after = tokens[index + 1].value if index + 1 < len(tokens) else ""
        if _is_read(before, after):
            reads.append((index, tok.value))
    return reads


def _substitution_reads(tokens: list[_Tok]) -> list[tuple[int, str]]:
    """Each name read in a template's `${...}`, at the template's position, as an f-string's are."""
    reads = []
    for index, tok in enumerate(tokens):
        if tok.kind != "tpl":
            continue
        for start, end in _template_parts(tok.value, 0)[1]:
            inner = _Lexer(tok.value[start:end]).run()
            reads.extend((index, name) for _, name in _read_positions(inner) + _substitution_reads(inner))
    return reads


#: Compound assignments: a write to the name, as Python's `+=` is, not a read.
_COMPOUND = frozenset({"+=", "-=", "*=", "/=", "%=", "**=", "&=", "|=", "^=", "<<=", ">>=", ">>>=",
                       "&&=", "||=", "??="})


def _is_read(before: str, after: str) -> bool:
    """A name between these two tokens is read, not a property, a target or an object key."""
    if before in _MEMBER_ACCESS or before in _DECLARATIONS or after == "=" or after in _COMPOUND:
        return False
    return not (after == ":" and before in ("{", ","))


_CONTROL = frozenset(_VOCABULARY["control_heads"])


def _function_bodies(tokens: list[_Tok], pairs: dict[int, int]) -> list[tuple[int, int]]:
    """The token span of each function body: `=> {`, `function (...) {` and `name(...) {`."""
    return [(index, pairs[index]) for index, tok in enumerate(tokens)
            if tok.kind == "punct" and tok.value == "{" and index in pairs and _opens_function(tokens, pairs, index)]


def _opens_function(tokens: list[_Tok], pairs: dict[int, int], index: int) -> bool:
    """Whether the brace at `index` follows `=>` or a parameter list that no `if`/`for`/... owns."""
    before = tokens[index - 1] if index else None
    if before is None or before.value == "=>":
        return before is not None
    opener = pairs.get(index - 1) if before.value == ")" else None
    head = tokens[opener - 1] if opener else None  # an opener at 0 has no head
    return head is not None and head.kind == "name" and head.value not in _CONTROL


class _Positioned:
    """Items in token order, each led by its token position, sliced by a span in logarithmic time."""

    def __init__(self, items: list[tuple]) -> None:
        self.items, self.positions = items, [item[0] for item in items]

    def within(self, start: int, end: int) -> list[tuple]:
        """The items strictly inside `start` and `end`."""
        return self.items[bisect_right(self.positions, start):bisect_left(self.positions, end)]


Scope = tuple[list[tuple[ast.expr, ast.expr, int]], dict[str, ast.expr], Counter]


def function_scopes(text: str) -> list[Scope]:
    """Each function in a JavaScript or TypeScript file, as the Python rule reads one.

    A function's span includes the functions nested in it, as `ast.walk`
    over a Python function does, so an assertion is judged in each function
    that encloses it and the line is reported once.
    """
    try:
        tokens = _Lexer(text).run()
        substitution_reads = _substitution_reads(tokens)
    except RecursionError:  # templates nested inside substitutions past Python's stack
        return []
    pairs = _pairs(tokens)
    assignments = _Positioned(_assignments(tokens, pairs))
    equalities = _Positioned(_equalities(tokens, pairs))
    reads = _Positioned(sorted(_read_positions(tokens) + substitution_reads))
    bindings = _Positioned(_binding_positions(tokens))
    scopes: list[Scope] = []
    for start, end in _function_bodies(tokens, pairs):
        bound = Counter(name for _, name in bindings.within(start, end))
        assigned = {name: value for _, name, value in assignments.within(start, end)}
        scopes.append((
            [(actual, expected, line) for _, actual, expected, line in equalities.within(start, end)],
            {name: _UNKNOWN if bound[name] > 1 else value for name, value in assigned.items()},
            Counter(name for _, name in reads.within(start, end)),
        ))
    return scopes

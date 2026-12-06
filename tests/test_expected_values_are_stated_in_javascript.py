"""A test states its expected value, in JavaScript and TypeScript (Decision 19).

The Python rule (`test_expected_values_are_stated.py`) carried to the common
JavaScript assertion forms: Jest and Vitest `expect(actual).toBe / toEqual /
toStrictEqual(expected)`, node `assert.equal / strictEqual / deepEqual /
deepStrictEqual(actual, expected)` and chai `expect(actual).to.equal(expected)`
and `.to.deep.equal(expected)`. What counts as computed is the Python rule's,
exactly: one side calls the code under test (directly or through a name
assigned from a call) while the other does arithmetic on variables, with no
call and no text in it. A call on the expected side is a relation between two
results, as in Python, and is not reported. The finding is reported only and
moves no score.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from _test_honesty_fixtures import computed_of, report_of


def _test(body: str) -> str:
    return "test('it', () => {\n" + body + "});\n"


FLAGGED = {
    "jest toBe": _test("  expect(add(a, b)).toBe(a + b);\n"),
    "jest toEqual": _test("  expect(total(items)).toEqual(price * qty);\n"),
    "jest toStrictEqual": _test("  expect(total(items)).toStrictEqual(price * qty);\n"),
    "reversed": _test("  expect(a + b).toBe(add(a, b));\n"),
    "node assert.equal": _test("  assert.equal(add(a, b), a + b);\n"),
    "node assert.strictEqual": _test("  assert.strictEqual(add(a, b), a + b);\n"),
    "node assert.deepEqual": _test("  assert.deepEqual(scale(v, k), v * k);\n"),
    "node assert.deepStrictEqual": _test("  assert.deepStrictEqual(scale(v, k), v * k);\n"),
    "chai to.equal": _test("  expect(add(a, b)).to.equal(a + b);\n"),
    "chai to.deep.equal": _test("  expect(scale(v, k)).to.deep.equal(v * k);\n"),
    "named expectation": _test("  const expected = price * qty;\n"
                               "  expect(total(items)).toBe(expected);\n"),
    "named result": _test("  const result = total(items);\n"
                          "  expect(result).toEqual(price * qty);\n"),
    "typescript annotation": _test("  const expected: number = price * qty;\n"
                                   "  expect(total(items)).toBe(expected);\n"),
    "no semicolons": _test("  let expected = price * qty\n"
                           "  expect(total(items)).toBe(expected)\n"),
    "member arithmetic": _test("  expect(area(r)).toBe(Math.PI * r * r);\n"),
    "awaited subject": "it('x', async () => {\n  expect(await total(items)).toBe(price * qty);\n});\n",
    "function expression": "it('x', function () {\n  expect(add(a, b)).toBe(a + b);\n});\n",
    "inside describe": ("describe('add', () => {\n  it('sums', () => {\n"
                        "    expect(add(a, b)).toBe(a + b);\n  });\n});\n"),
}

STATED = {
    "literal": _test("  expect(add(2, 3)).toBe(5);\n"),
    "literal arithmetic": _test("  expect(minutes(2)).toBe(2 * 60);\n"),
    "no arithmetic": _test("  expect(len(items)).toBe(count);\n"),
    "both sides call": _test("  expect(f(x) + 1).toBe(g(x) + 1);\n"),
    "a call on the expected side": _test("  expect(add(a, b)).toBe(sum(a, b));\n"),
    "string concatenation": _test("  expect(greet(name)).toBe('Hello, ' + name);\n"),
    "template literal without substitutions": _test("  expect(greet()).toBe(`hello`);\n"),
    "template literal with substitutions": _test("  expect(total(items)).toBe(`Total: ${price * qty}`);\n"),
    "identifier bound to a literal": _test("  const expected = 5;\n"
                                           "  expect(add(2, 3)).toBe(expected);\n"),
    "relation between two results": _test("  const single = measure(a);\n  const plain = measure(b);\n"
                                          "  expect(single).toBe(plain + 1);\n"),
    "input size reused as the expectation": _test(
        "  const count = BUDGET / 24 + 500;\n"
        "  for (let i = 0; i < count; i++) { make(i); }\n"
        "  expect(expand().length).toBe(count);\n"),
    # A name read in a substitution is read, as a Python f-string's is.
    "input reused in a template substitution": _test(
        "  const count = BUDGET / 24 + 500;\n"
        "  const label = `n=${count}`;\n"
        "  expect(expand().length).toBe(count);\n"),
    "input reused in a nested substitution": _test(
        "  const count = BUDGET / 24 + 500;\n"
        "  const label = `a ${ `n=${count}` }`;\n"
        "  expect(expand().length).toBe(count);\n"),
    # A name bound more than once may be a different binding in a block:
    # its value is unknown, and nothing is reported through it.
    "a block-scoped name shadows the stated one": _test(
        "  const expected = 5;\n"
        "  if (extra) { const expected = price * qty; }\n"
        "  expect(add(2, 3)).toBe(expected);\n"),
    "a loop body shadows the stated one": _test(
        "  const expected = 5;\n"
        "  for (const item of items) { const expected = item.price * item.qty; }\n"
        "  expect(add(2, 3)).toBe(expected);\n"),
    "a loop binding shadows the stated one": _test(
        "  const expected = 5;\n"
        "  for (let expected = price * qty; false; ) {}\n"
        "  expect(add(2, 3)).toBe(expected);\n"),
    "a shadowed result is not known to be a call": _test(
        "  const result = 7;\n"
        "  if (extra) { const result = total(items); }\n"
        "  expect(result).toBe(price * qty);\n"),
    "negated matcher": _test("  expect(add(a, b)).not.toBe(a + b);\n"),
    "not an equality": _test("  expect(add(a, b)).toBeGreaterThan(a + b);\n"),
    "line comment": _test("  // expect(add(a, b)).toBe(a + b);\n  expect(add(2, 3)).toBe(5);\n"),
    "block comment": _test("  /* expect(add(a, b)).toBe(a + b);\n     assert.equal(add(a, b), a + b); */\n"),
    "inside a string": _test("  const s = \"expect(add(a, b)).toBe(a + b)\";\n"
                             "  const t = 'assert.equal(add(a, b), a + b)';\n"),
    "inside a template literal": _test("  const s = `\n  expect(add(a, b)).toBe(a + b)\n  `;\n"),
}


_report = report_of
_computed = computed_of


def _assertion_line(source: str) -> int:
    return next(n for n, text in enumerate(source.splitlines(), 1)
                if "expect(" in text or "assert." in text)


@pytest.mark.parametrize("name", sorted(FLAGGED))
def test_an_expected_value_computed_in_a_javascript_test_is_reported(tmp_path: Path, name: str) -> None:
    source = FLAGGED[name]

    assert _computed(_report(tmp_path, {"src/add.test.js": source})) == {
        ("src/add.test.js", _assertion_line(source))}


@pytest.mark.parametrize("name", sorted(STATED))
def test_a_stated_expected_value_in_a_javascript_test_is_not_reported(tmp_path: Path, name: str) -> None:
    assert _computed(_report(tmp_path, {"src/add.test.js": STATED[name]})) == set()


# `.mts` and `.cts` are read too when a configuration includes them; the
# default `include_extensions` does not, so a default audit never sees them.
@pytest.mark.parametrize("rel", ["src/add.test.js", "src/add.test.jsx", "src/add.test.mjs",
                                 "src/add.test.cjs", "src/add.spec.ts", "src/add.spec.tsx",
                                 "__tests__/add.js", "test/add.ts"])
def test_every_javascript_and_typescript_test_file_is_read(tmp_path: Path, rel: str) -> None:
    assert _computed(_report(tmp_path, {rel: FLAGGED["jest toBe"]})) == {(rel, 2)}


@pytest.mark.parametrize("rel", ["src/add.js", "src/add.ts", "lib/assert.mjs"])
def test_the_same_shape_outside_a_test_file_is_not_reported(tmp_path: Path, rel: str) -> None:
    assert _computed(_report(tmp_path, {rel: FLAGGED["jest toBe"]})) == set()


def test_an_assertion_over_several_lines_is_reported_at_its_first(tmp_path: Path) -> None:
    source = _test("  expect(\n    add(a, b),\n  ).toBe(\n    a + b,\n  );\n")

    assert _computed(_report(tmp_path, {"src/add.test.ts": source})) == {("src/add.test.ts", 2)}


def test_typescript_casts_and_non_null_assertions_are_read_through(tmp_path: Path) -> None:
    source = _test("  const result = total(items)!;\n"
                   "  expect(result as number).toBe((price as number) * qty);\n")

    assert _computed(_report(tmp_path, {"src/add.test.ts": source})) == {("src/add.test.ts", 3)}


def test_a_file_that_does_not_read_is_skipped_not_fatal(tmp_path: Path) -> None:
    report = _report(tmp_path, {"src/a.test.js": "test('x', () => {\n  expect(add(a, b)).toBe('unterminated\n",
                                "src/b.test.js": "}}}) ))) ]]] /",
                                "src/c.test.js": FLAGGED["jest toBe"]})

    assert ("src/c.test.js", 2) in _computed(report)
    assert ("src/b.test.js", 1) not in _computed(report)


def test_python_and_javascript_findings_sit_in_one_list(tmp_path: Path) -> None:
    report = _report(tmp_path, {"tests/test_x.py": "def test_add():\n    assert add(a, b) == a + b\n",
                                "src/add.test.js": FLAGGED["jest toBe"]})

    assert _computed(report) == {("tests/test_x.py", 2), ("src/add.test.js", 2)}


def test_the_report_names_a_javascript_finding(tmp_path: Path) -> None:
    from maintainability_audit.renderers import render_markdown

    markdown = render_markdown(_report(tmp_path, {"src/add.test.js": FLAGGED["jest toBe"]}))

    assert "src/add.test.js:2" in markdown
    assert "Ken Pugh" in markdown


#: The reader's own reach: each JavaScript or TypeScript form it must read
#: through to reach the Python rule, beside one it must not misread.
READ_THROUGH = {
    "regex literal before the assertion": _test("  const re = /a+b\\/[/]/gi;\n"
                                                "  expect(add(a, b)).toBe(a / b);\n"),
    "a regex escape at its line end": _test("  const re = /abc\\\n  expect(add(a, b)).toBe(a + b);\n"),
    "division after a closing bracket": _test("  expect(ratio(xs)).toBe((a + b) / n);\n"),
    "array expectation": _test("  expect(pair(a, b)).toEqual([a * b, ...rest, , 1]);\n"),
    "ternary expectation": _test("  expect(pick(a, b)).toBe(flag ? a * b : 0);\n"),
    "unary and logical operands": _test("  expect(f(a)).toBe(-a * b || !c && typeof d);\n"),
    "constructed subject": _test("  expect(new Money(a).cents).toBe(a * 100);\n"),
    "optional chaining": _test("  expect(obj?.f?.(x)).toBe(a?.b * c?.[0]);\n"),
    "subscript and private field": _test("  expect(this.#total(xs)[0]).toBe(xs[0] * rate);\n"),
    "tagged template subject": _test("  expect(sql`select`).toBe(a * b);\n"),
    "awaited assert": "it('x', async function () {\n  assert.equal(await sum(a, b), a + b);\n});\n",
    "generic cast": _test("  expect(parse(x) as Array<number>[]).toEqual(a * b);\n"),
    "object-type cast": _test("  expect(parse(x) as { n: number }).toEqual(a * b);\n"),
    "increment beside": _test("  let i = 0;\n  i++;\n  ++i;\n  expect(add(a, b)).toBe(a + b);\n"),
    "class method": "class T {\n  check() {\n    expect(sum(a, b)).toBe(a + b);\n  }\n}\n",
    "escaped quote in a string": _test("  const s = 'it\\'s';\n  expect(add(a, b)).toBe(a + b);\n"),
    "nested template substitution": _test("  const s = `${ {a: `${x}`}.a }`;\n"
                                          "  expect(add(a, b)).toBe(a + b);\n"),
    "a brace in a string in a substitution": _test("  const s = `${ \"{\" }`;\n"
                                                   "  expect(add(a, b)).toBe(a + b);\n"),
    "a backtick in a string in a substitution": _test("  const s = `${ '`' + \"}\" }`;\n"
                                                      "  expect(add(a, b)).toBe(a + b);\n"),
    "a brace in a nested template": _test("  const s = `${ `{` }`;\n"
                                          "  expect(add(a, b)).toBe(a + b);\n"),
    "block comment over lines": _test("  /* one\n     two */\n  expect(add(a, b)).toBe(a + b);\n"),
    # As in Python: `+=` writes the name rather than reading it, and a
    # numeric key is a number, not text.
    "compound assignment is a write": _test("  let expected = price * qty;\n  expected += 1;\n"
                                            "  expect(total()).toBe(expected);\n"),
    "computed object key": _test("  expect(f(a)).toEqual({ [k]: a * b });\n"),
    "numeric object key": _test("  expect(f(a)).toEqual({1: a * b});\n"),
    "exponent right to left": _test("  expect(power(a, b)).toBe(a ** b ** 2);\n"),
}

NOT_READ = {
    "object keys are text, as a Python dict's are": _test("  expect(f(a)).toEqual({ total: a * b, ...o });\n"),
    "a quoted key is text": _test("  expect(f(a)).toEqual({ 'q': a * b, d });\n"),
    "object method is not read": _test("  expect(f(a)).toEqual({ m() { return a * b; } });\n"),
    "arrow function value": _test("  expect(f(a)).toEqual(() => a * b);\n"),
    "arrow with one name": _test("  expect(f(a)).toEqual(x => a * b);\n"),
    "statement word where a value belongs": _test("  expect(f(a)).toEqual(function () {});\n"),
    "bitwise is not arithmetic": _test("  expect(mask(a)).toBe(a | b);\n"),
    "if block is not a function": "if (x) {\n  expect(add(a, b)).toBe(a + b);\n}\n",
    "assertion outside a function": "expect(add(a, b)).toBe(a + b);\n",
    "unclosed expect": _test("  expect(add(a, b)).toBe(a +\n"),
    "unknown punctuation": _test("  expect(add(a, b)).toBe(@a * b);\n"),
    "a regex that never closes": _test("  const re = /abc expect(add(a, b)).toBe(a + b)\n"),
    "a member that is not a name": _test("  expect(add(a, b)).toBe(a.1 * b);\n"),
    "an unclosed cast": _test("  expect(parse(x) as (number).toBe(a * b);\n"),
    "an unclosed template": "test('x', () => {\n  const s = `abc\n  expect(add(a, b)).toBe(a + b);\n});\n",
    "an annotation with no value gives none": _test("  let expected: number\n  total = price * qty\n"
                                                    "  expect(add(a, b)).toBe(expected);\n"),
}


@pytest.mark.parametrize("name", sorted(READ_THROUGH))
def test_the_reader_reads_through_each_form_to_the_rule(tmp_path: Path, name: str) -> None:
    source = READ_THROUGH[name]

    assert _computed(_report(tmp_path, {"src/add.test.ts": source})) == {
        ("src/add.test.ts", _assertion_line(source))}


@pytest.mark.parametrize("name", sorted(NOT_READ))
def test_a_form_the_rule_calls_stated_or_the_reader_cannot_read_is_not_reported(tmp_path: Path, name: str) -> None:
    assert _computed(_report(tmp_path, {"src/add.test.ts": NOT_READ[name]})) == set()


def _computed_lines(source: str) -> set[int]:
    from maintainability_audit._test_honesty import _computed_in

    return _computed_in(".ts", source)


def _timed(source: str) -> tuple[set[int], float]:
    import time

    started = time.perf_counter()
    lines = _computed_lines(source)
    return lines, time.perf_counter() - started


def test_a_regex_that_never_closes_hides_only_the_rest_of_its_line() -> None:
    source = _test("  const re = /expect(add(a, b)).toBe(a + b)\n"
                   "  expect(add(a, b)).toBe(a + b);\n")

    assert _computed_lines(source) == {3}


def test_a_long_unclosed_regex_class_reads_in_linear_time() -> None:
    source = _test("  const re = " + "/[" * 20000 + " expect(add(a, b)).toBe(a + b)\n"
                   "  expect(add(a, b)).toBe(a + b);\n")

    lines, elapsed = _timed(source)

    assert lines == {3}
    assert elapsed < 2.0


def test_many_functions_in_one_file_read_in_near_linear_time() -> None:
    # Growth, not wall clock: a busy machine slows both sizes alike. Four
    # times the input costs about four times the time when linear and about
    # sixteen when quadratic, so the ratio separates them under any load.
    def best_of_three(count: int) -> tuple[set[int], float]:
        source = "it('t', () => { expect(f()).toBe(1); })\n" * count + _test("  expect(add(a, b)).toBe(a + b);\n")
        runs = [_timed(source) for _ in range(3)]
        return runs[0][0], min(elapsed for _, elapsed in runs)

    small_lines, small = best_of_three(2000)
    lines, large = best_of_three(8000)

    assert small_lines == {2002}
    assert lines == {8002}
    assert large / small < 8.0


def test_templates_nested_past_the_recursion_limit_are_skipped_not_fatal() -> None:
    source = _test("  const s = " + "`${" * 5000 + "\n  expect(add(a, b)).toBe(a + b);\n")

    assert _computed_lines(source) == set()

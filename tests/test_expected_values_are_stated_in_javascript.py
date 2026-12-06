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

import copy
from pathlib import Path

import pytest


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
    "template literal with substitutions": _test("  expect(greet(name)).toBe(`Hello, ${name}`);\n"),
    "identifier bound to a literal": _test("  const expected = 5;\n"
                                           "  expect(add(2, 3)).toBe(expected);\n"),
    "relation between two results": _test("  const single = measure(a);\n  const plain = measure(b);\n"
                                          "  expect(single).toBe(plain + 1);\n"),
    "input size reused as the expectation": _test(
        "  const count = BUDGET / 24 + 500;\n"
        "  for (let i = 0; i < count; i++) { make(i); }\n"
        "  expect(expand().length).toBe(count);\n"),
    "negated matcher": _test("  expect(add(a, b)).not.toBe(a + b);\n"),
    "not an equality": _test("  expect(add(a, b)).toBeGreaterThan(a + b);\n"),
    "line comment": _test("  // expect(add(a, b)).toBe(a + b);\n  expect(add(2, 3)).toBe(5);\n"),
    "block comment": _test("  /* expect(add(a, b)).toBe(a + b);\n     assert.equal(add(a, b), a + b); */\n"),
    "inside a string": _test("  const s = \"expect(add(a, b)).toBe(a + b)\";\n"
                             "  const t = 'assert.equal(add(a, b), a + b)';\n"),
    "inside a template literal": _test("  const s = `\n  expect(add(a, b)).toBe(a + b)\n  `;\n"),
}


def _report(tmp_path: Path, files: dict[str, str]) -> dict:
    from maintainability_audit.config import load_config
    from maintainability_audit.report import build_report

    root = tmp_path / "tree"
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return build_report(root, copy.deepcopy(load_config(None)), run_analyzers=False)


def _computed(report: dict) -> set[tuple[str, int]]:
    return {(item["path"], item["line"]) for item in report["test_honesty"]["computed_expected"]}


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

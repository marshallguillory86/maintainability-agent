#!/usr/bin/env python3
"""Select the tests a change can reach, so a push runs those and no others.

The full suite is a nightly run. A push runs the tests reachable from what it
changed:

- a changed test file selects itself;
- a changed Python module selects every test that imports it, directly or
  through other modules (a static import graph over src, tools and tests);
- any changed file selects the tests whose source names it: its repository
  path, its quoted file name, or its dotted module name (a test that runs
  ``python -m pkg.mod`` or loads ``ROOT / "tools" / "x.py"``);
- a changed data file under src or tools reaches the modules that name it,
  and through them their importers;
- a change to the pipeline itself (conftest, pyproject, the gate, this
  selector) can reach every test, so it selects them all.

Selection errs toward more tests, never fewer: an unparseable file is read as
text only, and an import that names a package also reaches its ``__init__``.
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from collections import deque
from pathlib import Path

# Which files are the pipeline, and where code lives, are data: see the JSON
# beside this file. A change to that file is itself a pipeline change.
_SETTINGS = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
PIPELINE = frozenset(_SETTINGS["pipeline"])
CODE_DIRS = tuple(_SETTINGS["code_dirs"])


def _is_test(rel: str) -> bool:
    path = Path(rel)
    return path.parts[:1] == ("tests",) and path.name.startswith("test_") and path.suffix == ".py"


def _is_pipeline(rel: str) -> bool:
    return rel in PIPELINE or (rel.startswith("tests/") and Path(rel).name == "conftest.py")


def _module_names(rel: str) -> set[str]:
    """Every name an import statement could use to reach this file."""
    parts = list(Path(rel).with_suffix("").parts)
    if parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts:
        return set()
    names = {".".join(parts)}
    if parts[0] in ("tools", "tests"):
        names.add(".".join(parts[1:]))  # run with that directory on sys.path
    return {name for name in names if name}


def _package_of(rel: str) -> list[str]:
    parts = list(Path(rel).parts[:-1])
    return parts[1:] if parts[:1] == ["src"] else parts


def _imported(rel: str, tree: ast.AST) -> set[str]:
    """Dotted names one file imports, relative imports resolved."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                package = _package_of(rel)
                package = package[: len(package) - (node.level - 1)] if node.level > 1 else package
                base = ".".join([*package, *(node.module.split(".") if node.module else [])])
            else:
                base = node.module or ""
            if base:
                found.add(base)
            found.update(f"{base}.{alias.name}" if base else alias.name for alias in node.names)
    expanded = set(found)
    for name in found:  # importing a.b.c runs a and a.b first
        pieces = name.split(".")
        expanded.update(".".join(pieces[:i]) for i in range(1, len(pieces)))
    return expanded


def _python_files(root: Path) -> list[str]:
    return sorted(
        path.relative_to(root).as_posix()
        for directory in CODE_DIRS if (root / directory).is_dir()
        for path in (root / directory).rglob("*.py")
        if "__pycache__" not in path.parts
    )


def _importers(root: Path, files: list[str]) -> dict[str, set[str]]:
    """File -> the files that import it."""
    owner: dict[str, set[str]] = {}
    for rel in files:
        for name in _module_names(rel):
            owner.setdefault(name, set()).add(rel)
    importers: dict[str, set[str]] = {rel: set() for rel in files}
    for rel in files:
        try:
            tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, ValueError):
            continue
        for name in _imported(rel, tree):
            for target in owner.get(name, ()):
                if target != rel:
                    importers[target].add(rel)
    return importers


def _code_strings(text: str) -> str:
    """The string literals a module's code uses: docstrings and comments excluded.

    A module reaches a data file by naming it in code. A docstring that points
    a reader at ``docs/decisions.md`` reads nothing, and counting it once
    pulled 189 tests behind a one-line decision record. An unparseable file
    keeps its whole text, so selection still errs toward more tests.
    """
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return text
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return "\n".join(
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and id(node) not in docstrings
    )


def _bare(strings: str, rel: str) -> bool:
    """A code string holds the file's path, or is exactly its file name."""
    return rel in strings or Path(rel).name in strings.splitlines()


def _mentions(text: str, rel: str) -> bool:
    name = Path(rel).name
    tokens = {rel, f'"{name}"', f"'{name}'"}
    if rel.endswith(".py"):
        tokens.update(m for m in _module_names(rel) if "." in m)
    return any(token in text for token in tokens)


def select(changed: list[str], root: Path) -> list[str]:
    """The sorted repository-relative test paths the changed files can reach."""
    changed = [path.replace("\\", "/") for path in changed if path]
    if not changed:
        return []
    files = _python_files(root)
    tests = [rel for rel in files if _is_test(rel)]
    if any(_is_pipeline(rel) for rel in changed):
        return tests
    texts = {rel: (root / rel).read_text(encoding="utf-8", errors="replace") for rel in files}

    reached = {rel for rel in changed if rel in texts}
    data = [rel for rel in changed if not rel.endswith(".py")]
    if data:  # data a module reads reaches that module
        code = {f: _code_strings(texts[f]) for f in files if not _is_test(f)}
        reached.update(f for f, strings in code.items() if any(_bare(strings, rel) for rel in data))
    importers = _importers(root, files)
    queue = deque(reached)
    while queue:
        for importer in importers.get(queue.popleft(), ()):
            if importer not in reached:
                reached.add(importer)
                queue.append(importer)

    selected = {rel for rel in reached if _is_test(rel)}
    selected.update(
        test for test in tests
        if any(_mentions(texts[test], rel) for rel in changed)
    )
    return sorted(selected)


def _changed_since(base: str, root: Path) -> list[str]:
    """Files changed since the branch left ``base``, uncommitted edits included."""
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout
    fork = git("merge-base", base, "HEAD").strip()
    return git("diff", "--name-only", fork).splitlines()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="the ref the change is measured from")
    args = parser.parse_args(argv)
    root = Path.cwd()
    for path in select(_changed_since(args.base, root), root):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())

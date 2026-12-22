#!/usr/bin/env python3
"""Select the nearest tests for each change before a macOS push.

Walk importers one level at a time. Test helpers add no distance. A nested
conftest, changed or importing the change, selects the tests below it. Changed
tests and tests naming the file also run, as do tests listing a changed
document's folder. Nothing selects every test: CI runs the full suite and
checks coverage on every pull request, and that run has one home.
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

# Where code lives is data: see the JSON beside this file.
_SETTINGS = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
CODE_DIRS = tuple(_SETTINGS["code_dirs"])


def _is_test(rel: str) -> bool:
    path = Path(rel)
    return path.parts[:1] == ("tests",) and path.name.startswith("test_") and path.suffix == ".py"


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


def _from_base(rel: str, node: ast.ImportFrom) -> str:
    """The module a ``from ... import`` reads from, a relative one resolved."""
    if not node.level:
        return node.module or ""
    package = _package_of(rel)
    package = package[: len(package) - (node.level - 1)]
    return ".".join([*package, *(node.module.split(".") if node.module else [])])


def _imports(rel: str, nodes: list[ast.AST], owners: dict[str, set[str]]) -> set[str]:
    """Prefer a named submodule over its package. Resolve symbols to their module."""
    names = set()
    for node in nodes:
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = _from_base(rel, node)
            for alias in node.names:
                child = f"{base}.{alias.name}" if base else alias.name
                names.add(child if child in owners else base)
    return names


def _python_files(root: Path) -> list[str]:
    return sorted(
        path.relative_to(root).as_posix()
        for directory in CODE_DIRS if (root / directory).is_dir()
        for path in (root / directory).rglob("*.py")
        if "__pycache__" not in path.parts
    )


def _nodes(text: str) -> list[ast.AST]:
    try:
        return list(ast.walk(ast.parse(text)))
    except (SyntaxError, ValueError):
        return []


def _owners(files: list[str]) -> dict[str, set[str]]:
    owners: dict[str, set[str]] = {}
    for rel in files:
        for name in _module_names(rel):
            owners.setdefault(name, set()).add(rel)
    return owners


def _imports_of(root: Path, rel: str) -> set[str]:
    text = (root / rel).read_text(encoding="utf-8", errors="replace")
    return _imports(rel, _nodes(text), _owners(_python_files(root)))


def _code_strings(nodes: list[ast.AST], text: str) -> set[str]:
    """Skip docstrings. Keep the text as a fallback for broken Python."""
    if not nodes:
        return set(text.splitlines())
    docs = {
        node.body[0].value for node in nodes
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body and isinstance(node.body[0], ast.Expr)
    }
    return {
        node.value for node in nodes
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in docs
    }


def _path(node: ast.AST, constants: dict[str, str]) -> str:
    """The literal part of a path such as ROOT / "docs" / "html"."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id, "")
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return "/".join(filter(None, (_path(node.left, constants), _path(node.right, constants))))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Path":
        return "/".join(_path(arg, constants) for arg in node.args)
    return ""


def _listing(call: ast.Call, constants: dict[str, str]) -> str:
    method = call.func
    if not isinstance(method, ast.Attribute):
        return ""
    arg = _path(call.args[0], constants) if call.args else ""
    if method.attr == "walk":
        return f"{arg}/**/*" if arg else ""
    base = _path(method.value, constants)
    if method.attr == "iterdir":
        return f"{base}/*" if base else ""
    if method.attr in ("glob", "rglob"):
        pattern = arg or "*"
        if method.attr == "rglob":
            pattern = "**/" + pattern
        return f"{base}/{pattern}" if base else pattern
    return ""


def _bare_path(call: ast.Call) -> str:
    if not isinstance(call.func, ast.Name) or call.func.id not in ("Path", "open"):
        return ""
    if not call.args or (call.func.id == "Path" and len(call.args) != 1):
        return ""
    arg = call.args[0]
    return arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else ""


def _path_constants(nodes: list[ast.AST]) -> dict[str, str]:
    constants: dict[str, str] = {}
    for node in nodes:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and (path := _path(node.value, constants)):
                    constants[target.id] = path
    return constants


def _references(nodes: list[ast.AST]) -> set[str]:
    constants = _path_constants(nodes)
    paths = set()
    for node in nodes:
        if isinstance(node, ast.Call):
            pattern = _listing(node, constants) or _bare_path(node)
            if pattern:
                paths.add(pattern)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            path = _path(node, constants)
            if "/" in path or _from_root(node.left):
                paths.add(path)
    return paths


def _from_root(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id.lower() in {"root", "repo_root", "project_root"}
    return any(isinstance(part, ast.Name) and part.id == "__file__" for part in ast.walk(node))


class _Index:
    def __init__(self, root: Path, files: list[str]):
        owners = _owners(files)
        self.tests = {rel for rel in files if _is_test(rel)}
        self.importers: dict[str, set[str]] = {rel: set() for rel in files}
        self.texts: dict[str, str] = {}
        self.references: dict[str, set[str]] = {}
        self.readers: dict[str, set[str]] = {}
        for rel in files:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
            nodes = _nodes(text)
            for name in _imports(rel, nodes, owners):
                for target in owners.get(name, ()):
                    self.importers[target].add(rel)
            if rel in self.tests:
                self.texts[rel] = text
                self.references[rel] = _references(nodes)
            else:
                for value in _code_strings(nodes, text):
                    self.readers.setdefault(value, set()).add(rel)

    def _level(self, level: set[str], seen: set[str]) -> tuple[set[str], set[str]]:
        """Test helpers cost no extra hop."""
        tests, following = set(), set()
        while level:
            rel = level.pop()
            if rel in seen:
                continue
            seen.add(rel)
            if rel in self.tests:
                tests.add(rel)
                continue
            for importer in self.importers.get(rel, ()):
                if importer.endswith("/conftest.py"):
                    continue
                if importer.startswith("tests/"):
                    level.add(importer)
                else:
                    following.add(importer)
        return tests, following

    def nearest(self, seed: str, *, direct: bool = True) -> set[str]:
        seen = set()
        level = {seed}
        while level:
            tests, level = self._level(level, seen)
            if direct:
                for rel in seen:
                    tests.update(self._fixture_tests(rel))
                direct = False
            if tests:
                return tests
        return set()

    def _fixture_tests(self, seed: str) -> set[str]:
        """Tests below a nested conftest that is the change or imports it.

        Not the top one: every test is below it, and that run is CI's.
        """
        found = set()
        for rel in {seed, *self.importers.get(seed, ())}:
            if rel.endswith("/conftest.py") and rel != "tests/conftest.py":
                folder = rel.removesuffix("conftest.py")
                found.update(test for test in self.tests if test.startswith(folder))
        return found

    def _mentions(self, rel: str) -> set[str]:
        name = Path(rel).name
        tokens = {rel, f'"{name}"', f"'{name}'"}
        if name != "__init__.py":
            tokens.update(m for m in _module_names(rel) if "." in m)
        return {test for test, text in self.texts.items() if any(t in text for t in tokens)}

    def affected(self, rel: str) -> set[str]:
        if rel.endswith(".py"):
            return self.nearest(rel) | self._mentions(rel)
        found = set()
        readers = set(self.readers.get(rel, ())) if "/" in rel else set()
        if rel.startswith(("src/", "tools/")):
            readers.update(self.readers.get(Path(rel).name, ()))
        for reader in readers:
            found.update(self.nearest(reader, direct=False))
        for test, text in self.texts.items():
            if _names_document(text, rel) or any(_matches(rel, p) for p in self.references[test]):
                found.add(test)
        return found


def _names_document(text: str, rel: str) -> bool:
    if "/" not in rel:
        return False
    if rel in text:
        return True
    name = Path(rel).name
    return "__file__" in text and (f'"{name}"' in text or f"'{name}'" in text)


def _matches(rel: str, pattern: str) -> bool:
    """Match a repository-relative glob, including zero folders for **."""
    parts = pattern.split("/")
    path = rel.split("/")
    while parts:
        part = parts.pop(0)
        if part == "**":
            tail = "/".join(parts)
            return any(_matches("/".join(path[i:]), tail) for i in range(len(path)))
        if not path or not fnmatchcase(path.pop(0), part):
            return False
    return not path


def _stamp(path: Path) -> tuple[int, int, int]:
    info = path.stat()
    return info.st_ino, info.st_ctime_ns, info.st_mtime_ns


@lru_cache(maxsize=1)
def _index(root: Path, snapshot: tuple[tuple[str, tuple[int, int, int]], ...]) -> _Index:
    return _Index(root, [rel for rel, _ in snapshot])


def select(changed: list[str], root: Path) -> list[str]:
    """The sorted repository-relative tests for the changed paths."""
    changed = [path.replace("\\", "/") for path in changed if path]
    if not changed:
        return []
    root = root.resolve()
    files = _python_files(root)
    index = _index(root, tuple((rel, _stamp(root / rel)) for rel in files))
    return sorted({test for rel in changed for test in index.affected(rel)})


def _changed_since(base: str, root: Path) -> list[str]:
    """Files changed since the branch left ``base``: committed, and uncommitted.

    The commits are what a push sends, so they count even when the working
    tree has put a file back: a committed change undone only on disk must
    still select its tests. Uncommitted edits count too, for a run by hand.
    """
    def git(*args: str) -> list[str]:
        return subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, check=True,
        ).stdout.splitlines()
    fork = git("merge-base", base, "HEAD")[0].strip()
    committed = git("diff", "--name-only", fork, "HEAD")
    return sorted(set(committed) | set(git("diff", "--name-only", fork)))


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

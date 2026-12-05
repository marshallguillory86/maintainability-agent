"""Prototype of S2 0.1.0's detection rule, run over the pinned corpus.

Usage: PYTHONPATH=src python tools/experiments/citation_resolution/prototype.py \\
           CORPUS_DIR tools/calibration/corpus.json OUT_JSON
CORPUS_DIR holds the Python corpus members cloned at their pinned commits
(tools/calibration/measure.py's clone()). Writes every hit and the seeded
sample that tests/fixtures/citation_resolution/labels.json labels.
A measurement instrument, not part of the package.
"""
from __future__ import annotations

import ast
import builtins
import io
import json
import keyword
import os
import random
import re
import sys
import tokenize
from pathlib import Path

from maintainability_audit._discovery import discover
from maintainability_audit.config import load_config

IDENT = r"[A-Za-z_]\w*"
SHAPE = re.compile(rf"^{IDENT}(?:\.{IDENT})*(?:\(\))?$")
DOUBLE = re.compile(r"``([^`]+)``")
ROLE = re.compile(r":[\w:.-]+:`([^`]+)`")
SINGLE = re.compile(r"`([^`]+)`")
CALL = re.compile(rf"(?<![\w.]){IDENT}(?:\.{IDENT})*\(\)")
DOTTED = re.compile(rf"(?<![\w.])({IDENT}(?:\.{IDENT})+)(?![\w(])")
_FROZEN = json.loads(Path(__file__).with_name("exclusions.json").read_text(encoding="utf-8"))
EXTS = set(_FROZEN["file_extensions"])
PLACEHOLDERS = set(_FROZEN["placeholder_names"])
PREFIXES = tuple(_FROZEN["placeholder_prefixes"])
BUILTIN = set(dir(builtins)) | set(keyword.kwlist) | {"True", "False", "None"}
STDLIB = set(sys.stdlib_module_names)
SEED = _FROZEN["seed"]


def py_files(root: Path) -> list[str]:
    config = load_config(None)
    not_ours = discover(root, config).not_ours()
    from maintainability_audit.metrics import is_excluded  # noqa: PLC0415
    excludes = list((config.get("paths") or {}).get("exclude_patterns", ()))
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for name in filenames:
            if name.endswith(".py"):
                rel = (Path(dirpath) / name).relative_to(root).as_posix()
                if rel not in not_ours and not is_excluded(rel, excludes):
                    out.append(rel)
    return sorted(out)


def module_names(files: list[str]) -> tuple[set[str], set[str]]:
    """(every module/package name, top-level ones)."""
    names, top = set(), set()
    fileset = set(files)
    for rel in files:
        parts = rel[:-3].split("/")
        names.update(parts)
        # climb packages to the first directory without __init__.py
        i = len(parts) - 1
        while i > 0 and "/".join(parts[:i]) + "/__init__.py" in fileset:
            i -= 1
        top.add(parts[i] if parts[i] != "__init__" else parts[i - 1])
    return names, top


def _plain_names(node: ast.AST) -> list[str]:
    """Names a non-import node puts in the tree."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Attribute):
        return [node.attr]
    if isinstance(node, (ast.arg, ast.keyword)):
        return [node.arg] if node.arg else []
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return list(node.names)
    return []


def _record_import(node: ast.Import | ast.ImportFrom, acc: set[str], imports: list) -> None:
    for a in node.names:
        acc.update(a.name.split(".") if isinstance(node, ast.Import) else [a.name])
        if a.asname:
            acc.add(a.asname)
        if isinstance(node, ast.Import):
            imports.append((a.name.split(".")[0], None, a.asname))
        elif node.level == 0 and node.module:
            acc.update(node.module.split("."))
            imports.append((node.module.split(".")[0], a.name, a.asname))


def identifiers(tree: ast.AST, acc: set[str], imports: list) -> None:
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            _record_import(node, acc, imports)
        else:
            acc.update(_plain_names(node))


_DOCUMENTED = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _docstring(node: ast.AST) -> ast.Expr | None:
    """The node's docstring statement, if its body opens with one."""
    if not isinstance(node, _DOCUMENTED) or not node.body:
        return None
    first = node.body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
            and isinstance(first.value.value, str):
        return first
    return None


def _docstring_lines(tree: ast.AST):
    for node in ast.walk(tree):
        doc = _docstring(node)
        if doc is None:
            continue
        for k, line in enumerate(doc.value.value.splitlines()):
            if not line.strip().startswith((">>>", "...")):
                yield doc.lineno + k, line


def _comment_lines(source: str) -> list[tuple[int, str]]:
    """Comment lines that are prose; none when the source does not tokenize."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return []
    out = []
    for tok in tokens:
        text = tok.string.lstrip("#").strip() if tok.type == tokenize.COMMENT else ""
        if text and not _parses(text):
            out.append((tok.start[0], text))
    return out


def texts(source: str, tree: ast.AST):
    """Yield (line, text) for docstring and comment lines."""
    yield from _docstring_lines(tree)
    yield from _comment_lines(source)


def _parses(text: str) -> bool:
    try:
        ast.parse(text)
        return True
    except (SyntaxError, ValueError):
        return False


def candidates(text: str, top: set[str]):
    """Yield (span, from_role)."""
    rest = text
    for m in ROLE.finditer(rest):
        yield m.group(1).lstrip("~").lstrip("."), True
    rest = ROLE.sub(" ", rest)
    for m in DOUBLE.finditer(rest):
        yield m.group(1), False
    rest = DOUBLE.sub(" ", rest)
    for m in SINGLE.finditer(rest):
        yield m.group(1), False
    rest = SINGLE.sub(" ", rest)
    for m in CALL.finditer(rest):
        yield m.group(0), False
    rest = CALL.sub(" ", rest)
    for m in DOTTED.finditer(rest):
        if m.group(1).split(".")[0] in top:
            yield m.group(1), False


def qualifies(span: str, role: bool) -> bool:
    if not SHAPE.match(span):
        return False
    bare = span[:-2] if span.endswith("()") else span
    return role or "_" in bare or "." in bare or span.endswith("()") or bool(re.search(r".[A-Z]", bare))


def _is_builtin(bare: str, segs: list[str]) -> bool:
    return bare in BUILTIN or (segs[0] in BUILTIN and len(segs) == 1)


def _is_constant_shaped(bare: str) -> bool:
    return not re.search(r"[a-z]", bare) and not bare.startswith("_")


def excluded(span: str, external: set[str], ext_names: set[str]) -> bool:
    bare = span[:-2] if span.endswith("()") else span
    segs = bare.split(".")
    first = segs[0]
    foreign = first in STDLIB or first in external or first in ext_names
    file_name = len(segs) > 1 and segs[-1] in EXTS
    placeholder = first in PLACEHOLDERS or first.startswith(PREFIXES)
    return (_is_builtin(bare, segs) or foreign or file_name
            or _is_constant_shaped(bare) or placeholder)


def _parse_all(root: Path, files: list[str]) -> tuple[dict, int]:
    parsed, unparsed = {}, 0
    for rel in files:
        try:
            src = (root / rel).read_text(encoding="utf-8", errors="replace")
            parsed[rel] = (src, ast.parse(src))
        except (SyntaxError, ValueError, RecursionError):
            unparsed += 1
    return parsed, unparsed


def _external(imports: list, names: set[str]) -> tuple[set[str], set[str]]:
    """(third-party roots, names imported from them)."""
    external = {r for r, _, _ in imports if r not in names}
    ext_names = {n for r, name, asname in imports if r in external for n in (name, asname) if n}
    return external, ext_names


def _is_hit(span: str, role: bool, idents: set[str], external: set[str], ext_names: set[str]) -> bool:
    if not qualifies(span, role) or excluded(span, external, ext_names):
        return False
    bare = span[:-2] if span.endswith("()") else span
    return bare.split(".")[-1] not in idents


def scan(root: Path) -> tuple[list[dict], int, int]:
    files = py_files(root)
    names, top = module_names(files)
    parsed, unparsed = _parse_all(root, files)
    idents, imports = set(names), []
    for _src, tree in parsed.values():
        identifiers(tree, idents, imports)
    external, ext_names = _external(imports, names)
    hits = {(rel, line, span)
            for rel, (src, tree) in parsed.items()
            for line, text in texts(src, tree)
            for span, role in candidates(text, top)
            if _is_hit(span, role, idents, external, ext_names)}
    return [{"path": p, "line": n, "name": s} for p, n, s in sorted(hits)], len(parsed), unparsed


def sample(per_repo: dict[str, list[dict]]) -> list[dict]:
    rng = random.Random(SEED)
    pools = {}
    for repo in sorted(per_repo):
        hits = list(per_repo[repo])
        rng.shuffle(hits)
        pools[repo] = hits[:10]
    out, k = [], 0
    while len(out) < 50 and any(len(p) > k for p in pools.values()):
        for repo in sorted(pools):
            if len(pools[repo]) > k and len(out) < 50:
                out.append({"repository": repo, **pools[repo][k]})
        k += 1
    return out


def main() -> None:
    corpus, manifest, out = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3])
    per_repo, stats = {}, {}
    for repo in manifest["repos"]:
        if repo["language"] != "python":
            continue
        hits, n, bad = scan(corpus / repo["name"])
        per_repo[repo["name"]] = hits
        stats[repo["name"]] = {"commit": repo["commit"], "files": n, "unparsed": bad, "hits": len(hits)}
        print(repo["name"], stats[repo["name"]], flush=True)
    picked = sample(per_repo)
    for p in picked:
        p["commit"] = stats[p["repository"]]["commit"]
    out.write_text(json.dumps({"stats": stats, "all": per_repo, "sample": picked}, indent=1))


if __name__ == "__main__":
    main()

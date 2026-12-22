"""Git invocation, with failure kept distinguishable from emptiness.

Every call here spawns `git` as an argv list. There is no shell anywhere
in this module and no string is ever interpolated into one.

**Failure is not data (D37).** `run_git` used to answer every error with
`""`, so a `git log` that failed for any reason — a timeout, a corrupt
object, git missing mid-run — arrived at the caller as "no commits" and
was reported as `files_changed: 0`. `history.has_history` exists
precisely to keep "no history available" apart from "no changes", and
the spawner underneath it was collapsing exactly that distinction. So
the default raises, and the two places where a non-zero exit is the
answer rather than a fault use `probe_git`, which says so at the call
site.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

# Long enough for a slow `git log` over a large history, short enough
# that a wedged child cannot hang the host that called the audit.
GIT_TIMEOUT_SECONDS = 120

# One inert revision or range. The first character must be
# alphanumeric, which is what makes a leading dash impossible: `git`
# reads `--output=<path>` as an option and creates that file, which is
# option injection even though no shell is involved. Lifted verbatim
# from the MCP door, which had it right, rather than written again —
# a second pattern is a second thing to get subtly wrong, and the
# first draft of this one admitted `-rf` by putting `-` in the class.
_REVSPEC = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/@^~:+-]*(?:\.{2,3}[A-Za-z0-9._/@^~:+-]+)?")
MAX_REVSPEC = 200

# Git reads these from the environment and they outrank both `cwd` and
# `-C`, so an inherited value silently redirects every command in this
# module at another repository.
_OVERRIDING_GIT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_CEILING_DIRECTORIES",
    "GIT_NAMESPACE",
)


class GitCommandFailed(RuntimeError):
    """A git invocation this code expected to succeed did not."""


class InvalidRevspec(ValueError):
    """A revision expression this module refuses to hand to git."""


def git_env() -> dict[str, str]:
    """The parent environment with git's location overrides removed."""
    env = {k: v for k, v in os.environ.items() if k not in _OVERRIDING_GIT_VARS}
    return env


def validate_revspec(revspec: str) -> str:
    """One inert revision expression, never a command-line option.

    Validation rather than `--end-of-options`, which needs git 2.24 and
    would make the guarantee depend on the host's git version.
    """
    if (not isinstance(revspec, str) or len(revspec) > MAX_REVSPEC
            or not _REVSPEC.fullmatch(revspec)):
        raise InvalidRevspec(
            "a revision must be one git expression without whitespace or "
            f"leading dashes, not {revspec!r}"
        )
    return revspec


#: Config that stops git writing to, or **running code from**, the
#: repository we only meant to read.
#:
#: Two rules, learned in that order.
#:
#: *Do not write.* Git runs housekeeping of its own after many commands,
#: and housekeeping repacks objects and writes commit-graphs inside
#: `.git`. A macOS CI run caught it as `.git/objects/maintenance.lock`
#: appearing in a tree the MCP tool promises never to write (D71).
#:
#: *Do not execute.* Decision 9 says this agent never runs the audited
#: repository's code and that configuration counts as code. The analyzer
#: adapters were held to that; **git was not**. A repository whose
#: `.git/config` sets `core.fsmonitor` gets arbitrary code execution in
#: this process on `git status`, which `worktree_status` runs on every
#: git-backed audit — and the demonstration wrote a file into the
#: worktree, which the MCP door separately promises never happens (D92).
#:
#: The list is wider than the one vector that was demonstrated. Every
#: key here is one git will execute, whether or not today's command set
#: reaches it, because the command set grows and the last rule scoped to
#: today's commands (D73) missed the one spawn that lived elsewhere.
#:
#: Content filters (`filter.<driver>.clean`/`.smudge`) and
#: `diff.<driver>.textconv` execute too, and are keyed by a driver name
#: the tree chooses in its `.gitattributes`, so no fixed `-c` can name
#: them away. D92 disclosed them as residual on the belief that this
#: package only diffs two commits by name and status. That was false:
#: `worktree_status` runs `git status --short`, which runs a `clean`
#: filter whenever it must re-hash a file (a racy-clean mtime, a fresh
#: checkout), and that is host code execution on any tree that merely
#: exists as a git repository. Demonstrated, not theorised.
#:
#: The fix is not another named key but `attr.tree` (below), which cuts
#: off the selection those drivers depend on: git reads gitattributes
#: from the given tree instead of the worktree, and an empty tree has
#: none, so no driver is ever chosen and neither filter nor textconv
#: nor external diff runs, whatever `.gitattributes` says.
READ_ONLY_GIT_CONFIG = (
    # Housekeeping: do not write (D71).
    "-c", "gc.auto=0",
    "-c", "maintenance.auto=false",
    # Execution: do not run the tree's code (D92).
    "-c", "core.fsmonitor=false",
    "-c", "core.hooksPath=/dev/null",
    "-c", "core.pager=cat",
    "-c", "core.sshCommand=false",
    "-c", "core.alternateRefsCommand=",
    "-c", "diff.external=",
    "-c", "credential.helper=",
    "-c", "protocol.ext.allow=never",
)

#: The empty tree, per object format. `attr.tree` needs an actual tree
#: object of the repository's own format: pointing it at a missing ref
#: silently falls back to the worktree's `.gitattributes` (unsafe), and a
#: hash of the wrong format is ignored the same way. Both are the
#: well-known constants git ships; there is nothing to look up.
_EMPTY_TREE = {
    "sha1": "4b825dc642cb6eb9a060e54bf8d69288fbee4904",
    "sha256": "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321",
}

#: One `git rev-parse` per repository, remembered. Detecting the object
#: format reads no worktree content and consults no gitattributes, so it
#: is safe to run before the `attr.tree` guard is in place.
_OBJECT_FORMAT_CACHE: dict[str, str] = {}


def _attr_tree_config(cwd: Path) -> tuple[str, ...]:
    """`-c attr.tree=<empty tree>` for this repository's object format.

    Returns nothing when the format cannot be determined -- that path is
    not a repository, so there is no `.gitattributes` for a driver to
    hide in, and the git command that follows will fail on its own terms
    rather than silently running unprotected.
    """
    key = str(cwd)
    fmt = _OBJECT_FORMAT_CACHE.get(key)
    if fmt is None:
        try:
            completed = subprocess.run(  # noqa: S603 - argv list, never a shell
                ["git", *READ_ONLY_GIT_CONFIG, "rev-parse", "--show-object-format"],
                cwd=cwd, text=True, capture_output=True,
                timeout=GIT_TIMEOUT_SECONDS, env=git_env(), check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return ()
        fmt = completed.stdout.strip() if completed.returncode == 0 else ""
        _OBJECT_FORMAT_CACHE[key] = fmt
    empty = _EMPTY_TREE.get(fmt)
    return ("-c", f"attr.tree={empty}") if empty else ()


def run_git(args: list[str], cwd: Path, *, strip: bool = True) -> str:
    """Run git and return its stdout. Raises if it does not succeed.

    The strict default is the point: see the module docstring.

    `strip=False` is for the one caller that reads *content* rather than
    an answer. Every other command here returns a path, a hash or a
    status word, where surrounding whitespace is noise — but stripping a
    file blob deletes its leading blank lines, and every line number
    computed from it is then wrong by however many were removed. A hook
    that reports the right finding at the wrong line sends its reader to
    the wrong place.

    Decoding replaces what it cannot read rather than raising, matching
    what `source.read_lines` already does for files on disk: a Latin-1
    source file is measured by the repository scan, so it must not crash
    the pre-commit scan. Everywhere else this reads git's own output,
    which is ASCII, so nothing else is affected.
    """
    try:
        completed = subprocess.run(  # noqa: S603 - argv list, never a shell
            ["git", *READ_ONLY_GIT_CONFIG, *_attr_tree_config(cwd), *args],
            cwd=cwd,
            text=True,
            errors="replace",
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            env=git_env(),
            check=False,
        )
    except subprocess.TimeoutExpired as expired:
        raise GitCommandFailed(
            f"git {args[0] if args else ''} timed out after "
            f"{GIT_TIMEOUT_SECONDS}s"
        ) from expired
    except OSError as unavailable:
        raise GitCommandFailed(f"git could not be run: {unavailable}") from unavailable

    if completed.returncode != 0:
        raise GitCommandFailed(
            f"git {args[0] if args else ''} exited {completed.returncode}"
        )
    return completed.stdout.strip() if strip else completed.stdout


def probe_git(args: list[str], cwd: Path) -> str:
    """Run git where a non-zero exit is an answer, not a fault.

    Only for questions whose negative case *is* a failing git command —
    "is this a repository at all". Everywhere else a failure that reads
    as an empty answer is the D37 defect.
    """
    try:
        return run_git(args, cwd)
    except GitCommandFailed:
        return ""


def ignored_untracked_paths(root: Path) -> set[str]:
    """Paths the repository's own `.gitignore` files exclude and git does not track (D175).

    A build writes `target/`, `out/` or `bin/` into the working tree, and the
    repository's `.gitignore` is where it says those are not its source.
    That is evidence the repository provides, so ADR 010 can act on it where
    a list of directory names cannot.

    Only the per-directory `.gitignore` files are read. `--exclude-standard`
    would also honour `.git/info/exclude` and the user's `core.excludesFile`,
    which differ by machine — the same commit would then score differently
    on two laptops (P1). A tracked file matched by an ignore rule is not
    listed, because git tracks it, and an untracked file that is *not*
    ignored stays in: that is uncommitted work, which D56 keeps visible.

    Directories come back with a trailing slash, which is stripped. A tree
    git cannot read — not a repository, git absent — yields nothing, which
    is the absence of evidence rather than a verdict.
    """
    try:
        output = run_git(
            ["ls-files", "--others", "--ignored",
             "--exclude-per-directory=.gitignore", "--directory", "-z"],
            root, strip=False,
        )
    except GitCommandFailed:
        return set()
    return {entry.rstrip("/") for entry in output.split("\0") if entry.strip("/")}


def changed_paths(root: Path, revspec: str, *, both_names: bool = False) -> set[str]:
    """Paths touched by `revspec`, as forward-slash relative strings.

    `--` terminates the revision list so nothing after it can be read as
    a path or an option, and the revspec is validated before it is
    handed over at all.
    """
    if both_names:
        output = run_git(
            ["diff", "--relative", "--name-only", "--no-renames", "-z", validate_revspec(revspec), "--"],
            root, strip=False,
        )
        return set(output.split("\0")) - {""}
    output = run_git(["diff", "--name-only", validate_revspec(revspec), "--"], root)
    if not output:
        return set()
    return {line.strip().replace(os.sep, "/") for line in output.splitlines() if line.strip()}


def added_lines(root: Path, revspec: str, *, relative: bool = False) -> dict[str, list[tuple[int, str]]]:
    """Lines a revspec *adds*, per path, as (line number, text).

    Added lines only. A suppression that was already in the tree is not
    evidence about this change, and reading whole files instead of the diff
    would report a decade of accumulated `# noqa` as though this agent had
    just written them.

    `--unified=0` keeps context lines out, so every `+` is genuinely new.
    The revspec is validated and `--` terminates the revision list, as in
    `changed_paths`: nothing after it can be read as a path or an option.
    """
    # `--no-ext-diff` is load-bearing, not defensive. The read-only config
    # this module runs under neutralises `diff.external`, which costs
    # nothing for `--name-only` because no diff is produced — and kills a
    # content diff outright, because git then tries to execute the empty
    # string: "cannot run : No such file or directory".
    scope = ["--relative"] if relative else []
    output = run_git(
        ["diff", *scope, "--no-ext-diff", "--unified=0", validate_revspec(revspec), "--"], root
    )
    return _added_from_diff(output)


def removed_lines(root: Path, revspec: str) -> dict[str, list[tuple[int, str]]]:
    """Lines a revspec *removes*, per path, as (old line number, text).

    The other half of the diff, for the one question added lines cannot
    answer: did the change delete an assertion and put nothing in its
    place (Decision 12). Same reader, same guards, as `added_lines`.
    """
    output = run_git(
        ["diff", "--no-ext-diff", "--unified=0", validate_revspec(revspec), "--"], root
    )
    return _removed_from_diff(output)


def _added_from_diff(output: str) -> dict[str, list[tuple[int, str]]]:
    """Parse `--unified=0` diff text into added lines per path.

    Shared by the revspec and staged readers so the two cannot drift: a
    hunk-header bug fixed in one copy and not the other is how a
    suppression check starts reporting the wrong line numbers on one door
    only.
    """
    return _lines_from_diff(output, "+")


def _removed_from_diff(output: str) -> dict[str, list[tuple[int, str]]]:
    """Parse `--unified=0` diff text into removed lines per path."""
    return _lines_from_diff(output, "-")


def _diff_path(line: str) -> str:
    """The path in a `--- a/x` or `+++ b/x` header, forward-slashed.

    Git quotes a path holding a space, a quote, a backslash or a non-ASCII
    byte (`--- "a/my test.py"`, octal escapes for the bytes), and a reader
    that expected the bare form dropped the file entirely, so `clean` never
    saw it (audit, 2026-09-28). `/dev/null` names no file.
    """
    raw = line[4:].strip()
    if raw.startswith('"') and raw.endswith('"') and len(raw) >= 2:
        raw = _unquote_c(raw[1:-1])
    if raw[:2] not in ("a/", "b/"):
        return ""
    return "/".join(raw[2:].split(os.sep))


def _unquote_c(quoted: str) -> str:
    """Undo git's C-style quoting: `\\"`, `\\\\`, `\\t`, `\\n` and octal bytes."""
    as_bytes = quoted.encode("latin-1", "backslashreplace").decode("unicode_escape").encode("latin-1")
    return as_bytes.decode("utf-8", "replace")


def _lines_from_diff(output: str, sign: str) -> dict[str, list[tuple[int, str]]]:
    """Added (`+`) or removed (`-`) lines per path, as (line number, text).

    Two rules keep a hunk's content from being read as structure (audit,
    2026-09-27). **Headers only count before a file's first `@@`**: inside
    a hunk, `--- a/x` is a removed line reading `-- a/x`. And **every line
    is keyed by the file's new name** — a rename moves `--- a/old` to
    `+++ b/new`, and keying removed lines by the old name read a changed
    assertion in a renamed test as a deleted one. A deleted file keeps its
    old name, because it has no new one.
    """
    lines: dict[str, list[tuple[int, str]]] = {}
    path = ""
    in_header = False
    line_number = 0
    for line in output.splitlines():
        if line.startswith("diff --git "):
            in_header, path = True, ""
        elif in_header and line.startswith(("--- ", "+++ ")):
            path = _header_path(line, path)
        elif line.startswith("@@"):
            in_header, line_number = False, _hunk_start(line, sign)
        elif not in_header and line.startswith(sign):
            if path:
                lines.setdefault(path, []).append((line_number, line[1:]))
            line_number += 1
    return lines


def _header_path(line: str, current: str) -> str:
    """The path a `---`/`+++` header names, keyed by the file's new name.

    `--- a/x` sets the old name, `+++ b/y` replaces it with the new one,
    and `+++ /dev/null` — a deleted file — keeps the old one.
    """
    if line.startswith("--- "):
        return _diff_path(line)
    return _diff_path(line) or current


def _hunk_start(line: str, sign: str) -> int:
    """First line number of one side of `@@ -old,count +new,count @@`."""
    side = line.split(sign, 1)[1].split(" ", 1)[0] if sign in line else ""
    start_at = side.split(",", 1)[0]
    return int(start_at) if start_at.isdigit() else 0


def staged_paths(root: Path) -> set[str]:
    """Paths the index will commit, as forward-slash relative strings.

    `--cached` is the whole point: a pre-commit check must measure what
    is *about to be committed*, which is not what is on disk. A developer
    who stages half a file with `git add -p` and keeps editing has a
    working tree the commit will not contain, and a hook that reads the
    tree passes content it never saw.

    `--diff-filter=ACMR` drops deletions — there is nothing to measure in
    a file that will not exist — and keeps additions, copies,
    modifications and renames. A rename reports its *new* path, which is
    the one the commit will carry.
    """
    output = run_git(
        ["diff", "--cached", "--name-only", "--diff-filter=ACMR", "--"], root
    )
    return {
        line.strip().replace(os.sep, "/")
        for line in output.splitlines() if line.strip()
    }


def staged_blob(root: Path, rel: str) -> str:
    """The content the index holds for one path.

    Read from the object database rather than the filesystem, for the
    reason `staged_paths` exists at all. `:<path>` is git's syntax for
    "this path, as staged"; the leading colon also keeps a path that
    begins with a dash from being read as an option.

    Undecodable bytes come back replaced rather than raising: a binary
    file staged with a source extension is somebody's mistake, not a
    reason for the hook to crash on their commit.

    Unstripped, and that is not a detail. This is the only caller here
    reading content rather than an answer, and stripping would delete a
    file's leading blank lines — after which every declaration in it is
    reported one line too high for each one removed.
    """
    return run_git(["show", f":{rel}"], root, strip=False)


def staged_added_lines(root: Path) -> dict[str, list[tuple[int, str]]]:
    """Lines the index *adds*, per path, as (line number, text).

    The staged twin of `added_lines`, and it exists for the same reason:
    a suppression already in the tree is not evidence about this change.
    Reading whole files would report a decade of accumulated `# noqa` as
    though this commit had just written them.

    `--unified=0` keeps context lines out, so every `+` is genuinely new,
    and `--no-ext-diff` is load-bearing exactly as it is in `added_lines`.
    """
    output = run_git(
        ["diff", "--cached", "--no-ext-diff", "--unified=0", "--"], root
    )
    return _added_from_diff(output)


def worktree_status(root: Path) -> str | None:
    """Porcelain status, or `None` when git cannot answer.

    `None` is not "clean". A gate that requires a clean worktree was
    reading a failed `git status` as an empty status and passing, so a
    plain directory satisfied `require_clean_worktree` — the negative
    answer there is "this is not a worktree", which is not the same
    claim and must not be allowed to stand in for it (D37).
    """
    try:
        return run_git(["status", "--short"], root)
    except GitCommandFailed:
        return None


def tracked_state(root: Path) -> dict[str, str] | None:
    """Each tracked file that differs from HEAD, by a hash of its diff.

    None when `root` is not a git work tree: there is nothing to compare
    against, so nothing is claimed.
    """
    if not probe_git(["rev-parse", "--is-inside-work-tree"], root):
        return None
    try:
        diff = run_git(["diff", "HEAD", "--no-ext-diff", "--binary"], root, strip=False)
    except GitCommandFailed:
        return None
    state: dict[str, str] = {}
    for block in ("\n" + diff).removesuffix("\n").split("\ndiff --git "):
        if not block.strip():
            continue
        header = block.split("\n", 1)[0]
        name = header.split(" b/", 1)[-1]
        state[name] = hashlib.sha256(block.encode("utf-8", "replace")).hexdigest()
    return state


def changed_tracked_paths(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """The paths whose `tracked_state` entry differs between two snapshots."""
    return sorted(path for path in set(before) | set(after)
                  if before.get(path) != after.get(path))

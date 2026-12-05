"""No test switches accounts on one client (field audit 2026-11-24, D239).

A repository with accounts, user data kept on the device, and a sync that
uploads that data can leak one account's records to the next person who signs
in on the same browser or phone. Server tests with two bearer tokens never
touch the device store, so a suite can be thorough and still never run the
client with a second account. Where all three preconditions hold and no test
file switches accounts on the client, the missing test is reported.

Every signal is a grep, so this names a likely gap rather than proving one.
Reported only. Nothing here reaches `score_report` or a gate: the block is
attached after the score is sealed, on ADR 003's terms for findings whose
precision is unmeasured.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ._metrics_types import is_test_path
from .source import SourceIndex

CHECK = "no-client-account-switch"
MESSAGE = ("No test switches accounts on one client: "
           "user data held on the device is untested across sign-out")
REMEDIATION = ("Add a two-account device test: A signs in and writes, A signs out, B signs in. "
               "Assert that B's views show nothing of A's and that B's sync sends nothing of A's. "
               "Add a variant with an unsynced edit by A, and one with data written while signed out.")

_SIGN_IN = re.compile(r"(?:[sS]ign[_-]?[iI]n|[lL]og[_-]?[iI]n)(?![a-z])")
_SIGN_OUT = re.compile(r"(?:[sS]ign[_-]?[oO]ut|[lL]og[_-]?[oO]ut)(?![a-z])")
_SWITCH = re.compile(r"[sS]witch[_-]?(?:[aA]ccount|[uU]ser)(?![a-z])")
#: Device storage. Room and SwiftData annotations count only beside their
#: import, so a server's JPA `@Entity` is not read as a device store.
_STORE = re.compile(r"\b(?:indexedDB|localStorage|Dexie|UserDefaults|RoomDatabase)\b")
_FRAMEWORK_STORE = ((re.compile(r"@Model\b"), "import SwiftData"),
                    (re.compile(r"@(?:Entity|Dao)\b"), "androidx.room"))
#: `auth` only as a word or a known compound: a bare substring read
#: `localStorage.setItem("author", …)` as a credential store.
_CREDENTIAL = re.compile(r"token|session|\bauth(?:entication|orization|state|header)?(?![a-z])"
                         r"|credential|jwt|cookie|password", re.IGNORECASE)
_UPLOAD = re.compile(r"""method\s*:\s*["'](?:POST|PUT)["']|httpMethod\s*=\s*"(?:POST|PUT)"|"""
                     r"""\b(?:axios|http|api|client|request)\.(?:post|put)\(""")
_STORE_READ = re.compile(r"localStorage\.getItem\(|\.getAll\(|\.toArray\(|FetchDescriptor|"
                         r"modelContext\.fetch|UserDefaults\b.*\b(?:object|data|string|array)\(forKey")
_IDENTITY_PAIRS = tuple((re.compile(rf"\b{a}(?![a-z])", re.IGNORECASE), re.compile(rf"\b{b}(?![a-z])", re.IGNORECASE))
                        for a, b in ((r"account[_-]?a", r"account[_-]?b"),
                                     (r"user[_-]?a", r"user[_-]?b"),
                                     ("alice", "bob")))
_ASSERTION = re.compile(r"\bexpect\(|\bassert|XCTAssert|#expect")
_IMPORT = re.compile(r"\bimport\b|\brequire\(|\bfrom\b")


def _store_lines(lines: list[str]) -> list[str]:
    """The lines of one file that use device storage."""
    text = "\n".join(lines)
    patterns = [_STORE, *(pattern for pattern, needed in _FRAMEWORK_STORE if needed in text)]
    return [line for line in lines if any(pattern.search(line) for pattern in patterns)]


class _Tree:
    """The production files that carry each precondition, read once."""

    def __init__(self, root: Path, files: list[Path], source: SourceIndex) -> None:
        self.sign_in = self.sign_out = False
        self.content_stores: list[str] = []
        self.credential_stores: list[str] = []
        self.uploads: list[str] = []
        self.reads_store = False
        self.tests: list[tuple[str, list[str]]] = []
        for path in sorted(files):
            rel = path.relative_to(root).as_posix()
            lines = source.lines(path)
            if is_test_path(rel):
                self.tests.append((rel, lines))
            else:
                self._read(rel, lines)

    def _read(self, rel: str, lines: list[str]) -> None:
        text = "\n".join(lines)
        self.sign_in = self.sign_in or bool(_SIGN_IN.search(text))
        self.sign_out = self.sign_out or bool(_SIGN_OUT.search(text))
        stored = _store_lines(lines)
        if stored:
            content = any(not _CREDENTIAL.search(line) for line in stored)
            (self.content_stores if content else self.credential_stores).append(rel)
        # The upload and the store read are recorded apart: a client keeps
        # its store in one module and its sync in another as often as not,
        # and requiring both in one file missed that shape entirely.
        if _UPLOAD.search(text):
            self.uploads.append(rel)
        self.reads_store = self.reads_store or bool(_STORE_READ.search(text))

    @property
    def sync(self) -> list[str]:
        """The files that upload, once anything on the client reads the device store."""
        return self.uploads if self.reads_store else []

    def stores(self) -> list[str]:
        return self.content_stores or self.credential_stores

    def applies(self) -> bool:
        return self.sign_in and self.sign_out and bool(self.stores()) and bool(self.sync)


def _module_names(paths: list[str]) -> list[re.Pattern[str]]:
    """How a test names a store or sync file it imports.

    `web/src/store.js` is `src/store` from elsewhere in the tree and
    `./store.js` from beside it, so the file's stem ending a quoted import
    path counts, with or without its extension.
    """
    return [re.compile(rf"""[/'"]{re.escape(Path(rel).stem)}(?:\.\w+)?['"]""") for rel in paths]


def _imports_a_module(lines: list[str], modules: list[re.Pattern[str]]) -> bool:
    return any(module.search(line) for line in lines if _IMPORT.search(line) for module in modules)


def _switches_accounts(lines: list[str], modules: list[re.Pattern[str]]) -> bool:
    """One client test: two identities, a sign-out, an assertion, and the device."""
    text = "\n".join(lines)
    two_identities = any(a.search(text) and b.search(text) for a, b in _IDENTITY_PAIRS)
    signs_out = bool(_SIGN_OUT.search(text) or _SWITCH.search(text))
    touches_device = bool(_store_lines(lines)) or _imports_a_module(lines, modules)
    return two_identities and signs_out and touches_device and bool(_ASSERTION.search(text))


def account_switch(root: Path, files: list[Path], source: SourceIndex) -> dict[str, Any]:
    """The report block: one finding when the preconditions hold and no test switches accounts."""
    tree = _Tree(root, files, source)
    if not tree.applies():
        return {"findings": []}
    modules = _module_names(tree.stores() + tree.sync)
    if any(_switches_accounts(lines, modules) for _rel, lines in tree.tests):
        return {"findings": []}
    return {"findings": [{
        "check": CHECK,
        "message": MESSAGE,
        "severity": "high" if tree.content_stores else "medium",
        "paths": sorted(set(tree.stores() + tree.sync)),
        "remediation": REMEDIATION,
    }]}

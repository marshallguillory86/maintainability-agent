"""Which files are tests, and which suffixes are source code at all.

Split out of ``_metrics_types`` when that module crossed this project's own
file-length warn line. The two answers belong together: both decide what
population a file joins before anything about it is counted, and every
module that asks one of them is deciding the same thing. ``_metrics_types``
re-exports all three names, so no importer needs to know the boundary.
"""
from __future__ import annotations

#: Directory names that hold tests wherever they appear, matched as a
#: whole path segment and never a substring — `src/attestation/` is not
#: test code. `_discovery` reads this list too, plus the one name it
#: declares for itself (`DISCOVERY_ONLY_TEST_DIRECTORIES`).
#:
#: `acceptance` and `e2e` joined in 3.9.1, after a private application's sixty
#: behaviour suites under `acceptance/` were graded as production: most
#: of its duplication and oversized files, and 106 production files
#: reported unpaired while those suites covered them at 98%. Only those
#: two, decided 2026-09-27: `cypress` and `playwright` are production
#: code in their own projects and microsoft/playwright is in the
#: calibration corpus, and `integration` and `features` are ordinary
#: production package names. Reading production as test flatters the
#: grade, and re-measuring a corpus repository belongs to a
#: recalibration, not a patch release.
TEST_DIRECTORY_NAMES = frozenset({
    "tests", "test", "__tests__", "spec", "specs", "acceptance", "e2e",
})


def is_test_path(rel: str) -> bool:
    """Identify test files by conventional path/name shape.

    Lives in the foundation layer because *both* tiers need it and they
    sit on opposite sides of the graph: the built-in scanners split
    production from test code before counting, and `_pressures` must make
    the identical split on analyzer measurements or the two numbers are
    computed over different populations. Importing it upward from
    `metrics` would have put a scanner in the scoring layer's
    dependencies, which `test_scoring_never_imports_scanners_or_assembly`
    correctly refused.

    Used so test-code pressure is reported separately and excluded from
    `testability` / `analyzability` scoring: growing a test file should
    not lower the score of how testable the production code is.
    """
    normalized = rel.replace("\\", "/").lower()
    parts = normalized.split("/")
    if any(segment in TEST_DIRECTORY_NAMES for segment in parts[:-1]):
        return True
    if _is_swift_test_path(rel.replace("\\", "/")):
        return True
    name = parts[-1]
    if name.startswith(("test_", "test.")):
        return True
    # pFUnit source is test source by definition: a `.pf` file exists to
    # be preprocessed into a test suite and holds nothing else.
    if name.endswith(".pf"):
        return True
    stem = name.rsplit(".", 1)[0]
    return stem.endswith(("_test", ".test", ".spec", "_spec"))


def _is_swift_test_path(rel: str) -> bool:
    """Xcode's and XCTest's conventions, which the lower-cased rules above cannot see.

    A test target is a folder named for the app and ending in a capitalised `Tests` (`MaccyTests/`,
    `Bible ReaderTests/`, `FooUITests/`), and a test file is `FooTests.swift` or `FooTest.swift`.
    Both are matched on the original case and on `.swift` files only: `Contest.swift` and `Latest.swift`
    end in a lower-case `test`, and a folder of Python files called `ApiTests/` is not an Xcode target.
    Found when 138 test files of an iOS app were graded as production (2026-11-25).
    """
    parts = rel.split("/")
    name = parts[-1]
    if not name.endswith(".swift"):
        return False
    stem = name[: -len(".swift")]
    if any(len(stem) > len(suffix) and stem.endswith(suffix) for suffix in _SWIFT_TEST_SUFFIXES):
        return True
    return any(len(segment) > len("Tests") and segment.endswith("Tests") for segment in parts[:-1])


_SWIFT_TEST_SUFFIXES = ("Tests", "Test")


# Every file extension this project recognises as source code, and the
# language it belongs to. Wider on purpose than `include_extensions`: the
# point is to notice code the scan is *not* configured to read, which
# cannot be done from the include list alone.
#
# The validation sample is why this exists. curl reported 4.3 from its
# Markdown and Python test scripts while 20,547 declarations of C went
# unopened; gson withheld its score citing "below the calibration floor"
# while holding 9,639 unread Java declarations. A score computed from a
# minority of a repository is a false report about the repository, and it
# is false in the flattering direction — documentation and scripts are
# simpler than the code they describe.
KNOWN_SOURCE_SUFFIXES: dict[str, str] = {
    ".py": "Python", ".pyi": "Python",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".scala": "Scala",
    ".c": "C", ".h": "C", ".cc": "C++", ".cpp": "C++", ".cxx": "C++",
    ".hh": "C++", ".hpp": "C++", ".hxx": "C++",
    ".cs": "C#", ".fs": "F#", ".vb": "Visual Basic",
    ".go": "Go", ".rs": "Rust", ".swift": "Swift", ".m": "Objective-C", ".mm": "Objective-C",
    ".rb": "Ruby", ".php": "PHP", ".pl": "Perl", ".pm": "Perl",
    ".lua": "Lua", ".r": "R", ".jl": "Julia", ".dart": "Dart",
    ".ex": "Elixir", ".exs": "Elixir", ".erl": "Erlang", ".hrl": "Erlang",
    ".hs": "Haskell", ".ml": "OCaml", ".mli": "OCaml", ".clj": "Clojure", ".cljs": "Clojure",
    ".f": "Fortran", ".f90": "Fortran", ".f95": "Fortran", ".f03": "Fortran",
    ".for": "Fortran", ".ftn": "Fortran", ".f08": "Fortran",
    ".F": "Fortran", ".FOR": "Fortran", ".FTN": "Fortran",
    # A capital F means "run the C preprocessor first". Suffixes are
    # matched case-sensitively everywhere here, so the two spellings
    # are two entries or half of real Fortran is invisible.
    ".F90": "Fortran", ".F95": "Fortran", ".F03": "Fortran", ".F08": "Fortran",
    # COBOL, in both spellings. `.cpy` is a copybook — DATA DIVISION
    # text with no PROCEDURE DIVISION — and is still COBOL source.
    ".cbl": "COBOL", ".cob": "COBOL", ".cpy": "COBOL",
    ".CBL": "COBOL", ".COB": "COBOL", ".CPY": "COBOL",
    # pFUnit test source: free-form Fortran plus `@test` directives.
    ".pf": "Fortran",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".ps1": "PowerShell",
    ".sql": "SQL", ".groovy": "Groovy", ".vue": "Vue", ".svelte": "Svelte",
    ".zig": "Zig", ".nim": "Nim", ".cr": "Crystal", ".d": "D", ".ada": "Ada", ".adb": "Ada",
}

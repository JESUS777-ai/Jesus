#!/usr/bin/env python3
"""Trusted unittest launcher for candidate code inside a disposable sandbox.

Candidate tests ARE executed by this program. Run only inside the documented
ephemeral, network-disabled container; never on the Actions host.
"""
from __future__ import annotations

import argparse
import contextlib
import os
import stat
import sys
import unittest
from pathlib import Path

MAX_TEST_FILES = 500
MAX_TEST_FILE_BYTES = 1_000_000


def validate_tests(root: Path) -> Path:
    tests = root / "tests"
    if not root.is_dir() or tests.is_symlink() or not tests.is_dir():
        raise ValueError("candidate must contain a real, non-symlink tests/ directory")

    count = 0
    for current, dirs, names in os.walk(tests, followlinks=False):
        base = Path(current)
        for name in list(dirs):
            if (base / name).is_symlink():
                raise ValueError(f"symlink directory is not allowed: {(base / name).relative_to(root)}")
        for name in names:
            path = base / name
            if path.is_symlink():
                raise ValueError(f"symlink file is not allowed: {path.relative_to(root)}")
            if name.startswith("test_") and name.endswith(".py"):
                file_stat = path.stat()
                if not stat.S_ISREG(file_stat.st_mode):
                    raise ValueError(f"test path is not a regular file: {path.relative_to(root)}")
                count += 1
                if count > MAX_TEST_FILES:
                    raise ValueError(f"more than {MAX_TEST_FILES} test files")
                if file_stat.st_size > MAX_TEST_FILE_BYTES:
                    raise ValueError(f"test file exceeds {MAX_TEST_FILE_BYTES} bytes: {path.relative_to(root)}")
    if count == 0:
        raise ValueError("no tests/test_*.py files found")
    return tests


class BoundedOutput:
    """Limit Python-level test output while preserving a writable text stream."""
    encoding = "utf-8"

    def __init__(self, limit: int = 64_000):
        self.limit = limit
        self.parts: list[str] = []
        self.size = 0
        self.truncated = False

    def write(self, value: str) -> int:
        text = str(value)
        remaining = self.limit - self.size
        if remaining > 0:
            piece = text[:remaining]
            self.parts.append(piece)
            self.size += len(piece)
        if len(text) > max(remaining, 0):
            self.truncated = True
        return len(text)

    def flush(self) -> None:
        return None

    def getvalue(self) -> str:
        result = "".join(self.parts)
        return result + ("\n[output truncated by trusted runner]\n" if self.truncated else "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate")
    args = parser.parse_args()
    root = Path(args.candidate).resolve()

    try:
        tests = validate_tests(root)
    except (OSError, ValueError) as exc:
        print(f"sandbox preflight failed: {exc}", file=sys.stderr)
        return 2

    # Candidate imports and tests execute from this point onward. This script
    # is trusted and mounted read-only; candidate files are mounted read-only.
    sys.path.insert(0, str(root))
    output = BoundedOutput()
    suite = unittest.defaultTestLoader.discover(
        start_dir=str(tests),
        pattern="test_*.py",
        top_level_dir=str(tests),
    )
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)

    print(output.getvalue(), end="")
    print(f"\nSANDBOX_RESULT tests_run={result.testsRun} failures={len(result.failures)} errors={len(result.errors)}")
    if result.testsRun == 0:
        print("sandbox test failure: unittest discovery found zero runnable tests", file=sys.stderr)
        return 2
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())

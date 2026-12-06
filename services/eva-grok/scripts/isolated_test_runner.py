#!/usr/bin/env python3
"""Trusted pytest launcher for candidate code inside a disposable sandbox.

Candidate tests ARE executed by this program. Run only inside the documented
ephemeral, network-disabled container; never on the Actions host.
"""
from __future__ import annotations

import argparse
import contextlib
import os
import stat
import sys
from pathlib import Path

MAX_TEST_FILES = 500
MAX_TEST_FILE_BYTES = 1_000_000


def validate_tests(service_root: Path) -> Path:
    tests = service_root / "tests"
    if not service_root.is_dir() or tests.is_symlink() or not tests.is_dir():
        raise ValueError("candidate must contain a real, non-symlink services/eva-grok/tests/ directory")

    count = 0
    for current, dirs, names in os.walk(tests, followlinks=False):
        base = Path(current)
        for name in list(dirs):
            path = base / name
            if path.is_symlink():
                raise ValueError(f"symlink directory is not allowed: {path.relative_to(service_root)}")
        for name in names:
            path = base / name
            if path.is_symlink():
                raise ValueError(f"symlink file is not allowed: {path.relative_to(service_root)}")
            if name.startswith("test_") and name.endswith(".py"):
                file_stat = path.stat()
                if not stat.S_ISREG(file_stat.st_mode):
                    raise ValueError(f"test path is not a regular file: {path.relative_to(service_root)}")
                count += 1
                if count > MAX_TEST_FILES:
                    raise ValueError(f"more than {MAX_TEST_FILES} test files")
                if file_stat.st_size > MAX_TEST_FILE_BYTES:
                    raise ValueError(f"test file exceeds {MAX_TEST_FILE_BYTES} bytes: {path.relative_to(service_root)}")
    if count == 0:
        raise ValueError("no services/eva-grok/tests/test_*.py files found")
    return tests


class BoundedOutput:
    """Limit Python-level pytest output while preserving a writable text stream."""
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

    def isatty(self) -> bool:
        return False

    def getvalue(self) -> str:
        result = "".join(self.parts)
        return result + ("\n[output truncated by trusted runner]\n" if self.truncated else "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate_service")
    args = parser.parse_args()
    service_root = Path(args.candidate_service).resolve()

    try:
        tests = validate_tests(service_root)
    except (OSError, ValueError) as exc:
        print(f"sandbox preflight failed: {exc}", file=sys.stderr)
        return 2

    # Candidate imports and tests execute from this point onward. The trusted
    # launcher is mounted read-only; candidate files are mounted read-only.
    sys.path.insert(0, str(service_root))
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"

    try:
        import pytest
    except Exception as exc:
        print(f"sandbox runner dependency failure: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    output = BoundedOutput()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        exit_code = int(pytest.main([
            "-q",
            "--disable-warnings",
            "-p", "no:cacheprovider",
            str(tests),
        ]))

    print(output.getvalue(), end="")
    print(f"\nSANDBOX_RESULT pytest_exit_code={exit_code}")
    return 0 if exit_code == 0 else (2 if exit_code == 5 else 1)


if __name__ == "__main__":
    raise SystemExit(main())

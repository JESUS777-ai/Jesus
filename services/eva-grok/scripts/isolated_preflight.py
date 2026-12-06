#!/usr/bin/env python3
"""Non-executing preflight for untrusted tool implementation candidates.

This program compiles Python source to bytecode objects without executing it.
It does not import candidate modules, install dependencies, invoke build hooks,
or run candidate tests. It is intentionally a preflight gate, not an executor.
"""
from __future__ import annotations

import argparse
import ast
import os
import sys
from pathlib import Path

MAX_FILES = 2_000
MAX_FILE_BYTES = 2_000_000
IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", "build"}


def python_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for current, dirs, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        dirs[:] = [
            name for name in dirs
            if name not in IGNORED_DIRS
            and not (current_path / name).is_symlink()
        ]
        for name in names:
            if not name.endswith(".py"):
                continue
            files.append(current_path / name)
            if len(files) > MAX_FILES:
                raise ValueError(f"candidate contains more than {MAX_FILES} Python files")
    return sorted(files)


def inspect_candidate(root: Path) -> list[str]:
    if not root.exists() or not root.is_dir():
        raise ValueError("candidate path must be an existing directory")

    findings: list[str] = []
    for path in python_files(root):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            findings.append(f"{relative}: symbolic links are not allowed")
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            findings.append(f"{relative}: exceeds {MAX_FILE_BYTES} byte limit")
            continue
        raw = path.read_bytes()
        if len(raw) > MAX_FILE_BYTES:
            findings.append(f"{relative}: exceeds {MAX_FILE_BYTES} byte limit")
            continue
        try:
            source = raw.decode("utf-8")
            # Parse only: compile() does not execute candidate code or import modules.
            compile(source, relative, "exec", dont_inherit=True)
            ast.parse(source, filename=relative)
        except (UnicodeDecodeError, SyntaxError) as exc:
            findings.append(f"{relative}: {exc}")
    return findings


def self_test() -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "valid.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        assert inspect_candidate(root) == []

        (root / "invalid.py").write_text("def broken(:\n", encoding="utf-8")
        assert any("invalid.py" in item for item in inspect_candidate(root))

        ignored = root / "node_modules"
        ignored.mkdir()
        (ignored / "ignored.py").write_text("def also_broken(:\n", encoding="utf-8")
        assert not any("ignored.py" in item for item in inspect_candidate(root))

        oversized = root / "oversized.py"
        oversized.write_bytes(b"#" * (MAX_FILE_BYTES + 1))
        assert any("oversized.py" in item for item in inspect_candidate(root))

        try:
            (root / "linked.py").symlink_to(root / "valid.py")
        except (NotImplementedError, OSError):
            pass
        else:
            assert any("linked.py" in item for item in inspect_candidate(root))

        many = root / "many"
        many.mkdir()
        for index in range(MAX_FILES + 1):
            (many / f"{index}.py").touch()
        try:
            python_files(many)
        except ValueError:
            pass
        else:
            raise AssertionError("file-count limit was not enforced")

    print("preflight self-test: PASS")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", nargs="?")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if not args.candidate:
        parser.error("candidate directory is required unless --self-test is used")

    try:
        findings = inspect_candidate(Path(args.candidate).resolve())
    except (OSError, ValueError) as exc:
        print(f"preflight error: {exc}", file=sys.stderr)
        return 2

    if findings:
        for finding in findings:
            print(f"FAIL: {finding}", file=sys.stderr)
        return 1

    print("preflight: PASS (Python syntax only; candidate code was not executed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

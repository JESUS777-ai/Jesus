# Ephemeral tool test sandbox

This is the next stage after the non-executing syntax preflight. Unlike preflight,
this workflow **executes candidate test code**. It is manual-only and must be
reviewed before each use.

## Execution boundary

- A fresh GitHub-hosted runner is allocated for the job and discarded afterward.
- The candidate checkout is mounted read-only into a container; the trusted
  launcher is checked out separately from `main`.
- The container has no network, no production or provider credentials, no
  GitHub write permission, no Docker socket, and no writable host mounts.
- The root filesystem is read-only; only a bounded `/tmp` tmpfs is writable.
- Linux capabilities are dropped, no-new-privileges is enabled, the process
  count, memory, CPU, open files, file size, and wall-clock time are limited.
- The Python base image is pinned by digest.
- Only `tests/test_*.py` files are discovered. The trusted launcher bounds
  ordinary Python test output and rejects symlinks, excessive test counts,
  and oversized test files.

## What is executed

The trusted launcher uses Python's standard-library `unittest` discovery.
Candidate test modules and anything they import are untrusted executable code.
This first version does not install dependencies, run package managers, run
build hooks, or execute arbitrary user-supplied shell commands. Candidates
must use the standard library and have a `tests/` directory containing
`test_*.py` tests.

## Important limitations

Docker containers share the host Linux kernel. Container flags reduce access
and blast radius, but this is **not escape-proof isolation** and must not be
described as equivalent to Firecracker, a dedicated disposable VM, or a
hardened microVM service. The outer GitHub-hosted runner is ephemeral, and
the container receives no secrets, but a kernel vulnerability could still
cross the container boundary. For higher-risk or public multi-tenant execution,
move this stage to a dedicated microVM service (e.g. Firecracker/gVisor-backed)
before accepting arbitrary external submissions.

A passing test run is evidence only that this limited test suite passed in
this environment. It does not establish correctness, security, or permission
to install. A separate owner decision and a separately implemented
least-privilege integration are required. No automatic promotion occurs.

## Run

Open GitHub Actions → Ephemeral tool test sandbox → Run workflow and provide
the candidate branch, tag, or commit SHA. Do not add secrets to this workflow.

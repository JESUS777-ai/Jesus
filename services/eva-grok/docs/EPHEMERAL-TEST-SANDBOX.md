# Ephemeral tool test sandbox

This is the execution stage after the non-executing syntax preflight. It is
manual-only. Unlike preflight, this workflow **executes candidate test code**.

## Execution boundary

- A fresh GitHub-hosted runner is allocated for the job and discarded afterward.
- Candidate source is checked out separately and mounted read-only into the test container.
- The trusted runner and Dockerfile come from `main`; candidate source is not copied
  into the image and is never run during image construction.
- The trusted image installs Eva-Grok's declared requirements and pinned pytest
  before candidate code is introduced. Image construction has network access for
  dependency installation; the actual candidate test container has no network.
- The test container has no production/provider credentials, no GitHub write
  permission, no Docker socket, and no writable host mounts.
- Its root filesystem is read-only; only a bounded `/tmp` tmpfs is writable.
- Linux capabilities are dropped, no-new-privileges is enabled, and process count,
  memory, CPU, open files, file size, wall-clock time, and captured output are limited.
- Candidate test files are limited to 500 files and 1 MB each; symlinks and
  non-regular test files are rejected.

## What is executed

The trusted launcher uses pytest to discover and execute
`services/eva-grok/tests/test_*.py`. Candidate test modules and anything they
import are untrusted executable code. Pytest plugin auto-loading is disabled.
The workflow does not install candidate dependencies, run candidate package
managers or build hooks, or execute arbitrary user-supplied shell commands.

The test image is built from the trusted `main` checkout using the application's
declared dependency ranges plus pinned pytest 8.3.5. The application dependency
ranges are not a fully hash-locked supply chain; this sandbox is a controlled
test boundary, not a reproducible-build or dependency-integrity guarantee.

## Important limitations

Docker containers share the host Linux kernel. Container flags reduce access
and blast radius, but this is **not escape-proof isolation** and must not be
described as equivalent to Firecracker, a dedicated disposable VM, or a
hardened microVM service. The outer GitHub-hosted runner is ephemeral, and
the test container receives no secrets, but a kernel vulnerability could still
cross the container boundary. For higher-risk or public multi-tenant execution,
move this stage to a dedicated microVM service before accepting arbitrary
external submissions.

A passing test run is evidence only that this limited suite passed in this
environment. It does not establish correctness, security, or permission to install.
A separate owner decision and separately implemented least-privilege
integration are required. No automatic promotion occurs.

## Run

Open GitHub Actions → Ephemeral tool test sandbox → Run workflow and provide
the candidate branch, tag, or commit SHA. Do not add secrets to this workflow.

# Isolated tool preflight

The `Isolated tool preflight` GitHub Actions workflow is a manual, non-executing
screen for a proposed implementation revision.

## What it does

- Checks out the trusted preflight program from `main`, separately from the candidate.
- Mounts the candidate checkout read-only into a short-lived Docker container.
- Disables container networking and drops Linux capabilities.
- Applies read-only root filesystem, process, memory, and CPU limits.
- Parses and compiles Python source for syntax errors without importing or executing it.
- Uses Python's standard library only; it does not install candidate dependencies or run candidate build hooks/tests.

## What it does not do

A passing result is **not** proof that an implementation is safe, correct, or ready to install.
It is not an arbitrary-code test runner, package builder, tool installer, or deployment mechanism.
No production credentials, xAI keys, Railway tokens, or GitHub write permissions are passed into
the container. The GitHub Actions job has only `contents: read`.

## Run

Open GitHub Actions → Isolated tool preflight → Run workflow, then provide the branch,
tag, or commit SHA to inspect. The workflow is manual-only so candidate code cannot trigger
this job merely by opening a pull request.

## Promotion boundary

The next stage must be designed separately: an owner-approved, disposable sandbox that can
run candidate tests with no production credentials, no network by default, bounded resources,
and captured logs/artifacts. Passing preflight must never auto-approve, install, or deploy a tool.

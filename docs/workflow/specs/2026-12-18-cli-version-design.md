# Identify the running iso-chain release

## Problem

Operators need to identify the version they invoke, including when running a checkout with
an interpreter that also has a wheel installed.

## Global Constraints

Use Python 3.12 or later and only the standard library on Linux and macOS.

## Design and success criteria

Implement [ADR 0046](../../adr/0046-report-the-running-cli-version.md) as a root parser action.
Only the action reads metadata, so offline `describe` and other commands keep their behavior.
Use the existing `INSTALLED` test. Read the distribution with `importlib.metadata` or the
checkout's own `pyproject.toml` with `tomllib`, independent of the working directory.
Test exact stdout and status for both entry points, including conflicting installed metadata.

## Failure model

- Actors and deployments include operators and scripts using a checkout or an installed wheel.
- Both must report their own release without invoking a subcommand or reading configuration.
- A damaged installation can fail version lookup. Report a fixed error instead of guessing.
- Release metadata checks and the maintainer's tagging process govern version assignment.

# ADR 0046: Report the running CLI version

## Status

Accepted.

## Context

A checkout and a wheel can share an interpreter and have different versions (#204).

## Decision

Both entry points print `iso-chain VERSION` followed by a newline for `--version` and exit 0.
Use the layout from [ADR 0043](0043-package-the-cli-as-an-installable-wheel.md) to select the
checkout's `project.version` or the installed distribution's version.

## Consequences

A caller can parse either result the same way. The version alone cannot identify a commit.

## Considered & rejected

- Leave version discovery to the caller. judgment: callers would need to know the layout.
- Print the script filename in a checkout. judgment: that would give one command two output formats.

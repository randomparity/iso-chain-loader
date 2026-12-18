# ADR 0050: List installer choices offline

## Status

Accepted.

## Context

The [support matrix](../../README.md#support-matrix) mixes single-profile choices and presets.
Installed users and automation need exact release and answer choices without a checkout (#222).

## Decision

Add a static `catalog` command with shared selection for text and `--format json`.
Version the choice document independently as `iso-chain-catalog-v1`. Reuse the release and
operator rules and the build and launcher rows from the prerequisite map.

## Considered & rejected

- Keep only the matrix. The [wheel configuration](../../pyproject.toml) packages code and
  assets, leaving no command to query that table.
- Expand `describe`. Its exact keys are tested in `DescribeTests` and #222 preserves v1.
- Use `--json`. The [changelog](../../CHANGELOG.md) assigns that option to command reports.

## Consequences

The new contract needs parity checks against the matrix and installed command. Static guidance
cannot attest to installed tools, signatures or source availability.

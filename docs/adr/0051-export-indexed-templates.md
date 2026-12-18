# ADR 0051: Export indexed templates

## Status

Accepted.

## Context

Installed users need the synthetic examples and editable operator answers from #224.

## Decision

Amend [ADR 0043](0043-package-the-cli-as-an-installable-wheel.md) for the twelve indexed
single-profile examples only. Preset examples remain checkout-only.

Package the single-profile [examples](../../examples/README.md) directly with setuptools.
Use the [catalog](0050-list-installer-choices-offline.md) to select one and extract the
answer verbatim. Publish the example, instructions and any answer together using
[exclusive directory publication](0010-portable-no-replace-publication.md).

## Considered & rejected

- Leave examples in the checkout alone. The [package map](../../pyproject.toml) needs
  an explicit mapping for wheel users to get them.
- Maintain parallel answer files. That adds synchronization work like the existing
  Fedora equality check in `ExampleConfigurationTests`.

## Consequences

Fixture edits affect both distributions. An edited standalone answer must replace its embedded
counterpart before a manual build. Passing validation does not establish trusted pins.

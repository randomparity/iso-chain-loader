# ADR 0052: Assemble a single profile from private files

## Status

Accepted.

## Context

A manual profile swap can lose the operator answer or leave conflicting Fedora pins.

## Decision

Use [exported config.json](0051-export-indexed-templates.md) as the editable settings file.
Require the original synthetic profile unchanged and take pins from a validated preparation
result. In operator mode only, take the standalone answer, replacing Fedora's fixture pin.
Reuse offline validation and publish canonical bytes by exclusive hard link.

## Considered & rejected

A second settings schema duplicates v4 validation. Merging partial profiles can retain
synthetic pins or silently discard edits.

## Consequences

Keep the export and assembler versions together. Re-export and transfer settings when
templates change. The prepared profile establishes shape only. Operators still verify sources.
